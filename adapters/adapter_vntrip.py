"""
adapters/adapter_vntrip.py
===========================
Adapter cho nguồn Vntrip.vn — Phase 1 Nhóm A.

Notes
-----
- XHR Pattern: api.vntrip.vn/hotel*
- REST API chuẩn
- Thang điểm 10
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from adapters.base_xhr_adapter import BaseXHRAdapter


class Adapter(BaseXHRAdapter):
    """Adapter cho Vntrip.vn."""

    SOURCE_NAME: str = "vntrip"
    XHR_PATTERN: str = r"api\.vntrip\.vn/hotel"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (2.0, 3.5),
        "need_captcha": False,
        "session_reset_after": 90,
        "ua_rotate": True,
    }
    FIELD_MAP: dict[str, str] = {
        "hotel_id":      "MoTa",
        "name":          "TenCoSo",
        "type":          "LoaiCoSo",
        "address":       "DiaChiChiTiet",
        "stars":         "SoSao",
        "url":           "UrlGoc",
        "author":        "TenKhachHang",
        "nationality":   "QuocTich",
        "lang":          "NgonNgu",
        "guest_type":    "LoaiKhach",
        "rating":        "SoDiem",
        "body":          "NoiDungBinhLuan",
        "title":         "TieuDe",
        "created_at":    "NgayDanhGia",
        "room":          "LoaiPhongDaO",
        "city":          "TinhThanh",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Vntrip."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.vntrip.vn/khach-san",
            "https://www.vntrip.vn/resort",
            "https://www.vntrip.vn/homestay",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse XHR JSON từ Vntrip API."""
        records: list[dict] = []
        if not raw_data or not isinstance(raw_data, dict):
            return records

        try:
            # Vntrip: { "code": 200, "data": { "hotels": [...] } }
            hotels = (
                raw_data.get("data", {}).get("hotels", [])
                or raw_data.get("data", {}).get("list", [])
                or raw_data.get("hotels", [])
                or []
            )

            for hotel in hotels:
                hotel_records = self._parse_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"vntrip parse | Hotels={len(hotels)} | Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"vntrip parse_response lỗi: {exc}")
            return records

    def _parse_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Vntrip."""
        records: list[dict] = []
        hotel_id = str(hotel.get("hotel_id", "") or hotel.get("id", ""))

        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{hotel_id}".encode()
            ).hexdigest(),
            "TenCoSo": hotel.get("name", "") or hotel.get("hotel_name", ""),
            "LoaiCoSo": self.map_loai_co_so(hotel.get("type", "")),
            "DiaChiChiTiet": hotel.get("address", ""),
            "SoSao": self.normalize_score(
                hotel.get("stars", 0), scale=5.0
            ),
            "UrlGoc": hotel.get("url", "") or hotel.get("hotel_url", ""),
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": hotel.get("city", "") or hotel.get("province", ""),
            "VungMien": self._detect_region(hotel.get("city", "")),
        }

        reviews = (
                hotel.get("reviews", [])
                or hotel.get("review_list", [])
                or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Vntrip."""
        noi_dung = (
                review.get("body", "")
                or review.get("content", "")
                or review.get("comment", "")
                or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("nationality", "") or ""
        raw_lang = review.get("lang", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang": review.get("author", "") or "Ẩn danh",
            "QuocTich": nationality,
            "NgonNgu": ngon_ngu,
            "LoaiKhach": self.map_loai_khach(
                review.get("guest_type", "")
            ),
            "SoDiem": self.normalize_score(
                review.get("rating", 0), scale=10.0
            ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe": review.get("title", "") or "",
            "NgayDanhGia": self._parse_date(
                review.get("created_at", "")
                or review.get("date", "")
            ),
            "LoaiPhongDaO": review.get("room", "") or "",
            "ReviewHash": review_hash,
            "NhanCamXuc": None,
            "NguonDuLieu": self.SOURCE_NAME,
            "TenLoai": review.get("room", "") or "",
            "Gia": float(review.get("price", 0) or 0),
            "DonViTien": "VND",
            "SucChua": 0,
        }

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
                    str(raw_date)[:len(fmt)], fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None

    def _detect_region(self, city: str) -> str:
        """Detect vùng miền."""
        if not city:
            return "Miền Nam"
        city_lower = city.lower()
        mien_bac = ["hà nội", "ha noi", "hải phòng", "quảng ninh", "sapa", "ninh bình"]
        mien_trung = ["đà nẵng", "da nang", "huế", "hội an", "nha trang", "đà lạt"]
        for k in mien_bac:
            if k in city_lower:
                return "Miền Bắc"
        for k in mien_trung:
            if k in city_lower:
                return "Miền Trung"
        return "Miền Nam"