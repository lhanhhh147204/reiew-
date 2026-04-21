"""
adapters/adapter_cungcau.py
============================
Adapter cho nguồn Cungcau.vn — Phase 3 Nhóm C.

Notes
-----
- Nhóm C: Hybrid (XHR + HTML + Cookie/Session)
- Trang review bất động sản + du lịch VN
- Thang điểm 10
- Session reset mỗi 30 request
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_hybrid_adapter import BaseHybridAdapter


class Adapter(BaseHybridAdapter):
    """Adapter cho Cungcau.vn."""

    SOURCE_NAME: str = "cungcau"
    XHR_PATTERN: Optional[str] = r"cungcau\.vn/api|api\.cungcau\.vn"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (2.5, 5.0),
        "need_captcha": True,
        "session_reset_after": 30,
        "ua_rotate": True,
        "mobile_ua": False,
    }
    COOKIE_FILE: str = "cungcau_cookies.json"
    USE_MOBILE_UA: bool = False
    SELECTORS: dict[str, str] = {
        "container":    ".property-item, .hotel-item, .listing-card",
        "name":         ".property-name, .hotel-name, .listing-title, h2, h3",
        "rating":       ".rating-score, .review-score, .point",
        "review":       ".review-content, .comment-text, .feedback",
        "date":         ".review-date, .post-date, time",
        "reviewer":     ".reviewer-name, .user-name, .author",
        "next_page":    "a.next, .pagination .next",
        "pagination":   ".pagination a[href]",
        "address":      ".property-address, .address, .location",
        "star":         ".star-rating, .stars",
    }
    PAGINATION_PATTERN: str = "?page={page}"

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Cungcau."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://cungcau.vn/khach-san",
            "https://cungcau.vn/resort",
            "https://cungcau.vn/homestay",
            "https://cungcau.vn/villa",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse hybrid response."""
        if isinstance(raw_data, dict):
            return self._parse_xhr_data(raw_data)
        elif isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """Parse XHR JSON từ Cungcau API."""
        records: list[dict] = []

        try:
            hotels = (
                json_data.get("data", {}).get("hotels", [])
                or json_data.get("data", {}).get("properties", [])
                or json_data.get("hotels", [])
                or json_data.get("items", [])
                or []
            )

            for hotel in hotels:
                hotel_records = self._parse_xhr_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"cungcau XHR parse | "
                f"Hotels={len(hotels)} | "
                f"Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"cungcau _parse_xhr_data lỗi: {exc}")
            return records

    def _parse_xhr_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Cungcau XHR."""
        records: list[dict] = []

        hotel_id = str(hotel.get("id", "") or hotel.get("hotel_id", ""))

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{hotel_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       (
                hotel.get("name", "")
                or hotel.get("hotel_name", "")
                or hotel.get("property_name", "")
            ),
            "LoaiCoSo":      self.map_loai_co_so(
                hotel.get("type", "")
                or hotel.get("property_type", "")
                or hotel.get("category", "")
            ),
            "DiaChiChiTiet": (
                hotel.get("address", "")
                or hotel.get("location", "")
                or hotel.get("full_address", "")
            ),
            "SoSao":         self.normalize_score(
                hotel.get("star", 0)
                or hotel.get("stars", 0)
                or hotel.get("star_rating", 0),
                scale=5.0,
            ),
            "UrlGoc":        (
                hotel.get("url", "")
                or hotel.get("link", "")
                or f"https://cungcau.vn/hotel/{hotel_id}"
            ),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     (
                hotel.get("city", "")
                or hotel.get("province", "")
                or hotel.get("city_name", "")
            ),
            "VungMien":      self._detect_region(
                hotel.get("city", "")
                or hotel.get("province", "")
            ),
        }

        reviews = (
            hotel.get("reviews", [])
            or hotel.get("comments", [])
            or hotel.get("feedbacks", [])
            or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        if not reviews and hotel_info["TenCoSo"]:
            records.append({
                **hotel_info,
                "TenKhachHang":    "Ẩn danh",
                "QuocTich":        "",
                "NgonNgu":         "vi",
                "LoaiKhach":       "",
                "SoDiem":          self.normalize_score(
                    hotel.get("rating", 0)
                    or hotel.get("score", 0),
                    scale=10.0,
                ),
                "NoiDungBinhLuan": None,
                "TieuDe":          "",
                "NgayDanhGia":     None,
                "LoaiPhongDaO":    "",
                "ReviewHash":      None,
                "NhanCamXuc":      None,
                "TenLoai":         "",
                "Gia":             float(hotel.get("price", 0) or 0),
                "DonViTien":       "VND",
                "SucChua":         0,
            })

        return records

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Cungcau XHR."""
        noi_dung = (
            review.get("content", "")
            or review.get("comment", "")
            or review.get("text", "")
            or review.get("body", "")
            or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("nationality", "") or ""
        raw_lang = review.get("language", "") or review.get("lang", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang":    (
                review.get("user_name", "")
                or review.get("author", "")
                or review.get("reviewer", "")
                or "Ẩn danh"
            ),
            "QuocTich":        nationality,
            "NgonNgu":         ngon_ngu,
            "LoaiKhach":       self.map_loai_khach(
                review.get("travel_type", "")
                or review.get("trip_type", "")
            ),
            "SoDiem":          self.normalize_score(
                review.get("score", 0)
                or review.get("rating", 0)
                or review.get("point", 0),
                scale=10.0,
            ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          (
                review.get("title", "")
                or review.get("subject", "")
                or ""
            ),
            "NgayDanhGia":     self._parse_date(
                review.get("date", "")
                or review.get("created_at", "")
                or review.get("review_date", "")
            ),
            "LoaiPhongDaO":    review.get("room_type", "") or "",
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         review.get("room_type", "") or "",
            "Gia":             float(review.get("price", 0) or 0),
            "DonViTien":       "VND",
            "SucChua":         0,
        }

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """Extract từ HTML Cungcau khi XHR không bắt được."""
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            containers = soup.select(
                "[class*='property'], [class*='hotel'], [class*='listing']"
            )

        for container in containers:
            try:
                records.extend(self._extract_hotel_html(container))
            except Exception as exc:
                logger.debug(f"cungcau HTML extract lỗi: {exc}")

        logger.debug(
            f"cungcau HTML extract | "
            f"Containers={len(containers)} | "
            f"Records={len(records)}"
        )
        return records

    def _extract_hotel_html(self, container: BeautifulSoup) -> list[dict]:
        """Extract 1 hotel từ HTML Cungcau."""
        records: list[dict] = []

        name_el = container.select_one(self.SELECTORS["name"])
        ten_co_so = name_el.get_text(strip=True) if name_el else ""
        if not ten_co_so:
            return records

        addr_el = container.select_one(self.SELECTORS["address"])
        dia_chi = addr_el.get_text(strip=True) if addr_el else ""

        star_el = container.select_one(self.SELECTORS["star"])
        star_text = star_el.get_text(strip=True) if star_el else "0"
        so_sao = self.normalize_score(
            "".join(c for c in star_text if c.isdigit() or c == "."),
            scale=5.0,
        )

        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://cungcau.vn{url_goc}"

        item_id = (
            container.get("data-id", "")
            or container.get("data-hotel-id", "")
            or url_goc
        )

        city = self._extract_city(dia_chi)

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{item_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       ten_co_so,
            "LoaiCoSo":      self.map_loai_co_so(
                                 container.get("data-type", "")
                             ),
            "DiaChiChiTiet": dia_chi,
            "SoSao":         so_sao,
            "UrlGoc":        url_goc,
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     city,
            "VungMien":      self._detect_region(city),
        }

        review_containers = container.select(
            ".review-item, .comment-item, .feedback-item"
        )

        if review_containers:
            for rev_el in review_containers:
                record = self._extract_review_html(rev_el, hotel_info)
                if record:
                    records.append(record)
        else:
            rating_el = container.select_one(self.SELECTORS["rating"])
            rating_text = rating_el.get_text(strip=True) if rating_el else "0"
            so_diem = self.normalize_score(
                "".join(c for c in rating_text if c.isdigit() or c == "."),
                scale=10.0,
            )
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
                "DonViTien":       "VND",
                "SucChua":         0,
            })

        return records

    def _extract_review_html(
        self,
        container: BeautifulSoup,
        hotel_info: dict,
    ) -> Optional[dict]:
        """Extract 1 review từ HTML Cungcau."""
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

        rating_el = container.select_one(self.SELECTORS["rating"])
        rating_text = rating_el.get_text(strip=True) if rating_el else "0"
        so_diem = self.normalize_score(
            "".join(c for c in rating_text if c.isdigit() or c == "."),
            scale=10.0,
        )

        date_el = container.select_one(self.SELECTORS["date"])
        ngay_raw = ""
        if date_el:
            ngay_raw = (
                date_el.get("datetime", "")
                or date_el.get_text(strip=True)
            )

        return {
            **hotel_info,
            "TenKhachHang":    ten_khach or "Ẩn danh",
            "QuocTich":        "",
            "NgonNgu":         self.classify_language(noi_dung),
            "LoaiKhach":       "",
            "SoDiem":          so_diem,
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          "",
            "NgayDanhGia":     self._parse_date(ngay_raw),
            "LoaiPhongDaO":    "",
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         "",
            "Gia":             0.0,
            "DonViTien":       "VND",
            "SucChua":         0,
        }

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
        mien_bac = ["hà nội", "ha noi", "hải phòng", "quảng ninh", "sapa"]
        mien_trung = ["đà nẵng", "da nang", "huế", "hội an", "nha trang", "đà lạt"]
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
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(
                    str(raw_date).strip()[:len(fmt)], fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None