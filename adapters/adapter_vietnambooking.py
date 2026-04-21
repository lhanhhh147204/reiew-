"""
adapters/adapter_vietnambooking.py
===================================
Adapter cho nguồn Vietnambooking.com — Phase 2 Nhóm B.

Notes
-----
- Nhóm B: HTML Parse + Pagination
- Cần Captcha (need_captcha=True)
- CSS Selectors để extract data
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
    """Adapter cho Vietnambooking.com."""

    SOURCE_NAME: str = "vietnambooking"
    XHR_PATTERN: Optional[str] = None
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (2.0, 5.0),
        "need_captcha": True,
        "session_reset_after": 60,
        "ua_rotate": True,
    }
    SELECTORS: dict[str, str] = {
        "container":    ".hotel-item, .property-card, .hotel-card",
        "name":         ".hotel-name, .property-name, h2.name",
        "rating":       ".rating-score, .review-score, .score",
        "review":       ".review-content, .comment-text, .review-text",
        "date":         ".review-date, .comment-date, time",
        "reviewer":     ".reviewer-name, .guest-name, .author",
        "next_page":    "a.next-page, li.next a, .pagination .next",
        "pagination":   ".pagination a, .pager a",
        "address":      ".hotel-address, .address, .location",
        "star":         ".star-rating, .stars",
    }
    PAGINATION_PATTERN: str = "?page={page}"

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Vietnambooking."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.vietnambooking.com/khach-san",
            "https://www.vietnambooking.com/resort",
            "https://www.vietnambooking.com/homestay",
        ]

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """
        Extract data từ BeautifulSoup object.

        Parameters
        ----------
        soup : BeautifulSoup
            Parsed HTML.

        Returns
        -------
        list[dict]
            Records đã extract.
        """
        records: list[dict] = []

        # Tìm tất cả hotel containers
        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            logger.debug(
                f"vietnambooking: Không tìm thấy containers | "
                f"Selector={self.SELECTORS['container']}"
            )
            return records

        for container in containers:
            try:
                hotel_records = self._extract_hotel(container)
                records.extend(hotel_records)
            except Exception as exc:
                logger.debug(f"vietnambooking: Lỗi extract hotel: {exc}")
                continue

        logger.debug(
            f"vietnambooking extract | "
            f"Containers={len(containers)} | "
            f"Records={len(records)}"
        )
        return records

    def _extract_hotel(self, container: BeautifulSoup) -> list[dict]:
        """Extract thông tin 1 hotel từ container element."""
        records: list[dict] = []

        # Tên cơ sở
        name_el = container.select_one(self.SELECTORS["name"])
        ten_co_so = name_el.get_text(strip=True) if name_el else ""

        # Địa chỉ
        addr_el = container.select_one(self.SELECTORS["address"])
        dia_chi = addr_el.get_text(strip=True) if addr_el else ""

        # Số sao
        star_el = container.select_one(self.SELECTORS["star"])
        so_sao_text = star_el.get_text(strip=True) if star_el else "0"
        so_sao = self.normalize_score(
            "".join(filter(lambda c: c.isdigit() or c == ".", so_sao_text)),
            scale=5.0,
        )

        # URL
        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://www.vietnambooking.com{url_goc}"

        # Hotel ID từ URL hoặc data attribute
        hotel_id = (
            container.get("data-id", "")
            or container.get("data-hotel-id", "")
            or url_goc
        )

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{hotel_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       ten_co_so,
            "LoaiCoSo":      self.map_loai_co_so(
                                 container.get("data-type", "")
                             ),
            "DiaChiChiTiet": dia_chi,
            "SoSao":         so_sao,
            "UrlGoc":        url_goc,
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     self._extract_city(dia_chi),
            "VungMien":      self._detect_region(dia_chi),
        }

        # Tìm reviews trong container
        review_containers = container.select(
            ".review-item, .comment-item, .review-block"
        )

        if review_containers:
            for rev_container in review_containers:
                record = self._extract_review(rev_container, hotel_info)
                if record:
                    records.append(record)
        else:
            # Không có review — lưu thông tin hotel
            records.append({
                **hotel_info,
                "TenKhachHang":    "Ẩn danh",
                "QuocTich":        "",
                "NgonNgu":         "vi",
                "LoaiKhach":       "",
                "SoDiem":          0.0,
                "NoiDungBinhLuan": None,
                "TieuDe":          "",
                "NgayDanhGia":     None,
                "LoaiPhongDaO":    "",
                "ReviewHash":      None,
                "NhanCamXuc":      None,
                "TenLoai":         "",
                "Gia":             0.0,
                "DonViTien":       "VND",
                "SucChua":         0,
            })

        return records

    def _extract_review(
        self,
        container: BeautifulSoup,
        hotel_info: dict,
    ) -> Optional[dict]:
        """Extract 1 review từ review container."""
        # Nội dung review
        review_el = container.select_one(self.SELECTORS["review"])
        noi_dung = review_el.get_text(strip=True) if review_el else ""

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        # Tên reviewer
        reviewer_el = container.select_one(self.SELECTORS["reviewer"])
        ten_khach = reviewer_el.get_text(strip=True) if reviewer_el else "Ẩn danh"

        # Điểm đánh giá
        rating_el = container.select_one(self.SELECTORS["rating"])
        rating_text = rating_el.get_text(strip=True) if rating_el else "0"
        so_diem = self.normalize_score(
            "".join(filter(lambda c: c.isdigit() or c == ".", rating_text)),
            scale=10.0,
        )

        # Ngày đánh giá
        date_el = container.select_one(self.SELECTORS["date"])
        ngay_raw = ""
        if date_el:
            ngay_raw = (
                date_el.get("datetime", "")
                or date_el.get("content", "")
                or date_el.get_text(strip=True)
            )
        ngay_danh_gia = self._parse_date(ngay_raw)

        # Ngôn ngữ
        ngon_ngu = self.classify_language(noi_dung)

        return {
            **hotel_info,
            "TenKhachHang":    ten_khach or "Ẩn danh",
            "QuocTich":        "",
            "NgonNgu":         ngon_ngu,
            "LoaiKhach":       "",
            "SoDiem":          so_diem,
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          "",
            "NgayDanhGia":     ngay_danh_gia,
            "LoaiPhongDaO":    "",
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         "",
            "Gia":             0.0,
            "DonViTien":       "VND",
            "SucChua":         0,
        }

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse HTML response."""
        if isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _extract_city(self, address: str) -> str:
        """Extract tên tỉnh/thành từ địa chỉ."""
        if not address:
            return ""
        # Thường tỉnh/thành là phần cuối của địa chỉ
        parts = [p.strip() for p in address.split(",")]
        return parts[-1] if parts else ""

    def _detect_region(self, address: str) -> str:
        """Detect vùng miền từ địa chỉ."""
        if not address:
            return "Miền Nam"
        addr_lower = address.lower()
        mien_bac = [
            "hà nội", "ha noi", "hải phòng", "quảng ninh",
            "sapa", "ninh bình", "hà long",
        ]
        mien_trung = [
            "đà nẵng", "da nang", "huế", "hội an",
            "nha trang", "đà lạt", "quy nhơn",
        ]
        for k in mien_bac:
            if k in addr_lower:
                return "Miền Bắc"
        for k in mien_trung:
            if k in addr_lower:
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