"""
adapters/adapter_agoda.py
==========================
Adapter cho nguồn Agoda.com — Phase 3 Nhóm C.

Notes
-----
- Nhóm C: Hybrid (XHR + HTML + Cookie/Session)
- Cần Captcha bắt buộc
- Mobile UA rotation
- Session reset mỗi 30-40 request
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
    """Adapter cho Agoda.com."""

    SOURCE_NAME: str = "agoda"
    XHR_PATTERN: Optional[str] = r"affiliates\.agoda\.com|dataservice\.agoda\.com"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (3.0, 6.0),
        "need_captcha": True,
        "session_reset_after": 35,
        "ua_rotate": True,
        "mobile_ua": True,
    }
    COOKIE_FILE: str = "agoda_cookies.json"
    USE_MOBILE_UA: bool = True
    SELECTORS: dict[str, str] = {
        "container": "[data-selenium='hotel-item'], .PropertyCard",
        "name": "[data-selenium='hotel-name'], .PropertyCard__HotelName",
        "rating": "[data-selenium='review-score'], .ReviewScore",
        "review": ".ReviewComment__Text, .review-comment",
        "date": ".ReviewDate, time[datetime]",
        "reviewer": ".ReviewerName, .reviewer-name",
        "next_page": "[data-selenium='pagination-next'], .Pagination__Next",
        "pagination": ".Pagination a[href]",
        "address": ".PropertyCard__Address, .hotel-address",
        "star": ".star-rating-text, [data-selenium='star-rating']",
    }
    PAGINATION_PATTERN: str = "?page={page}"
    FIELD_MAP: dict[str, str] = {
        "hotel_id": "MoTa",
        "hotel_name": "TenCoSo",
        "property_type": "LoaiCoSo",
        "address": "DiaChiChiTiet",
        "star_rating": "SoSao",
        "hotel_url": "UrlGoc",
        "reviewer_name": "TenKhachHang",
        "nationality": "QuocTich",
        "language": "NgonNgu",
        "traveler_type": "LoaiKhach",
        "review_score": "SoDiem",
        "review_text": "NoiDungBinhLuan",
        "review_title": "TieuDe",
        "review_date": "NgayDanhGia",
        "room_type": "LoaiPhongDaO",
        "city": "TinhThanh",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Agoda."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.agoda.com/vi-vn/hotel/vietnam",
            "https://www.agoda.com/vi-vn/hotel/vietnam/ha-noi",
            "https://www.agoda.com/vi-vn/hotel/vietnam/ho-chi-minh",
            "https://www.agoda.com/vi-vn/hotel/vietnam/da-nang",
            "https://www.agoda.com/vi-vn/hotel/vietnam/nha-trang",
            "https://www.agoda.com/vi-vn/hotel/vietnam/phu-quoc",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """
        Parse hybrid response — XHR JSON hoặc HTML.

        Parameters
        ----------
        raw_data : Any
            JSON dict (XHR) hoặc HTML string.

        Returns
        -------
        list[dict]
            Records đã chuẩn hóa.
        """
        if isinstance(raw_data, dict):
            return self._parse_xhr_data(raw_data)
        elif isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """
        Parse XHR JSON từ Agoda API.

        Parameters
        ----------
        json_data : dict
            JSON response từ Agoda XHR.

        Returns
        -------
        list[dict]
            Records đã chuẩn hóa.
        """
        records: list[dict] = []

        try:
            # Agoda XHR structure:
            # { "data": { "body": { "searchResult": { "searchInfo": {...},
            #   "resultList": [...] } } } }
            result_list = (
                    json_data.get("data", {})
                    .get("body", {})
                    .get("searchResult", {})
                    .get("resultList", [])
                    or json_data.get("resultList", [])
                    or json_data.get("hotels", [])
                    or json_data.get("results", [])
                    or []
            )

            for hotel in result_list:
                hotel_records = self._parse_xhr_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"agoda XHR parse | "
                f"Hotels={len(result_list)} | "
                f"Records={len(records)}"
            )
            return records

        except (KeyError, TypeError, AttributeError) as exc:
            logger.error(f"agoda _parse_xhr_data lỗi: {exc}")
            return records

    def _parse_xhr_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Agoda XHR response."""
        records: list[dict] = []

        hotel_id = str(
            hotel.get("hotelId", "")
            or hotel.get("id", "")
            or hotel.get("hotel_id", "")
        )

        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{hotel_id}".encode()
            ).hexdigest(),
            "TenCoSo": (
                    hotel.get("hotelName", "")
                    or hotel.get("hotel_name", "")
                    or hotel.get("name", "")
            ),
            "LoaiCoSo": self.map_loai_co_so(
                hotel.get("propertyType", "")
                or hotel.get("property_type", "")
            ),
            "DiaChiChiTiet": (
                hotel.get("address", {}).get("fullAddress", "")
                if isinstance(hotel.get("address"), dict)
                else hotel.get("address", "")
            ),
            "SoSao": self.normalize_score(
                hotel.get("starRating", 0)
                or hotel.get("star_rating", 0),
                scale=5.0,
            ),
            "UrlGoc": (
                    hotel.get("hotelUrl", "")
                    or hotel.get("url", "")
                    or f"https://www.agoda.com/hotel/{hotel_id}"
            ),
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": (
                hotel.get("city", {}).get("name", "")
                if isinstance(hotel.get("city"), dict)
                else hotel.get("city", "")
                     or hotel.get("cityName", "")
            ),
            "VungMien": self._detect_region(
                hotel.get("cityName", "")
                or hotel.get("city", "")
            ),
        }

        reviews = (
                hotel.get("reviews", [])
                or hotel.get("reviewList", [])
                or hotel.get("guestReviews", {}).get("reviews", [])
                or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """
        Extract data từ HTML khi XHR không bắt được.

        Parameters
        ----------
        soup : BeautifulSoup
            Parsed HTML từ Agoda.

        Returns
        -------
        list[dict]
            Records đã extract.
        """
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            logger.debug("agoda HTML: Không tìm thấy hotel containers")
            return records

        for container in containers:
            try:
                hotel_records = self._extract_hotel_html(container)
                records.extend(hotel_records)
            except Exception as exc:
                logger.debug(f"agoda HTML extract lỗi: {exc}")
                continue

        logger.debug(
            f"agoda HTML extract | "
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
        star_text = star_el.get_text(strip=True) if star_el else "0"
        so_sao = self.normalize_score(
            "".join(c for c in star_text if c.isdigit() or c == "."),
            scale=5.0,
        )

        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://www.agoda.com{url_goc}"

        hotel_id = (
                container.get("data-hotelid", "")
                or container.get("data-hotel-id", "")
                or url_goc
        )

        city = self._extract_city(dia_chi)

        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{hotel_id}".encode()
            ).hexdigest(),
            "TenCoSo": ten_co_so,
            "LoaiCoSo": "Khách Sạn",
            "DiaChiChiTiet": dia_chi,
            "SoSao": so_sao,
            "UrlGoc": url_goc,
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": city,
            "VungMien": self._detect_region(city),
        }

        review_containers = container.select(
            ".ReviewComment, .review-item, [class*='Review']"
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
                "TenKhachHang": "Ẩn danh",
                "QuocTich": "",
                "NgonNgu": "vi",
                "LoaiKhach": "",
                "SoDiem": so_diem,
                "NoiDungBinhLuan": None,
                "TieuDe": "",
                "NgayDanhGia": None,
                "LoaiPhongDaO": "",
                "ReviewHash": None,
                "NhanCamXuc": None,
                "TenLoai": "",
                "Gia": 0.0,
                "DonViTien": "VND",
                "SucChua": 0,
            })

        return records

    def _extract_review_html(
            self,
            container: BeautifulSoup,
            hotel_info: dict,
    ) -> Optional[dict]:
        """Extract 1 review từ HTML."""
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
        """Parse 1 review từ XHR JSON."""
        noi_dung = (
                review.get("reviewText", "")
                or review.get("review_text", "")
                or review.get("comment", "")
                or review.get("content", "")
                or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("nationality", "") or ""
        raw_lang = review.get("language", "") or review.get("reviewLanguage", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang": (
                    review.get("reviewerName", "")
                    or review.get("reviewer_name", "")
                    or "Ẩn danh"
            ),
            "QuocTich": nationality,
            "NgonNgu": ngon_ngu,
            "LoaiKhach":       self.map_loai_khach(
                review.get("travelerType", "")
                or review.get("traveler_type", "")
                or review.get("travelPurpose", "")
            ),
            "SoDiem":          self.normalize_score(
                review.get("reviewScore", 0)
                or review.get("review_score", 0)
                or review.get("overallScore", 0),
                scale=10.0,
            ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          (
                review.get("reviewTitle", "")
                or review.get("review_title", "")
                or ""
            ),
            "NgayDanhGia":     self._parse_date(
                review.get("reviewDate", "")
                or review.get("review_date", "")
                or review.get("date", "")
            ),
            "LoaiPhongDaO":    (
                review.get("roomType", "")
                or review.get("room_type", "")
                or ""
            ),
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         (
                review.get("roomType", "")
                or review.get("room_type", "")
                or ""
            ),
            "Gia":             float(
                review.get("roomPrice", 0)
                or review.get("room_price", 0)
                or 0
            ),
            "DonViTien":       review.get("currency", "USD") or "USD",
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