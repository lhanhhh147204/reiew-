"""
adapters/adapter_ivivu.py
==========================
Adapter cho nguồn Ivivu.com — Phase 1 Nhóm A.

Notes
-----
- XHR Pattern: ivivu.com/api/v*/hotel*
- JSON response chuẩn
- Thang điểm 10
- Subdomain review.ivivu.com dùng chung adapter này
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from adapters.base_xhr_adapter import BaseXHRAdapter


class Adapter(BaseXHRAdapter):
    """Adapter cho Ivivu.com."""

    SOURCE_NAME: str = "ivivu"
    XHR_PATTERN: str = r"ivivu\.com/api/v\d+/hotel"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (1.5, 3.0),
        "need_captcha": False,
        "session_reset_after": 100,
        "ua_rotate": True,
    }
    FIELD_MAP: dict[str, str] = {
        "property_id":   "MoTa",
        "property_name": "TenCoSo",
        "property_type": "LoaiCoSo",
        "address":       "DiaChiChiTiet",
        "star_rating":   "SoSao",
        "property_url":  "UrlGoc",
        "guest_name":    "TenKhachHang",
        "nationality":   "QuocTich",
        "language":      "NgonNgu",
        "trip_type":     "LoaiKhach",
        "overall_score": "SoDiem",
        "review_body":   "NoiDungBinhLuan",
        "review_title":  "TieuDe",
        "review_date":   "NgayDanhGia",
        "room_type":     "LoaiPhongDaO",
        "city":          "TinhThanh",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Ivivu."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.ivivu.com/khach-san",
            "https://www.ivivu.com/resort",
            "https://www.ivivu.com/villa",
            "https://www.ivivu.com/homestay",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse XHR JSON từ Ivivu API."""
        records: list[dict] = []
        if not raw_data or not isinstance(raw_data, dict):
            return records

        try:
            # Ivivu API: { "success": true, "data": { "properties": [...] } }
            hotels = (
                raw_data.get("data", {}).get("properties", [])
                or raw_data.get("data", {}).get("hotels", [])
                or raw_data.get("properties", [])
                or raw_data.get("hotels", [])
                or []
            )

            for hotel in hotels:
                hotel_records = self._parse_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"ivivu parse | Hotels={len(hotels)} | Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"ivivu parse_response lỗi: {exc}")
            return records

    def _parse_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Ivivu."""
        records: list[dict] = []
        property_id = str(
            hotel.get("property_id", "")
            or hotel.get("id", "")
        )

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{property_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       hotel.get("property_name", "") or hotel.get("name", ""),
            "LoaiCoSo":      self.map_loai_co_so(
                                 hotel.get("property_type", "")
                             ),
            "DiaChiChiTiet": hotel.get("address", ""),
            "SoSao":         self.normalize_score(
                                 hotel.get("star_rating", 0), scale=5.0
                             ),
            "UrlGoc":        hotel.get("property_url", "") or hotel.get("url", ""),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     hotel.get("city", "") or hotel.get("province", ""),
            "VungMien":      self._detect_region(hotel.get("city", "")),
        }

        reviews = (
            hotel.get("reviews", [])
            or hotel.get("guest_reviews", [])
            or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Ivivu."""
        noi_dung = (
            review.get("review_body", "")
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
        raw_lang = review.get("language", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang":    review.get("guest_name", "") or "Ẩn danh",
            "QuocTich":        nationality,
            "NgonNgu":         ngon_ngu,
            "LoaiKhach":       self.map_loai_khach(
                                   review.get("trip_type", "")
                               ),
            "SoDiem":          self.normalize_score(
                                   review.get("overall_score", 0), scale=10.0
                               ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          review.get("review_title", "") or "",
            "NgayDanhGia":     self._parse_date(review.get("review_date", "")),
            "LoaiPhongDaO":    review.get("room_type", "") or "",
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         review.get("room_type", "") or "",
            "Gia":             float(review.get("room_price", 0) or 0),
            "DonViTien":       review.get("currency", "VND") or "VND",
            "SucChua":         int(review.get("capacity", 0) or 0),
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
        mien_bac = ["hà nội", "ha noi", "hải phòng", "quảng ninh", "sapa"]
        mien_trung = ["đà nẵng", "da nang", "huế", "hội an", "nha trang", "đà lạt"]
        for k in mien_bac:
            if k in city_lower:
                return "Miền Bắc"
        for k in mien_trung:
            if k in city_lower:
                return "Miền Trung"
        return "Miền Nam"