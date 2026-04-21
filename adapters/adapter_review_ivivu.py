"""
adapters/adapter_review_ivivu.py
=================================
Adapter cho nguồn Review.ivivu.com — Phase 3 Nhóm C.

Notes
-----
- Nhóm C: Hybrid (XHR + HTML + Cookie/Session)
- Subdomain review của Ivivu — chuyên review
- Thang điểm 10
- Session reset mỗi 35 request
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_hybrid_adapter import BaseHybridAdapter


class Adapter(BaseHybridAdapter):
    """Adapter cho Review.ivivu.com."""

    SOURCE_NAME: str = "review_ivivu"
    XHR_PATTERN: Optional[str] = r"review\.ivivu\.com/api|ivivu\.com/review/api"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (2.5, 5.0),
        "need_captcha": True,
        "session_reset_after": 35,
        "ua_rotate": True,
        "mobile_ua": False,
    }
    COOKIE_FILE: str = "review_ivivu_cookies.json"
    USE_MOBILE_UA: bool = False
    SELECTORS: dict[str, str] = {
        "container": ".review-card, .hotel-review-item, .review-block",
        "name": ".hotel-name, .property-name, h2.name, h3.name",
        "rating": ".review-score, .rating-point, .overall-score",
        "review": ".review-body, .review-content, .comment-text",
        "date": ".review-date, time[datetime], .post-date",
        "reviewer": ".reviewer-name, .guest-name, .user-name",
        "next_page": "a.next, .pagination .next-page",
        "pagination": ".pagination a[href]",
        "address": ".hotel-address, .property-address, .location",
        "star": ".star-rating, .hotel-stars",
    }
    PAGINATION_PATTERN: str = "?page={page}"

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Review Ivivu."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://review.ivivu.com/khach-san",
            "https://review.ivivu.com/resort",
            "https://review.ivivu.com/homestay",
            "https://review.ivivu.com/villa",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse hybrid response."""
        if isinstance(raw_data, dict):
            return self._parse_xhr_data(raw_data)
        elif isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """Parse XHR JSON từ Review Ivivu API."""
        records: list[dict] = []

        try:
            # Review Ivivu: { "success": true, "data": { "reviews": [...] } }
            # hoặc { "data": { "hotels": [...] } }
            hotels = (
                    json_data.get("data", {}).get("hotels", [])
                    or json_data.get("data", {}).get("properties", [])
                    or json_data.get("hotels", [])
                    or []
            )

            # Trường hợp response là list reviews trực tiếp
            reviews_direct = (
                    json_data.get("data", {}).get("reviews", [])
                    or json_data.get("reviews", [])
                    or []
            )

            if hotels:
                for hotel in hotels:
                    hotel_records = self._parse_xhr_hotel(hotel)
                    records.extend(hotel_records)
            elif reviews_direct:
                # Reviews không có hotel context
                for review in reviews_direct:
                    record = self._parse_standalone_review(review)
                    if record:
                        records.append(record)

            logger.debug(
                f"review_ivivu XHR parse | "
                f"Hotels={len(hotels)} | "
                f"DirectReviews={len(reviews_direct)} | "
                f"Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"review_ivivu _parse_xhr_data lỗi: {exc}")
            return records

    def _parse_xhr_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Review Ivivu XHR."""
        records: list[dict] = []

        hotel_id = str(
            hotel.get("property_id", "")
            or hotel.get("hotel_id", "")
            or hotel.get("id", "")
        )

        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{hotel_id}".encode()
            ).hexdigest(),
            "TenCoSo": (
                    hotel.get("property_name", "")
                    or hotel.get("hotel_name", "")
                    or hotel.get("name", "")
            ),
            "LoaiCoSo": self.map_loai_co_so(
                hotel.get("property_type", "")
                or hotel.get("type", "")
            ),
            "DiaChiChiTiet": (
                    hotel.get("address", "")
                    or hotel.get("location", "")
            ),
            "SoSao": self.normalize_score(
                hotel.get("star_rating", 0)
                or hotel.get("stars", 0),
                scale=5.0,
            ),
            "UrlGoc": (
                    hotel.get("property_url", "")
                    or hotel.get("url", "")
                    or f"https://review.ivivu.com/hotel/{hotel_id}"
            ),
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": (
                    hotel.get("city", "")
                    or hotel.get("province", "")
            ),
            "VungMien": self._detect_region(
                hotel.get("city", "")
                or hotel.get("province", "")
            ),
        }

        reviews = (
                hotel.get("reviews", [])
                or hotel.get("guest_reviews", [])
                or hotel.get("review_list", [])
                or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _parse_standalone_review(self, review: dict) -> Optional[dict]:
        """Parse review không có hotel context."""
        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{review.get('hotel_id', '')}".encode()
            ).hexdigest(),
            "TenCoSo": (
                    review.get("hotel_name", "")
                    or review.get("property_name", "")
                    or ""
            ),
            "LoaiCoSo": self.map_loai_co_so(
                review.get("property_type", "")
            ),
            "DiaChiChiTiet": review.get("hotel_address", "") or "",
            "SoSao": 0.0,
            "UrlGoc": review.get("hotel_url", "") or "",
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": review.get("city", "") or "",
            "VungMien": self._detect_region(review.get("city", "")),
        }
        return self._parse_review(review, hotel_info)

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Review Ivivu XHR."""
        noi_dung = (
                review.get("review_body", "")
                or review.get("content", "")
                or review.get("comment", "")
                or review.get("text", "")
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
            "TenKhachHang": (
                    review.get("guest_name", "")
                    or review.get("reviewer_name", "")
                    or review.get("user_name", "")
                    or "Ẩn danh"
            ),
            "QuocTich": nationality,
            "NgonNgu": ngon_ngu,
            "LoaiKhach": self.map_loai_khach(
                review.get("trip_type", "")
                or review.get("travel_type", "")
            ),
            "SoDiem": self.normalize_score(
                review.get("overall_score", 0)
                or review.get("rating", 0)
                or review.get("score", 0),
                scale=10.0,
            ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe": (
                    review.get("review_title", "")
                    or review.get("title", "")
                    or ""
            ),
            "NgayDanhGia": self._parse_date(
                review.get("review_date", "")
                or review.get("date", "")
                or review.get("created_at", "")
            ),
            "LoaiPhongDaO": (
                    review.get("room_type", "")
                    or review.get("room_name", "")
                    or ""
            ),
            "ReviewHash": review_hash,
            "NhanCamXuc": None,
            "NguonDuLieu": self.SOURCE_NAME,
            "TenLoai": review.get("room_type", "") or "",
            "Gia": float(
                review.get("room_price", 0)
                or review.get("price", 0)
                or 0
            ),
            "DonViTien": review.get("currency", "VND") or "VND",
            "SucChua": int(review.get("capacity", 0) or 0),
        }

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """Extract từ HTML Review Ivivu."""
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            containers = soup.select(
                "[class*='review'], [class*='hotel'], [class*='property']"
            )

        for container in containers:
            try:
                records.extend(self._extract_review_html(container))
            except Exception as exc:
                logger.debug(f"review_ivivu HTML extract lỗi: {exc}")

        logger.debug(
            f"review_ivivu HTML extract | "
            f"Containers={len(containers)} | "
            f"Records={len(records)}"
        )
        return records

    def _extract_review_html(self, container: BeautifulSoup) -> list[dict]:
        """Extract 1 review block từ HTML."""
        records: list[dict] = []

        name_el = container.select_one(self.SELECTORS["name"])
        ten_co_so = name_el.get_text(strip=True) if name_el else ""

        addr_el = container.select_one(self.SELECTORS["address"])
        dia_chi = addr_el.get_text(strip=True) if addr_el else ""

        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://review.ivivu.com{url_goc}"

        item_id = (
                container.get("data-id", "")
                or container.get("data-hotel-id", "")
                or url_goc
        )

        city = self._extract_city(dia_chi)

        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{item_id}".encode()
            ).hexdigest(),
            "TenCoSo": ten_co_so or "Không rõ",
            "LoaiCoSo": "Khách Sạn",
            "DiaChiChiTiet": dia_chi,
            "SoSao": 0.0,
            "UrlGoc": url_goc,
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": city,
            "VungMien": self._detect_region(city),
        }

        review_el = container.select_one(self.SELECTORS["review"])
        noi_dung = review_el.get_text(strip=True) if review_el else ""

        if not noi_dung:
            noi_dung = container.get_text(strip=True)
            if len(noi_dung) < 10:
                return records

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

        records.append({
            **hotel_info,
            "TenKhachHang": ten_khach or "Ẩn danh",
            "QuocTich": "",
            "NgonNgu": self.classify_language(noi_dung),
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
            "DonViTien": "VND",
            "SucChua": 0,
        })

        return records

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
        mien_bac = ["hà nội", "ha noi", "hải phòng", "quảng ninh", "sapa",
                    "ninh bình", "hà long", "bắc ninh", "hải dương"]
        mien_trung = ["đà nẵng", "da nang", "huế", "hội an", "nha trang",
                      "đà lạt", "quy nhơn", "phan thiết", "mũi né"]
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
