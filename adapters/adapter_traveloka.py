"""
adapters/adapter_traveloka.py
==============================
Adapter cho nguồn Traveloka VN — Phase 1 Nhóm A.

Notes
-----
- XHR Pattern: api.traveloka.com/v*/hotel*
- Nhóm A: XHR/JSON API — không cần Captcha
- Traveloka dùng thang điểm 10
- Hỗ trợ cả hotel và activities
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from adapters.base_xhr_adapter import BaseXHRAdapter


class Adapter(BaseXHRAdapter):
    """Adapter cho Traveloka VN."""

    SOURCE_NAME: str = "traveloka"
    XHR_PATTERN: str = r"api\.traveloka\.com/v\d+/hotel"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (2.0, 4.0),
        "need_captcha": False,
        "session_reset_after": 80,
        "ua_rotate": True,
    }
    FIELD_MAP: dict[str, str] = {
        "hotelId":          "MoTa",
        "hotelName":        "TenCoSo",
        "propertyType":     "LoaiCoSo",
        "address":          "DiaChiChiTiet",
        "starRating":       "SoSao",
        "hotelUrl":         "UrlGoc",
        "reviewerName":     "TenKhachHang",
        "nationality":      "QuocTich",
        "language":         "NgonNgu",
        "travellerType":    "LoaiKhach",
        "reviewScore":      "SoDiem",
        "reviewText":       "NoiDungBinhLuan",
        "reviewTitle":      "TieuDe",
        "reviewDate":       "NgayDanhGia",
        "roomType":         "LoaiPhongDaO",
        "city":             "TinhThanh",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs từ config hoặc mặc định."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.traveloka.com/vi-vn/hotel/vietnam",
            "https://www.traveloka.com/vi-vn/hotel/vietnam/ha-noi",
            "https://www.traveloka.com/vi-vn/hotel/vietnam/ho-chi-minh",
            "https://www.traveloka.com/vi-vn/hotel/vietnam/da-nang",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """
        Parse XHR JSON response từ Traveloka API.

        Parameters
        ----------
        raw_data : Any
            JSON data từ XHR response.

        Returns
        -------
        list[dict]
            Records đã chuẩn hóa.
        """
        records: list[dict] = []
        if not raw_data or not isinstance(raw_data, dict):
            return records

        try:
            # Traveloka API structure:
            # { "data": { "hotelList": [...] } }
            # hoặc { "reply": { "hotels": [...] } }
            hotels = (
                raw_data.get("data", {}).get("hotelList", [])
                or raw_data.get("data", {}).get("hotels", [])
                or raw_data.get("reply", {}).get("hotels", [])
                or raw_data.get("hotels", [])
                or []
            )

            for hotel in hotels:
                hotel_records = self._parse_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"traveloka parse | Hotels={len(hotels)} | Records={len(records)}"
            )
            return records

        except (KeyError, TypeError, AttributeError) as exc:
            logger.error(f"traveloka parse_response lỗi: {exc}")
            return records

    def _parse_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel object từ Traveloka."""
        records: list[dict] = []

        hotel_id = (
            str(hotel.get("hotelId", ""))
            or str(hotel.get("id", ""))
        )
        hotel_info = {
            "MoTa":          self._hash_id(hotel_id),
            "TenCoSo":       hotel.get("hotelName", "") or hotel.get("name", ""),
            "LoaiCoSo":      self.map_loai_co_so(hotel.get("propertyType", "")),
            "DiaChiChiTiet": hotel.get("address", "") or hotel.get("location", ""),
            "SoSao":         self.normalize_score(
                                 hotel.get("starRating", 0), scale=5.0
                             ),
            "UrlGoc":        hotel.get("hotelUrl", "") or hotel.get("url", ""),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     hotel.get("city", "") or hotel.get("cityName", ""),
            "VungMien":      self._detect_region(hotel.get("city", "")),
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

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Traveloka."""
        noi_dung = (
            review.get("reviewText", "")
            or review.get("text", "")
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
            "TenKhachHang":    review.get("reviewerName", "") or "Ẩn danh",
            "QuocTich":        nationality,
            "NgonNgu":         ngon_ngu,
            "LoaiKhach":       self.map_loai_khach(
                                   review.get("travellerType", "")
                               ),
            "SoDiem":          self.normalize_score(
                                   review.get("reviewScore", 0), scale=10.0
                               ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          review.get("reviewTitle", "") or "",
            "NgayDanhGia":     self._parse_date(review.get("reviewDate", "")),
            "LoaiPhongDaO":    review.get("roomType", "") or "",
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         review.get("roomType", "") or "",
            "Gia":             float(review.get("roomPrice", 0) or 0),
            "DonViTien":       review.get("currency", "VND") or "VND",
            "SucChua":         0,
        }

    def _hash_id(self, hotel_id: str) -> str:
        """Hash hotel_id thành CHAR(32)."""
        if not hotel_id:
            return ""
        return hashlib.md5(
            f"{self.SOURCE_NAME}_{hotel_id}".encode("utf-8")
        ).hexdigest()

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
        """Detect vùng miền từ tên thành phố."""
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