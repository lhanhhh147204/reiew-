"""
adapters/adapter_foody.py
==========================
Adapter cho nguồn Foody.vn — Phase 2 Nhóm B.

Notes
-----
- Nhóm B: HTML Parse + Pagination
- Cần Captcha (need_captcha=True)
- Foody chủ yếu là nhà hàng/quán ăn — map sang LoaiCoSo phù hợp
- Thang điểm 10
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_html_adapter import BaseHTMLAdapter


class Adapter(BaseHTMLAdapter):
    """Adapter cho Foody.vn."""

    SOURCE_NAME: str = "foody"
    XHR_PATTERN: Optional[str] = None
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (2.5, 5.0),
        "need_captcha": True,
        "session_reset_after": 50,
        "ua_rotate": True,
    }
    SELECTORS: dict[str, str] = {
        "container": ".restaurant-item, .venue-item, .place-card",
        "name": ".restaurant-name, .venue-name, h3.name, h2.name",
        "rating": ".rating-score, .score-number, .point",
        "review": ".review-body, .comment-content, .review-text",
        "date": ".review-date, .comment-time, time[datetime]",
        "reviewer": ".reviewer-name, .user-name, .author-name",
        "next_page": "a.next, .pagination .next a, a[rel='next']",
        "pagination": ".pagination a[href]",
        "address": ".restaurant-address, .venue-address, .address",
        "category": ".restaurant-category, .venue-type, .category",
    }
    PAGINATION_PATTERN: str = "?page={page}"

    # Map loại địa điểm Foody → LoaiCoSo DB
    FOODY_TYPE_MAP: dict[str, str] = {
        "nhà hàng": "Nhà Hàng",
        "quan an": "Nhà Hàng",
        "quán ăn": "Nhà Hàng",
        "cafe": "Cafe",
        "cà phê": "Cafe",
        "bar": "Bar",
        "khách sạn": "Khách Sạn",
        "resort": "Resort",
        "homestay": "Homestay",
        "buffet": "Nhà Hàng",
        "fast food": "Nhà Hàng",
    }

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Foody."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.foody.vn/ha-noi",
            "https://www.foody.vn/ho-chi-minh",
            "https://www.foody.vn/da-nang",
            "https://www.foody.vn/hoi-an",
            "https://www.foody.vn/nha-trang",
            "https://www.foody.vn/da-lat",
        ]

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """
        Extract data từ BeautifulSoup object Foody.

        Parameters
        ----------
        soup : BeautifulSoup
            Parsed HTML từ Foody.

        Returns
        -------
        list[dict]
            Records đã extract.
        """
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            # Thử selector backup
            containers = soup.select(
                "[class*='restaurant'], [class*='venue'], [class*='place']"
            )

        if not containers:
            logger.debug(
                f"foody: Không tìm thấy containers | "
                f"URL có thể đã thay đổi structure"
            )
            return records

        for container in containers:
            try:
                hotel_records = self._extract_venue(container, soup)
                records.extend(hotel_records)
            except Exception as exc:
                logger.debug(f"foody: Lỗi extract venue: {exc}")
                continue

        logger.debug(
            f"foody extract | "
            f"Containers={len(containers)} | "
            f"Records={len(records)}"
        )
        return records

    def _extract_venue(
            self,
            container: BeautifulSoup,
            page_soup: BeautifulSoup,
    ) -> list[dict]:
        """
        Extract thông tin 1 venue từ Foody.

        Parameters
        ----------
        container : BeautifulSoup
            Venue container element.
        page_soup : BeautifulSoup
            Full page soup để extract city từ URL/breadcrumb.

        Returns
        -------
        list[dict]
            Records từ venue này.
        """
        records: list[dict] = []

        # Tên venue
        name_el = container.select_one(self.SELECTORS["name"])
        ten_co_so = name_el.get_text(strip=True) if name_el else ""
        if not ten_co_so:
            return records

        # Địa chỉ
        addr_el = container.select_one(self.SELECTORS["address"])
        dia_chi = addr_el.get_text(strip=True) if addr_el else ""

        # Loại venue
        cat_el = container.select_one(self.SELECTORS["category"])
        raw_type = cat_el.get_text(strip=True).lower() if cat_el else ""
        loai_co_so = self._map_foody_type(raw_type)

        # URL
        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://www.foody.vn{url_goc}"

        # Venue ID
        venue_id = (
                container.get("data-id", "")
                or container.get("data-venue-id", "")
                or url_goc
        )

        # City từ breadcrumb hoặc địa chỉ
        city = self._extract_city_from_page(page_soup) or self._extract_city(dia_chi)

        hotel_info = {
            "MoTa": hashlib.md5(
                f"{self.SOURCE_NAME}_{venue_id}".encode()
            ).hexdigest(),
            "TenCoSo": ten_co_so,
            "LoaiCoSo": loai_co_so,
            "DiaChiChiTiet": dia_chi,
            "SoSao": 0.0,
            "UrlGoc": url_goc,
            "NguonDuLieu": self.SOURCE_NAME,
            "TinhThanh": city,
            "VungMien": self._detect_region(city),
        }

        # Reviews trong container
        review_containers = container.select(
            ".review-item, .comment-item, [class*='review']"
        )

        if review_containers:
            for rev_el in review_containers:
                record = self._extract_review(rev_el, hotel_info)
                if record:
                    records.append(record)
        else:
            # Lấy rating tổng thể nếu không có review riêng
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

    def _extract_review(
            self,
            container: BeautifulSoup,
            hotel_info: dict,
    ) -> Optional[dict]:
        """Extract 1 review từ Foody."""
        review_el = container.select_one(self.SELECTORS["review"])
        noi_dung = review_el.get_text(strip=True) if review_el else ""

        if not noi_dung:
            # Thử lấy text trực tiếp từ container
            noi_dung = container.get_text(strip=True)
            if len(noi_dung) < 10:
                return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        # Reviewer
        reviewer_el = container.select_one(self.SELECTORS["reviewer"])
        ten_khach = reviewer_el.get_text(strip=True) if reviewer_el else "Ẩn danh"

        # Rating
        rating_el = container.select_one(self.SELECTORS["rating"])
        rating_text = rating_el.get_text(strip=True) if rating_el else "0"
        so_diem = self.normalize_score(
            "".join(c for c in rating_text if c.isdigit() or c == "."),
            scale=10.0,
        )

        # Ngày
        date_el = container.select_one(self.SELECTORS["date"])
        ngay_raw = ""
        if date_el:
            ngay_raw = (
                    date_el.get("datetime", "")
                    or date_el.get("content", "")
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
            "DonViTien": "VND",
            "SucChua": 0,
        }

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse HTML response."""
        if isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _map_foody_type(self, raw_type: str) -> str:
        """Map loại venue Foody sang chuẩn DB."""
        if not raw_type:
            return "Nhà Hàng"
        for key, value in self.FOODY_TYPE_MAP.items():
            if key in raw_type:
                return value
        return "Nhà Hàng"

    def _extract_city_from_page(self, soup: BeautifulSoup) -> str:
        """Extract city từ breadcrumb hoặc page title."""
        try:
            breadcrumb = soup.select_one(
                ".breadcrumb, nav[aria-label='breadcrumb']"
            )
            if breadcrumb:
                items = breadcrumb.select("li, span, a")
                if len(items) >= 2:
                    return items[1].get_text(strip=True)
            # Thử từ h1
            h1 = soup.select_one("h1")
            if h1:
                text = h1.get_text(strip=True)
                if "tại" in text.lower():
                    return text.split("tại")[-1].strip()
        except Exception:
            pass
        return ""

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
            "%d %B %Y",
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