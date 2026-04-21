from __future__ import annotations
import hashlib
import re
from datetime import datetime
from typing import Any, Optional
from adapters.base_xhr_adapter import BaseXHRAdapter
import json
from bs4 import BeautifulSoup
from loguru import logger
class Adapter(BaseXHRAdapter):
    SOURCE_NAME: str = "travel_com_vn"
    XHR_PATTERN: str = r"api2\.travel\.com\.vn/core/(Hotel|hotel|Search|search)"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (1.5, 3.0),
        "need_captcha": False,
        "session_reset_after": 100,
        "ua_rotate": True,
    }

    FIELD_MAP: dict[str, str] = {
        "hotel_id":             "MoTa",
        "property_name":        "TenCoSo",
        "property_type":        "LoaiCoSo",
        "address":              "DiaChiChiTiet",
        "star_rating":          "SoSao",
        "url":                  "UrlGoc",
        "reviewer_name":        "TenKhachHang",
        "reviewer_nationality": "QuocTich",
        "reviewer_language":    "NgonNgu",
        "traveler_type":        "LoaiKhach",
        "rating":               "SoDiem",
        "review_text":          "NoiDungBinhLuan",
        "review_title":         "TieuDe",
        "review_date":          "NgayDanhGia",
        "room_type_stayed":     "LoaiPhongDaO",
        "room_price":           "Gia",
        "currency":             "DonViTien",
        "city":                 "TinhThanh",
        "region":               "VungMien",
        "room_type":            "TenLoai",
        "room_capacity":        "SucChua",
    }

    def get_start_urls(self) -> list[str]:
        """
        Trả về danh sách URL danh mục với ngày động và đa dạng loại hình.
        """
        from datetime import datetime, timedelta

        if self._start_urls:
            return self._start_urls

        checkin  = (datetime.now() + timedelta(days=7)).strftime("%d-%m-%Y")
        checkout = (datetime.now() + timedelta(days=8)).strftime("%d-%m-%Y")

        cities = [
            "ha-noi", "ho-chi-minh", "da-nang", "hoi-an",
            "nha-trang", "phu-quoc", "da-lat", "hue",
            "ha-long", "sapa", "mui-ne", "vung-tau",
            "can-tho", "quy-nhon", "ninh-binh", "phan-thiet", "ha-giang"
        ]

        urls = []
        base_url = "https://travel.com.vn"

        for city in cities:
            url = (
                f"{base_url}/hotels/khach-san-tai-{city}.aspx"
                f"?room=1&in={checkin}&out={checkout}"
            )
            urls.append(url)

        return urls

    # --- Sửa lại hàm parse_response duy nhất trong Adapter ---
    async def parse_response(self, data: Any) -> list[dict]:
        records: list[dict] = []
        if not data:
            return records

        # TRƯỜNG HỢP: DỮ LIỆU LÀ HTML
        if isinstance(data, str):
            soup = BeautifulSoup(data, 'html.parser')

            # Tìm danh sách các item tour (Dựa trên cấu trúc thực tế của travel.com.vn/du-lich-viet-nam.aspx)
            items = soup.select('.vtr-item, .box-tour, .card-hotel, .tour-item, [class*="tour-item"]')

            if not items:
                # Nếu không tìm thấy bằng class, thử tìm tất cả các thẻ chứa link tour
                items = soup.find_all('div', class_='item')

            for item in items:
                try:
                    title_tag = item.select_one('.title, h3, h2, .name')
                    if not title_tag: continue

                    price_tag = item.select_one('.price, .current-price')
                    link_tag = item.find('a', href=True)

                    # Trích xuất dữ liệu
                    name = title_tag.get_text(strip=True)
                    url = link_tag['href'] if link_tag else ""
                    price = price_tag.get_text(strip=True) if price_tag else "0"

                    records.append({
                        "TenCoSo": name,
                        "MoTa": self._hash_hotel_id(url),
                        "Gia": price,
                        "NguonDuLieu": self.SOURCE_NAME,
                        "VungMien": "Việt Nam",  # Mặc định vì đây là trang du-lich-viet-nam
                        "NgonNgu": "vi"
                    })
                except Exception as e:
                    continue

            if records:
                logger.success(f"[{self.SOURCE_NAME}] Bóc được {len(records)} records từ HTML")
            return records

        return records
    def _hash_hotel_id(self, hotel_id: str) -> str:
        """MD5 hash hotel_id + SOURCE_NAME để dùng làm dedup key."""
        if not hotel_id:
            return ""
        raw = f"{self.SOURCE_NAME}_{hotel_id}"
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def _parse_date(self, raw_date: str) -> Optional[str]:
        """Parse ngày đánh giá từ nhiều format khác nhau."""
        if not raw_date:
            return None

        raw_date = str(raw_date).strip()

        date_formats = [
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%Y/%m/%d",
            "%d %B %Y",
            "%B %d, %Y",
        ]

        for fmt in date_formats:
            try:
                dt = datetime.strptime(raw_date[:len(fmt)], fmt)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue

        try:
            ts = float(raw_date)
            if ts > 1e10:
                ts /= 1000
            dt = datetime.fromtimestamp(ts)
            return dt.strftime("%Y-%m-%d")
        except (ValueError, OSError, OverflowError):
            pass

        logger.debug(f"Không parse được ngày: '{raw_date}'")
        return None

    def _detect_region(self, city: str) -> str:
        """Detect vùng miền từ tên tỉnh/thành phố."""
        if not city:
            return "Miền Nam"

        city_lower = city.lower()

        mien_bac = [
            "hà nội", "ha noi", "hải phòng", "hai phong",
            "quảng ninh", "quang ninh", "hà long", "ha long",
            "sapa", "sa pa", "lào cai", "lao cai", "ninh bình",
            "ninh binh", "nam định", "nam dinh", "thái bình",
            "thai binh", "hà nam", "ha nam", "hưng yên", "hung yen",
            "hải dương", "hai duong", "bắc ninh", "bac ninh",
            "vĩnh phúc", "vinh phuc", "phú thọ", "phu tho",
            "tuyên quang", "tuyen quang", "yên bái", "yen bai",
            "điện biên", "dien bien", "lai châu", "lai chau",
            "sơn la", "son la", "hòa bình", "hoa binh",
            "bắc giang", "bac giang", "bắc kạn", "bac kan",
            "cao bằng", "cao bang", "lạng sơn", "lang son",
            "thái nguyên", "thai nguyen", "hà giang", "ha giang",
        ]

        mien_trung = [
            "đà nẵng", "da nang", "huế", "hue", "hội an", "hoi an",
            "quảng nam", "quang nam", "quảng ngãi", "quang ngai",
            "bình định", "binh dinh", "quy nhơn", "quy nhon",
            "phú yên", "phu yen", "khánh hòa", "khanh hoa",
            "nha trang", "ninh thuận", "ninh thuan", "phan rang",
            "bình thuận", "binh thuan", "mũi né", "mui ne",
            "thanh hóa", "thanh hoa", "nghệ an", "nghe an",
            "hà tĩnh", "ha tinh", "quảng bình", "quang binh",
            "quảng trị", "quang tri", "thừa thiên", "thua thien",
            "kon tum", "gia lai", "đắk lắk", "dak lak",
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

    def _extract_city_from_address(self, address: str) -> str:
        """Extract tên tỉnh/thành từ address string của travel.com.vn."""
        if not address:
            return ""
        address = address.strip()
        if "Hà Nội" in address or "Ha Noi" in address:
            return "Hà Nội"
        if "Hồ Chí Minh" in address or "Ho Chi Minh" in address:
            return "Hồ Chí Minh"
        if "Việt Nam" in address:
            parts = address.replace("Việt Nam", "").strip()
            tokens = [p.strip() for p in parts.split("  ") if p.strip()]
            if tokens:
                return tokens[-1]
        return ""