"""
adapters/adapter_gotadi.py
===========================
Adapter cho nguồn Gotadi.com — Phase 1 Nhóm A.

Notes
-----
- XHR Pattern: api.gotadi.com/hotel*
- JSON API chuẩn
- Thang điểm 10
- Có cả hotel và flight data — chỉ lấy hotel
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from adapters.base_xhr_adapter import BaseXHRAdapter


class Adapter(BaseXHRAdapter):
    """Adapter cho Gotadi.com."""

    SOURCE_NAME: str = "gotadi"
    XHR_PATTERN: str = r"api\.gotadi\.com/hotel"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (1.5, 3.0),
        "need_captcha": False,
        "session_reset_after": 100,
        "ua_rotate": True,
    }
    FIELD_MAP: dict[str, str] = {
        "hotelCode":     "MoTa",
        "hotelName":     "TenCoSo",
        "hotelType":     "LoaiCoSo",
        "hotelAddress":  "DiaChiChiTiet",
        "starNumber":    "SoSao",
        "hotelUrl":      "UrlGoc",
        "guestName":     "TenKhachHang",
        "guestCountry":  "QuocTich",
        "reviewLang":    "NgonNgu",
        "tripPurpose":   "LoaiKhach",
        "reviewPoint":   "SoDiem",
        "reviewContent": "NoiDungBinhLuan",
        "reviewTitle":   "TieuDe",
        "reviewTime":    "NgayDanhGia",
        "roomCategory":  "LoaiPhongDaO",
        "cityName":      "TinhThanh",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Gotadi."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.gotadi.com/hotel",
            "https://www.gotadi.com/hotel/ha-noi",
            "https://www.gotadi.com/hotel/ho-chi-minh",
            "https://www.gotadi.com/hotel/da-nang",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse XHR JSON từ Gotadi API."""
        records: list[dict] = []
        if not raw_data or not isinstance(raw_data, dict):
            return records

        try:
            # Gotadi: { "success": true, "result": { "hotelList": [...] } }
            hotels = (
                raw_data.get("result", {}).get("hotelList", [])
                or raw_data.get("data", {}).get("hotels", [])
                or raw_data.get("hotelList", [])
                or raw_data.get("hotels", [])
                or []
            )

            for hotel in hotels:
                hotel_records = self._parse_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"gotadi parse | Hotels={len(hotels)} | Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"gotadi parse_response lỗi: {exc}")
            return records

    def _parse_hotel(self, hotel: dict) -> list[dict]:
        """Parse 1 hotel từ Gotadi."""
        records: list[dict] = []
        hotel_code = str(
            hotel.get("hotelCode", "")
            or hotel.get("id", "")
        )

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{hotel_code}".encode()
                             ).hexdigest(),
            "TenCoSo":       hotel.get("hotelName", "") or hotel.get("name", ""),
            "LoaiCoSo":      self.map_loai_co_so(hotel.get("hotelType", "")),
            "DiaChiChiTiet": hotel.get("hotelAddress", "") or hotel.get("address", ""),
            "SoSao":         self.normalize_score(
                                 hotel.get("starNumber", 0), scale=5.0
                             ),
            "UrlGoc":        hotel.get("hotelUrl", "") or hotel.get("url", ""),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     hotel.get("cityName", "") or hotel.get("city", ""),
            "VungMien":      self._detect_region(
                                 hotel.get("cityName", "") or hotel.get("city", "")
                             ),
        }

        reviews = (
            hotel.get("reviews", [])
            or hotel.get("reviewList", [])
            or hotel.get("guestReviews", [])
            or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        return records

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Gotadi."""
        noi_dung = (
            review.get("reviewContent", "")
            or review.get("content", "")
            or review.get("comment", "")
            or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("guestCountry", "") or ""
        raw_lang = review.get("reviewLang", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang":    review.get("guestName", "") or "Ẩn danh",
            "QuocTich":        nationality,
            "NgonNgu":         ngon_ngu,
            "LoaiKhach":       self.map_loai_khach(
                                   review.get("tripPurpose", "")
                               ),
            "SoDiem":          self.normalize_score(
                                   review.get("reviewPoint", 0), scale=10.0
                               ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          review.get("reviewTitle", "") or "",
            "NgayDanhGia":     self._parse_date(
                                   review.get("reviewTime", "")
                                   or review.get("date", "")
                               ),
            "LoaiPhongDaO":    review.get("roomCategory", "") or "",
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         review.get("roomCategory", "") or "",
            "Gia":             float(review.get("roomPrice", 0) or 0),
            "DonViTien":       review.get("currency", "VND") or "VND",
            "SucChua":         0,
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