"""
adapters/adapter_chudu24.py
============================
Adapter cho nguồn Chudu24.vn — Phase 1 Nhóm A.

Notes
-----
- XHR Pattern: api.chudu24.vn/v*/tour* hoặc /hotel*
- JSON API chuẩn
- Thang điểm 10
- Có cả tour và hotel data
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from adapters.base_xhr_adapter import BaseXHRAdapter


class Adapter(BaseXHRAdapter):
    """Adapter cho Chudu24.vn."""

    SOURCE_NAME: str = "chudu24"
    XHR_PATTERN: str = r"(api\.chudu24\.vn|chudu24\.vn/api)"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (1.5, 3.0),
        "need_captcha": False,
        "session_reset_after": 100,
        "ua_rotate": True,
    }
    FIELD_MAP: dict[str, str] = {
        "id": "MoTa",
        "name": "TenCoSo",
        "type": "LoaiCoSo",
        "address": "DiaChiChiTiet",
        "star": "SoSao",
        "url": "UrlGoc",
        "reviewer": "TenKhachHang",
        "country": "QuocTich",
        "language": "NgonNgu",
        "travel_purpose": "LoaiKhach",
        "point": "SoDiem",
        "review": "NoiDungBinhLuan",
        "subject": "TieuDe",
        "review_date": "NgayDanhGia",
        "room": "LoaiPhongDaO",
        "city": "TinhThanh",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Chudu24."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://chudu24.vn/khach-san",
            "https://chudu24.vn/tour",
            "https://chudu24.vn/resort",
            "https://chudu24.vn/homestay",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """
        Parse XHR JSON từ Chudu24 API.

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
            # Chudu24: { "status": "ok", "data": { "list": [...] } }
            # hoặc { "result": [...] }
            hotels = (
                    raw_data.get("data", {}).get("list", [])
                    or raw_data.get("data", {}).get("hotels", [])
                    or raw_data.get("data", {}).get("items", [])
                    or raw_data.get("result", [])
                    or raw_data.get("hotels", [])
                    or raw_data.get("items", [])
                    or []
            )

            for hotel in hotels:
                hotel_records = self._parse_hotel(hotel)
                records.extend(hotel_records)

            logger.debug(
                f"chudu24 parse | Hotels={len(hotels)} | Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"chudu24 parse_response lỗi: {exc}")
            return records

    def _parse_hotel(self, hotel: dict) -> list[dict]:
        """
        Parse 1 hotel/tour object từ Chudu24.

        Parameters
        ----------
        hotel : dict
            Hotel hoặc tour object từ API.

        Returns
        -------
        list[dict]
            Danh sách records từ hotel này.
        """
        records: list[dict] = []
        item_id = str(
            hotel.get("id", "")
            or hotel.get("hotel_id", "")
            or hotel.get("tour_id", "")
        )

        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{item_id}".encode()
            ).hexdigest(),
            "TenCoSo": (
                    hotel.get("name", "")
                    or hotel.get("hotel_name", "")
                    or hotel.get("tour_name", "")
            ),
            "LoaiCoSo": self.map_loai_co_so(
                hotel.get("type", "")
                or hotel.get("category", "")
            ),
            "DiaChiChiTiet": hotel.get("address", "") or hotel.get("location", ""),
            "SoSao": self.normalize_score(
                hotel.get("star", 0)
                or hotel.get("stars", 0),
                scale=5.0,
            ),
            "UrlGoc": hotel.get("url", "") or hotel.get("link", ""),
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": (
                    hotel.get("city", "")
                    or hotel.get("province", "")
                    or hotel.get("destination", "")
            ),
            "VungMien": self._detect_region(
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

        # Nếu không có reviews nhưng có thông tin hotel → vẫn lưu
        if not reviews and hotel_info["TenCoSo"]:
            records.append({
                **hotel_info,
                "TenKhachHang": "Ẩn danh",
                "QuocTich": "",
                "NgonNgu": "vi",
                "LoaiKhach": "",
                "SoDiem": 0.0,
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

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """
        Parse 1 review từ Chudu24.

        Parameters
        ----------
        review : dict
            Review object từ API.
        hotel_info : dict
            Thông tin hotel đã parse.

        Returns
        -------
        dict or None
            Record đã chuẩn hóa, None nếu không có nội dung.
        """
        noi_dung = (
                review.get("review", "")
                or review.get("content", "")
                or review.get("comment", "")
                or review.get("body", "")
                or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("country", "") or ""
        raw_lang = review.get("language", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        return {
            **hotel_info,
            "TenKhachHang": (
                    review.get("reviewer", "")
                    or review.get("user_name", "")
                    or review.get("author", "")
                    or "Ẩn danh"
            ),
            "QuocTich": nationality,
            "NgonNgu": ngon_ngu,
            "LoaiKhach": self.map_loai_khach(
                review.get("travel_purpose", "")
                or review.get("trip_type", "")
            ),
            "SoDiem": self.normalize_score(
                review.get("point", 0)
                or review.get("score", 0)
                or review.get("rating", 0),
                scale=10.0,
            ),
            "NoiDungBinhLuan": noi_dung,
            "TieuDe": (
                    review.get("subject", "")
                    or review.get("title", "")
                    or ""
            ),
            "NgayDanhGia": self._parse_date(
                review.get("review_date", "")
                or review.get("date", "")
                or review.get("created_at", "")
            ),
            "LoaiPhongDaO": review.get("room", "") or "",
            "ReviewHash": review_hash,
            "NhanCamXuc": None,
            "NguonDuLieu": self.SOURCE_NAME,
            "TenLoai": review.get("room", "") or "",
            "Gia": float(
                review.get("price", 0)
                or review.get("room_price", 0)
                or 0
            ),
            "DonViTien": review.get("currency", "VND") or "VND",
            "SucChua": int(review.get("capacity", 0) or 0),
        }

    def _parse_date(self, raw_date: str) -> Optional[str]:
        """
        Parse ngày từ nhiều format khác nhau.

        Parameters
        ----------
        raw_date : str
            Chuỗi ngày cần parse.

        Returns
        -------
        str or None
            Ngày format 'YYYY-MM-DD' hoặc None.
        """
        if not raw_date:
            return None

        raw_date = str(raw_date).strip()
        formats = [
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%Y/%m/%d",
        ]

        for fmt in formats:
            try:
                return datetime.strptime(
                    raw_date[:len(fmt)], fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                continue

        # Thử Unix timestamp
        try:
            ts = float(raw_date)
            if ts > 1e10:
                ts /= 1000
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
        except (ValueError, OSError, OverflowError):
            pass

        logger.debug(f"chudu24: Không parse được ngày '{raw_date}'")
        return None

    def _detect_region(self, city: str) -> str:
        """
        Detect vùng miền từ tên tỉnh/thành phố.

        Parameters
        ----------
        city : str
            Tên tỉnh/thành phố.

        Returns
        -------
        str
            'Miền Bắc' | 'Miền Trung' | 'Miền Nam'
        """
        if not city:
            return "Miền Nam"

        city_lower = city.lower()

        mien_bac = [
            "hà nội", "ha noi", "hải phòng", "hai phong",
            "quảng ninh", "quang ninh", "hạ long", "ha long",
            "sapa", "sa pa", "lào cai", "lao cai",
            "ninh bình", "ninh binh", "nam định", "nam dinh",
            "thái bình", "thai binh", "hà nam", "ha nam",
            "hưng yên", "hung yen", "hải dương", "hai duong",
            "bắc ninh", "bac ninh", "vĩnh phúc", "vinh phuc",
            "phú thọ", "phu tho", "tuyên quang", "tuyen quang",
            "yên bái", "yen bai", "điện biên", "dien bien",
            "lai châu", "lai chau", "sơn la", "son la",
            "hòa bình", "hoa binh", "bắc giang", "bac giang",
            "cao bằng", "cao bang", "lạng sơn", "lang son",
            "thái nguyên", "thai nguyen", "hà giang", "ha giang",
        ]

        mien_trung = [
            "đà nẵng", "da nang", "huế", "hue",
            "hội an", "hoi an", "quảng nam", "quang nam",
            "quảng ngãi", "quang ngai", "bình định", "binh dinh",
            "quy nhơn", "quy nhon", "phú yên", "phu yen",
            "khánh hòa", "khanh hoa", "nha trang",
            "ninh thuận", "ninh thuan", "bình thuận", "binh thuan",
            "mũi né", "mui ne", "thanh hóa", "thanh hoa",
            "nghệ an", "nghe an", "hà tĩnh", "ha tinh",
            "quảng bình", "quang binh", "quảng trị", "quang tri",
            "thừa thiên", "thua thien", "kon tum",
            "gia lai", "đắk lắk", "dak lak",
            "đắk nông", "dak nong", "lâm đồng", "lam dong",
            "đà lạt", "da lat",
        ]

        for keyword in mien_bac:
            if keyword in city_lower:
                return "Miền Bắc"

        for keyword in mien_trung:
            if keyword in city_lower:
                return "Miền Trung"

        return "Miền Nam"