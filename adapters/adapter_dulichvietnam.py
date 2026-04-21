"""
adapters/adapter_dulichvietnam.py
==================================
Adapter cho nguồn Dulichvietnam.com.vn — Phase 2 Nhóm B.

Notes
-----
- Nhóm B: HTML Parse + Pagination
- Trang du lịch tổng hợp VN
- Thang điểm 10
- Cần Captcha
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_html_adapter import BaseHTMLAdapter


class Adapter(BaseHTMLAdapter):
    """Adapter cho Dulichvietnam.com.vn."""

    SOURCE_NAME: str = "dulichvietnam"
    XHR_PATTERN: Optional[str] = None
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (2.0, 4.5),
        "need_captcha": True,
        "session_reset_after": 60,
        "ua_rotate": True,
    }
    SELECTORS: dict[str, str] = {
        "container":    ".hotel-item, .tour-item, .destination-card",
        "name":         ".hotel-name, .tour-name, .destination-name, h2, h3",
        "rating":       ".rating, .score, .point, .star-count",
        "review":       ".review-content, .comment, .feedback-text",
        "date":         ".review-date, .post-date, time",
        "reviewer":     ".reviewer, .author, .user-name",
        "next_page":    "a.next, .pagination .next, a[rel='next']",
        "pagination":   ".pagination a",
        "address":      ".address, .location, .hotel-address",
        "star":         ".stars, .star-rating",
    }
    PAGINATION_PATTERN: str = "?page={page}"

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Dulichvietnam."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://dulichvietnam.com.vn/khach-san",
            "https://dulichvietnam.com.vn/resort",
            "https://dulichvietnam.com.vn/homestay",
            "https://dulichvietnam.com.vn/villa",
            "https://dulichvietnam.com.vn/tour",
        ]

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """Extract data từ HTML Dulichvietnam."""
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            containers = soup.select(
                "[class*='hotel'], [class*='tour'], [class*='resort']"
            )

        if not containers:
            logger.debug("dulichvietnam: Không tìm thấy containers")
            return records

        for container in containers:
            try:
                hotel_records = self._extract_item(container)
                records.extend(hotel_records)
            except Exception as exc:
                logger.debug(f"dulichvietnam extract lỗi: {exc}")
                continue

        logger.debug(
            f"dulichvietnam extract | "
            f"Containers={len(containers)} | "
            f"Records={len(records)}"
        )
        return records

    def _extract_item(self, container: BeautifulSoup) -> list[dict]:
        """Extract 1 item từ Dulichvietnam."""
        records: list[dict] = []

        name_el = container.select_one(self.SELECTORS["name"])
        ten_co_so = name_el.get_text(strip=True) if name_el else ""
        if not ten_co_so:
            return records

        addr_el = container.select_one(self.SELECTORS["address"])
        dia_chi = addr_el.get_text(strip=True) if addr_el else ""

        star_el = container.select_one(self.SELECTORS["star"])
        star_text = star_el.get_text(strip=True) if star_el else "0"
        so_sao = self.normalize_score(
            "".join(c for c in star_text if c.isdigit() or c == "."),
            scale=5.0,
        )

        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://dulichvietnam.com.vn{url_goc}"

        item_id = (
            container.get("data-id", "")
            or container.get("id", "")
            or url_goc
        )

        city = self._extract_city(dia_chi)

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{item_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       ten_co_so,
            "LoaiCoSo":      self.map_loai_co_so(
                                 container.get("data-type", "")
                             ),
            "DiaChiChiTiet": dia_chi,
            "SoSao":         so_sao,
            "UrlGoc":        url_goc,
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     city,
            "VungMien":      self._detect_region(city),
        }

        review_containers = container.select(
            ".review-item, .comment-item, .feedback-item"
        )

        if review_containers:
            for rev_el in review_containers:
                record = self._extract_review(rev_el, hotel_info)
                if record:
                    records.append(record)
        else:
            rating_el = container.select_one(self.SELECTORS["rating"])
            rating_text = rating_el.get_text(strip=True) if rating_el else "0"
            so_diem = self.normalize_score(
                "".join(c for c in rating_text if c.isdigit() or c == "."),
                scale=10.0,
            )
            records.append({
                **hotel_info,
                "TenKhachHang":    "Ẩn danh",
                "QuocTich":        "",
                "NgonNgu":         "vi",
                "LoaiKhach":       "",
                "SoDiem":          so_diem,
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
        """Extract 1 review từ Dulichvietnam."""
        review_el = container.select_one(self.SELECTORS["review"])
        noi_dung = review_el.get_text(strip=True) if review_el else ""

        if not noi_dung:
            noi_dung = container.get_text(strip=True)
            if len(noi_dung) < 10:
                return None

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

        return {
            **hotel_info,
            "TenKhachHang":    ten_khach or "Ẩn danh",
            "QuocTich":        "",
            "NgonNgu":         self.classify_language(noi_dung),
            "LoaiKhach":       "",
            "SoDiem":          so_diem,
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          "",
            "NgayDanhGia":     self._parse_date(ngay_raw),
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
        ]
        for fmt in formats:
            try:
                return datetime.strptime(
                    str(raw_date).strip()[:len(fmt)], fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None