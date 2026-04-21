"""
adapters/adapter_booking.py
============================
Adapter cho nguồn Booking.com — Phase 3 Nhóm C.

Notes
-----
- Nhóm C: Hybrid (XHR + HTML + Cookie/Session)
- Anti-bot rất mạnh — cần Cloudflare bypass
- Mobile UA rotation bắt buộc
- Session reset mỗi 25-35 request
- Thang điểm 10
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_hybrid_adapter import BaseHybridAdapter


class Adapter(BaseHybridAdapter):
    """Adapter cho Booking.com."""

    SOURCE_NAME: str = "booking"
    XHR_PATTERN: Optional[str] = r"booking\.com/dml/graphql|booking\.com/api"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (4.0, 8.0),
        "need_captcha": True,
        "session_reset_after": 30,
        "ua_rotate": True,
        "mobile_ua": True,
    }
    COOKIE_FILE: str = "booking_cookies.json"
    USE_MOBILE_UA: bool = True
    MOBILE_UA_ROTATE_AFTER: int = 30
    SELECTORS: dict[str, str] = {
        "container":    "[data-testid='property-card'], .sr_property_block",
        "name":         "[data-testid='title'], .sr-hotel__name",
        "rating":       "[data-testid='review-score'], .bui-review-score__badge",
        "review":       ".c-review__body, .review_list_new_item_block",
        "date":         ".c-review-block__date, .review_date",
        "reviewer":     ".bui-avatar-block__title, .reviewer_name",
        "next_page":    "[data-testid='pagination-next'], .bui-pagination__next-arrow",
        "pagination":   ".bui-pagination__list a",
        "address":      "[data-testid='address'], .sr_card_address_line",
        "star":         ".bui-rating, [data-testid='rating-stars']",
    }
    PAGINATION_PATTERN: str = "&offset={page}"

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Booking.com."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.booking.com/searchresults.vi.html?dest_id=-3730078&dest_type=country",
            "https://www.booking.com/searchresults.vi.html?ss=Ha+Noi",
            "https://www.booking.com/searchresults.vi.html?ss=Ho+Chi+Minh",
            "https://www.booking.com/searchresults.vi.html?ss=Da+Nang",
            "https://www.booking.com/searchresults.vi.html?ss=Nha+Trang",
            "https://www.booking.com/searchresults.vi.html?ss=Phu+Quoc",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse hybrid response."""
        if isinstance(raw_data, dict):
            return self._parse_xhr_data(raw_data)
        elif isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """Parse GraphQL/XHR response từ Booking.com."""
        records: list[dict] = []

        try:
            # Booking GraphQL: { "data": { "searchQueries": { "search": { "results": [...] } } } }
            results = (
                json_data.get("data", {})
                         .get("searchQueries", {})
                         .get("search", {})
                         .get("results", [])
                or json_data.get("data", {}).get("hotels", [])
                or json_data.get("results", [])
                or json_data.get("hotels", [])
                or []
            )

            for hotel in results:
                hotel_records = self._parse_xhr_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"booking XHR parse | "
                f"Hotels={len(results)} | "
                f"Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"booking _parse_xhr_data lỗi: {exc}")
            return records

    def _parse_xhr_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Booking XHR."""
        records: list[dict] = []

        hotel_id = str(
            hotel.get("basicPropertyData", {}).get("id", "")
            or hotel.get("id", "")
            or hotel.get("hotel_id", "")
        )

        basic = hotel.get("basicPropertyData", hotel)
        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{hotel_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       (
                basic.get("name", "")
                or hotel.get("displayName", {}).get("text", "")
                or hotel.get("name", "")
            ),
            "LoaiCoSo":      self.map_loai_co_so(
                basic.get("propertyClass", {}).get("name", "")
                or hotel.get("propertyType", "")
            ),
            "DiaChiChiTiet": (
                basic.get("location", {}).get("address", "")
                or hotel.get("address", "")
            ),
            "SoSao":         self.normalize_score(
                basic.get("starRating", {}).get("value", 0)
                or hotel.get("starRating", 0),
                scale=5.0,
            ),
            "UrlGoc":        (
                hotel.get("url", "")
                or f"https://www.booking.com/hotel/{hotel_id}.vi.html"
            ),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     (
                basic.get("location", {}).get("city", "")
                or hotel.get("city", "")
            ),
            "VungMien":      self._detect_region(
                basic.get("location", {}).get("city", "")
                or hotel.get("city", "")
            ),
        }

        reviews = (
            hotel.get("reviews", [])
            or hotel.get("reviewList", [])
            or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """Extract từ HTML Booking.com."""
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            logger.debug("booking HTML: Không tìm thấy property cards")
            return records

        for container in containers:
            try:
                hotel_records = self._extract_hotel_html(container)
                records.extend(hotel_records)
            except Exception as exc:
                logger.debug(f"booking HTML extract lỗi: {exc}")
                continue

        logger.debug(
            f"booking HTML extract | "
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

        star_el = container.select_one(self.SELECTORS["star"])
        star_text = star_el.get("aria-label", "") if star_el else ""
        so_sao = self.normalize_score(
            "".join(c for c in star_text if c.isdigit() or c == "."),
            scale=5.0,
        )

        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://www.booking.com{url_goc}"

        hotel_id = (
            container.get("data-hotelid", "")
            or container.get("data-property-id", "")
            or url_goc
        )

        city = self._extract_city(dia_chi)

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{hotel_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       ten_co_so,
            "LoaiCoSo":      "Khách Sạn",
            "DiaChiChiTiet": dia_chi,
            "SoSao":         so_sao,
            "UrlGoc":        url_goc,
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     city,
            "VungMien":      self._detect_region(city),
        }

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
            "DonViTien":       "USD",
            "SucChua":         0,
        })

        return records

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Booking XHR."""
        noi_dung = (
            review.get("text", "")
            or review.get("pros", "")
            or review.get("reviewText", "")
            or review.get("content", "")
            or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("countryCode", "") or review.get("nationality", "") or ""
        raw_lang = review.get("languageCode", "") or review.get("language", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang": (
                    review.get("reviewer", {}).get("name", "")
                    or review.get("reviewerName", "")
                    or review.get("author", "")
                    or "Ẩn danh"
            ),
            "QuocTich": nationality,
            "NgonNgu": ngon_ngu,
            "LoaiKhach": self.map_loai_khach(
                review.get("travelPurpose", "")
                or review.get("travelerType", "")
            ),
            "SoDiem": self.normalize_score(
                review.get("scores", {}).get("totalScore", 0)
                or review.get("reviewScore", 0)
                or review.get("score", 0),
                scale=10.0,
            ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe": (
                    review.get("title", "")
                    or review.get("reviewTitle", "")
                    or ""
            ),
            "NgayDanhGia": self._parse_date(
                review.get("date", "")
                or review.get("reviewDate", "")
                or review.get("stayDate", "")
            ),
            "LoaiPhongDaO": (
                    review.get("roomName", "")
                    or review.get("room_type", "")
                    or ""
            ),
            "ReviewHash": review_hash,
            "NhanCamXuc": None,
            "NguonDuLieu": self.SOURCE_NAME,
            "TenLoai": review.get("roomName", "") or "",
            "Gia": float(
                review.get("averageDailyRate", {}).get("amount", 0)
                or review.get("price", 0)
                or 0
            ),
            "DonViTien": (
                    review.get("averageDailyRate", {}).get("currency", "USD")
                    or "USD"
            ),
            "SucChua": 0,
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
        mien_bac = ["hà nội", "ha noi", "hải phòng", "quảng ninh", "sapa", "ninh bình"]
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
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%B %d, %Y",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(
                    str(raw_date).strip()[:len(fmt)], fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None