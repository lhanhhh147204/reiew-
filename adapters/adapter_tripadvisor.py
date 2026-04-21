"""
adapters/adapter_tripadvisor.py
================================
Adapter cho nguồn TripAdvisor.com — Phase 3 Nhóm C.

Notes
-----
- Nhóm C: Hybrid (XHR + HTML + Cookie/Session)
- Anti-bot cực mạnh — Cloudflare + reCAPTCHA
- Session reset mỗi 20-30 request
- Thang điểm 5 → chuẩn hóa về 10
- Hỗ trợ cả hotel và restaurant
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_hybrid_adapter import BaseHybridAdapter


class Adapter(BaseHybridAdapter):
    """Adapter cho TripAdvisor.com."""

    SOURCE_NAME: str = "tripadvisor"
    XHR_PATTERN: Optional[str] = r"api\.tripadvisor\.com|tripadvisor\.com/data/graphql"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (5.0, 10.0),
        "need_captcha": True,
        "session_reset_after": 25,
        "ua_rotate": True,
        "mobile_ua": True,
    }
    COOKIE_FILE: str = "tripadvisor_cookies.json"
    USE_MOBILE_UA: bool = True
    MOBILE_UA_ROTATE_AFTER: int = 25
    SELECTORS: dict[str, str] = {
        "container":    "[data-automation='hotel-card'], .listing_title",
        "name":         "[data-automation='hotel-name'], .listing_title a",
        "rating":       ".ui_bubble_rating, [data-automation='review-score']",
        "review":       ".partial_entry, .review-container .entry",
        "date":         ".ratingDate, .review-date",
        "reviewer":     ".info_text .username, .memberOverlayLink",
        "next_page":    "a.next, .nav.next",
        "pagination":   ".pageNumbers a",
        "address":      ".address-container, .street-address",
        "star":         ".ui_star_rating, .stars",
    }
    PAGINATION_PATTERN: str = "-or{page}"

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs TripAdvisor."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.tripadvisor.com/Hotels-g293921-Vietnam-Hotels.html",
            "https://www.tripadvisor.com/Hotels-g293924-Hanoi-Hotels.html",
            "https://www.tripadvisor.com/Hotels-g293925-Ho_Chi_Minh_City-Hotels.html",
            "https://www.tripadvisor.com/Hotels-g298085-Da_Nang-Hotels.html",
            "https://www.tripadvisor.com/Hotels-g298082-Nha_Trang-Hotels.html",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse hybrid response."""
        if isinstance(raw_data, dict):
            return self._parse_xhr_data(raw_data)
        elif isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """Parse GraphQL response từ TripAdvisor."""
        records: list[dict] = []

        try:
            # TripAdvisor GraphQL:
            # { "data": { "locations": [...] } }
            # hoặc { "data": { "searchResults": { "results": [...] } } }
            locations = (
                json_data.get("data", {}).get("locations", [])
                or json_data.get("data", {})
                         .get("searchResults", {})
                         .get("results", [])
                or json_data.get("data", {}).get("hotels", [])
                or json_data.get("results", [])
                or []
            )

            for location in locations:
                loc_records = self._parse_xhr_location(location)
                records.extend(loc_records)

            logger.debug(
                f"tripadvisor XHR parse | "
                f"Locations={len(locations)} | "
                f"Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"tripadvisor _parse_xhr_data lỗi: {exc}")
            return records

    def _parse_xhr_location(self, location: dict) -> list[dict]:
        """Parse 1 location từ TripAdvisor XHR."""
        records: list[dict] = []

        location_id = str(
            location.get("locationId", "")
            or location.get("id", "")
        )

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{location_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       (
                location.get("name", "")
                or location.get("title", "")
            ),
            "LoaiCoSo":      self.map_loai_co_so(
                location.get("accommodationType", "")
                or location.get("type", "")
            ),
            "DiaChiChiTiet": (
                location.get("address", {}).get("fullAddress", "")
                if isinstance(location.get("address"), dict)
                else location.get("address", "")
            ),
            "SoSao":         self.normalize_score(
                location.get("starRating", 0)
                or location.get("stars", 0),
                scale=5.0,
            ),
            "UrlGoc":        (
                location.get("url", "")
                or f"https://www.tripadvisor.com{location.get('relativeUrl', '')}"
            ),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     (
                location.get("address", {}).get("city", "")
                if isinstance(location.get("address"), dict)
                else ""
            ),
            "VungMien":      self._detect_region(
                location.get("address", {}).get("city", "")
                if isinstance(location.get("address"), dict)
                else ""
            ),
        }

        reviews = (
            location.get("reviews", [])
            or location.get("reviewList", {}).get("reviews", [])
            or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """Extract từ HTML TripAdvisor."""
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            logger.debug("tripadvisor HTML: Không tìm thấy hotel containers")
            return records

        for container in containers:
            try:
                hotel_records = self._extract_hotel_html(container)
                records.extend(hotel_records)
            except Exception as exc:
                logger.debug(f"tripadvisor HTML extract lỗi: {exc}")
                continue

        logger.debug(
            f"tripadvisor HTML extract | "
            f"Containers={len(containers)} | "
            f"Records={len(records)}"
        )
        return records

    def _extract_hotel_html(self, container: BeautifulSoup) -> list[dict]:
        """Extract hotel từ HTML container."""
        records: list[dict] = []

        name_el = container.select_one(self.SELECTORS["name"])
        ten_co_so = name_el.get_text(strip=True) if name_el else ""
        if not ten_co_so:
            return records

        addr_el = container.select_one(self.SELECTORS["address"])
        dia_chi = addr_el.get_text(strip=True) if addr_el else ""

        # TripAdvisor dùng bubble rating
        star_el = container.select_one(self.SELECTORS["star"])
        star_class = star_el.get("class", []) if star_el else []
        so_sao = self._extract_bubble_rating(star_class, scale=5.0)

        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://www.tripadvisor.com{url_goc}"

        hotel_id = (
            container.get("data-locationid", "")
            or container.get("data-id", "")
            or url_goc
        )

        city = self._extract_city(dia_chi)

        hotel_info = {
            "MoTa":          hashlib.md5(f"{self.SOURCE_NAME}_{hotel_id}".encode()).hexdigest(),
            "TenCoSo":       ten_co_so,
            "LoaiCoSo":      "Khách Sạn",
            "DiaChiChiTiet": dia_chi,
            "SoSao":         so_sao,
            "UrlGoc":        url_goc,
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     city,
            "VungMien":      self._detect_region(city),
        }

        # Reviews
        review_containers = container.select(
            ".review-container, .review-block, .partial_entry"
        )

        if review_containers:
            for rev_el in review_containers:
                record = self._extract_review_html(rev_el, hotel_info)
                if record:
                    records.append(record)
        else:
            rating_el = container.select_one(self.SELECTORS["rating"])
            rating_class = rating_el.get("class", []) if rating_el else []
            so_diem = self._extract_bubble_rating(rating_class, scale=10.0)
            records.append({
                **hotel_info,
                "TenKhachHang":    "Ẩn danh",
                "QuocTich":        "",
                "NgonNgu":         "vi",
                "LoaiKhach":       "",
                "SoDiem":          so_diem,
                "NoiDungBinhLuan": None,
                "TieuDe":          "",
                "NgayDanhGia":     None,
                "LoaiPhongDaO":    "",
                "ReviewHash":      None,
                "NhanCamXuc":      None,
                "TenLoai":         "",
                "Gia":             0.0,
                "DonViTien":       "USD",
                "SucChua":         0,
            })

        return records

    def _extract_review_html(
            self,
            container: BeautifulSoup,
            hotel_info: dict,
    ) -> Optional[dict]:
        """Extract 1 review từ HTML TripAdvisor."""
        review_el = container.select_one(self.SELECTORS["review"])
        noi_dung = review_el.get_text(strip=True) if review_el else ""

        if not noi_dung:
            noi_dung = container.get_text(strip=True)
            if len(noi_dung) < 10:
                return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        reviewer_el = container.select_one(self.SELECTORS["reviewer"])
        ten_khach = reviewer_el.get_text(strip=True) if reviewer_el else "Ẩn danh"

        # TripAdvisor dùng bubble rating class
        rating_el = container.select_one(self.SELECTORS["rating"])
        rating_class = rating_el.get("class", []) if rating_el else []
        so_diem = self._extract_bubble_rating(rating_class, scale=10.0)

        date_el = container.select_one(self.SELECTORS["date"])
        ngay_raw = ""
        if date_el:
            ngay_raw = (
                    date_el.get("title", "")
                    or date_el.get("datetime", "")
                    or date_el.get_text(strip=True)
            )

        ngon_ngu = self.classify_language(noi_dung)

        return {
            **hotel_info,
            "TenKhachHang": ten_khach or "Ẩn danh",
            "QuocTich": "",
            "NgonNgu": ngon_ngu,
            "LoaiKhach": "",
            "SoDiem": so_diem,
            "NoiDungBinhLuan": noi_dung,
            "TieuDe": "",
            "NgayDanhGia": self._parse_date(ngay_raw),
            "LoaiPhongDaO": "",
            "ReviewHash": review_hash,
            "NhanCamXuc": None,
            "NguonDuLieu": self.SOURCE_NAME,
            "TenLoai": "",
            "Gia": 0.0,
            "DonViTien": "USD",
            "SucChua": 0,
        }

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ TripAdvisor XHR/GraphQL."""
        noi_dung = (
                review.get("text", "")
                or review.get("summary", "")
                or review.get("reviewText", "")
                or review.get("content", "")
                or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        # TripAdvisor user info
        user_info = review.get("userProfile", review.get("user", {}))
        nationality = (
            user_info.get("hometown", {}).get("location", {}).get("additionalNames", {}).get("long", "")
            if isinstance(user_info, dict)
            else ""
        )

        raw_lang = review.get("language", "") or review.get("languageCode", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        # TripAdvisor rating: 10, 20, 30, 40, 50 → convert về 0-10
        raw_rating = (
                review.get("rating", 0)
                or review.get("bubbleRating", {}).get("rating", 0)
                or 0
        )
        # Nếu rating là dạng 10-50 (bubble) → chia 5
        if isinstance(raw_rating, (int, float)) and raw_rating > 10:
            so_diem = self.normalize_score(raw_rating, scale=50.0)
        else:
            so_diem = self.normalize_score(raw_rating, scale=5.0)

        return {
            **hotel_info,
            "TenKhachHang": (
                    user_info.get("displayName", "")
                    or user_info.get("username", "")
                    or review.get("reviewerName", "")
                    or "Ẩn danh"
            ) if isinstance(user_info, dict) else "Ẩn danh",
            "QuocTich": nationality,
            "NgonNgu": ngon_ngu,
            "LoaiKhach": self.map_loai_khach(
                review.get("tripType", "")
                or review.get("travelType", "")
            ),
            "SoDiem": so_diem,
            "NoiDungBinhLuan": noi_dung,
            "TieuDe": (
                    review.get("title", "")
                    or review.get("reviewTitle", "")
                    or ""
            ),
            "NgayDanhGia": self._parse_date(
                review.get("publishedDate", "")
                or review.get("createdDate", "")
                or review.get("date", "")
            ),
            "LoaiPhongDaO": review.get("roomTip", "") or "",
            "ReviewHash": review_hash,
            "NhanCamXuc": None,
            "NguonDuLieu": self.SOURCE_NAME,
            "TenLoai": "",
            "Gia": 0.0,
            "DonViTien": "USD",
            "SucChua": 0,
        }

    def _extract_bubble_rating(
            self,
            class_list: list,
            scale: float = 10.0,
    ) -> float:
        """
        Extract điểm từ TripAdvisor bubble rating CSS class.

        Parameters
        ----------
        class_list : list
            Danh sách CSS classes của element.
        scale : float
            Thang điểm output (5.0 hoặc 10.0).

        Returns
        -------
        float
            Điểm đã chuẩn hóa.

        Notes
        -----
        TripAdvisor dùng class như 'bubble_50', 'bubble_45'
        → 50 = 5 sao, 45 = 4.5 sao
        """
        import re
        for cls in class_list:
            match = re.search(r"bubble_(\d+)", str(cls))
            if match:
                bubble_val = int(match.group(1))
                # bubble_50 = 5 sao → normalize về scale
                return round((bubble_val / 50.0) * scale, 1)
        return 0.0

    def _extract_city(self, address: str) -> str:
        """Extract city từ địa chỉ."""
        if not address:
            return ""
        parts = [p.strip() for p in address.split(",")]
        return parts[-1] if parts else ""

    def _detect_region(self, city: str) -> str:
        """Detect vùng miền."""
        if not city:
            return "Miền Nam"
        city_lower = city.lower() if isinstance(city, str) else ""
        mien_bac = [
            "hà nội", "ha noi", "hanoi", "hải phòng",
            "quảng ninh", "sapa", "ninh bình",
        ]
        mien_trung = [
            "đà nẵng", "da nang", "danang", "huế", "hue",
            "hội an", "hoi an", "nha trang", "đà lạt", "da lat",
        ]
        for k in mien_bac:
            if k in city_lower:
                return "Miền Bắc"
        for k in mien_trung:
            if k in city_lower:
                return "Miền Trung"
        return "Miền Nam"

    def _parse_date(self, raw_date: str) -> Optional[str]:
        """Parse ngày từ nhiều format."""
        if not raw_date:
            return None
        formats = [
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%B %d, %Y",
            "%b %d, %Y",
            "%d %B %Y",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(
                    str(raw_date).strip()[:len(fmt)], fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None