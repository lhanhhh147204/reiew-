"""
adapters/adapter_mytour.py
===========================
Adapter cho nguồn Mytour.vn — Phase 1 Nhóm A.

Notes
-----
- XHR Pattern: mytour.vn/api/hotel*
- REST API chuẩn, JSON response
- Thang điểm 10
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from adapters.base_xhr_adapter import BaseXHRAdapter


class Adapter(BaseXHRAdapter):
    """Adapter cho Mytour.vn."""

    SOURCE_NAME: str = "mytour"
    XHR_PATTERN: str = r"mytour\.vn/api/hotel"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (1.5, 3.0),
        "need_captcha": False,
        "session_reset_after": 100,
        "ua_rotate": True,
    }
    FIELD_MAP: dict[str, str] = {
        "hotel_id":      "MoTa",
        "hotel_name":    "TenCoSo",
        "hotel_type":    "LoaiCoSo",
        "address":       "DiaChiChiTiet",
        "star":          "SoSao",
        "url":           "UrlGoc",
        "user_name":     "TenKhachHang",
        "country":       "QuocTich",
        "lang":          "NgonNgu",
        "travel_type":   "LoaiKhach",
        "score":         "SoDiem",
        "comment":       "NoiDungBinhLuan",
        "title":         "TieuDe",
        "date":          "NgayDanhGia",
        "room_name":     "LoaiPhongDaO",
        "city":          "TinhThanh",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Mytour."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.mytour.vn/khach-san",
            "https://www.mytour.vn/resort",
            "https://www.mytour.vn/homestay",
            "https://www.mytour.vn/villa",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse XHR JSON từ Mytour API."""
        records: list[dict] = []
        if not raw_data or not isinstance(raw_data, dict):
            return records

        try:
            # Mytour API: { "status": true, "data": { "hotels": [...] } }
            hotels = (
                raw_data.get("data", {}).get("hotels", [])
                or raw_data.get("data", {}).get("items", [])
                or raw_data.get("hotels", [])
                or raw_data.get("items", [])
                or []
            )

            for hotel in hotels:
                hotel_records = self._parse_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"mytour parse | Hotels={len(hotels)} | Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"mytour parse_response lỗi: {exc}")
            return records

    def _parse_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Mytour."""
        records: list[dict] = []
        hotel_id = str(hotel.get("hotel_id", "") or hotel.get("id", ""))

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{hotel_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       hotel.get("hotel_name", "") or hotel.get("name", ""),
            "LoaiCoSo":      self.map_loai_co_so(
                                 hotel.get("hotel_type", "") or hotel.get("type", "")
                             ),
            "DiaChiChiTiet": hotel.get("address", ""),
            "SoSao":         self.normalize_score(
                                 hotel.get("star", 0), scale=5.0
                             ),
            "UrlGoc":        hotel.get("url", ""),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     hotel.get("city", "") or hotel.get("province", ""),
            "VungMien":      self._detect_region(hotel.get("city", "")),
        }

        reviews = hotel.get("reviews", []) or hotel.get("comments", []) or []
        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Mytour."""
        noi_dung = (
            review.get("comment", "")
            or review.get("content", "")
            or review.get("text", "")
            or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("country", "") or ""
        raw_lang = review.get("lang", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang": review.get("user_name", "") or "Ẩn danh",
            "QuocTich": nationality,
            "NgonNgu": ngon_ngu,
            "LoaiKhach": self.map_loai_khach(
                review.get("travel_type", "")
            ),
            "SoDiem": self.normalize_score(
                review.get("score", 0), scale=10.0
            ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe": review.get("title", "") or "",
            "NgayDanhGia": self._parse_date(review.get("date", "")),
            "LoaiPhongDaO": review.get("room_name", "") or "",
            "ReviewHash": review_hash,
            "NhanCamXuc": None,
            "NguonDuLieu": self.SOURCE_NAME,
            "TenLoai": review.get("room_name", "") or "",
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
        """Detect vùng miền từ tên thành phố."""
        if not city:
            return "Miền Nam"
        city_lower = city.lower()
        mien_bac = ["hà nội", "ha noi", "hải phòng", "quảng ninh", "sapa", "ninh bình"]
        mien_trung = ["đà nẵng", "da nang", "huế", "hội an", "nha trang", "đà lạt", "quy nhơn"]
        for k in mien_bac:
            if k in city_lower:
                return "Miền Bắc"
        for k in mien_trung:
            if k in city_lower:
                return "Miền Trung"
        return "Miền Nam"