"""
adapters/adapter_klook.py
==========================
Adapter cho nguồn Klook.com — Phase 3 Nhóm C.

Notes
-----
- Nhóm C: Hybrid (XHR + HTML + Cookie/Session)
- Trang đặt tour/hoạt động du lịch
- Anti-bot mạnh — cần Captcha
- Thang điểm 5 → chuẩn hóa về 10
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_hybrid_adapter import BaseHybridAdapter


class Adapter(BaseHybridAdapter):
    """Adapter cho Klook.com."""

    SOURCE_NAME: str = "klook"
    XHR_PATTERN: Optional[str] = r"klook\.com/api|api\.klook\.com"
    ANTI_BOT_STRATEGY: dict = {
        "delay_range": (3.0, 6.0),
        "need_captcha": True,
        "session_reset_after": 35,
        "ua_rotate": True,
        "mobile_ua": True,
    }
    COOKIE_FILE: str = "klook_cookies.json"
    USE_MOBILE_UA: bool = True
    SELECTORS: dict[str, str] = {
        "container":    ".activity-card, .product-card, [data-testid='activity-card']",
        "name":         ".activity-name, .product-title, h3.title",
        "rating":       ".rating-score, .review-score, .score",
        "review":       ".review-content, .comment-text, .review-body",
        "date":         ".review-date, time[datetime]",
        "reviewer":     ".reviewer-name, .user-name",
        "next_page":    ".pagination-next, a.next",
        "pagination":   ".pagination a[href]",
        "address":      ".activity-location, .location, .address",
        "star":         ".star-rating, .rating-stars",
    }
    PAGINATION_PATTERN: str = "?page={page}"

    def get_start_urls(self) -> list[str]:
        """Trả về start URLs Klook."""
        if self._start_urls:
            return self._start_urls
        return [
            "https://www.klook.com/vi/vietnam",
            "https://www.klook.com/vi/city/1-hanoi-things-to-do",
            "https://www.klook.com/vi/city/2-ho-chi-minh-city-things-to-do",
            "https://www.klook.com/vi/city/3-da-nang-things-to-do",
            "https://www.klook.com/vi/city/4-hoi-an-things-to-do",
        ]

    def parse_response(self, raw_data: Any) -> list[dict]:
        """Parse hybrid response."""
        if isinstance(raw_data, dict):
            return self._parse_xhr_data(raw_data)
        elif isinstance(raw_data, str):
            return self.parse_html(raw_data)
        return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """Parse XHR JSON từ Klook API."""
        records: list[dict] = []

        try:
            # Klook API: { "result": { "data": { "activityList": [...] } } }
            activities = (
                json_data.get("result", {})
                         .get("data", {})
                         .get("activityList", [])
                or json_data.get("data", {}).get("activities", [])
                or json_data.get("activities", [])
                or json_data.get("items", [])
                or []
            )

            for activity in activities:
                act_records = self._parse_xhr_activity(activity)
                records.extend(act_records)

            logger.debug(
                f"klook XHR parse | "
                f"Activities={len(activities)} | "
                f"Records={len(records)}"
            )
            return records

        except (KeyError, TypeError) as exc:
            logger.error(f"klook _parse_xhr_data lỗi: {exc}")
            return records

    def _parse_xhr_activity(self, activity: dict) -> list[dict]:
        """Parse 1 activity từ Klook XHR."""
        records: list[dict] = []

        activity_id = str(
            activity.get("activityId", "")
            or activity.get("id", "")
        )

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{activity_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       (
                activity.get("activityName", "")
                or activity.get("name", "")
                or activity.get("title", "")
            ),
            "LoaiCoSo":      self.map_loai_co_so(
                activity.get("activityType", "")
                or activity.get("category", "")
            ),
            "DiaChiChiTiet": (
                activity.get("location", {}).get("address", "")
                if isinstance(activity.get("location"), dict)
                else activity.get("address", "")
                or activity.get("location", "")
            ),
            "SoSao":         0.0,
            "UrlGoc":        (
                activity.get("activityUrl", "")
                or activity.get("url", "")
                or f"https://www.klook.com/vi/activity/{activity_id}"
            ),
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     (
                activity.get("city", {}).get("name", "")
                if isinstance(activity.get("city"), dict)
                else activity.get("cityName", "")
                or activity.get("city", "")
            ),
            "VungMien":      self._detect_region(
                activity.get("cityName", "")
                or activity.get("city", "")
            ),
        }

        reviews = (
            activity.get("reviews", [])
            or activity.get("reviewList", [])
            or activity.get("comments", [])
            or []
        )

        for review in reviews:
            record = self._parse_review(review, hotel_info)
            if record:
                records.append(record)

        if not reviews and hotel_info["TenCoSo"]:
            # Lưu thông tin activity dù không có review
            rating = activity.get("overallRating", 0) or activity.get("rating", 0)
            records.append({
                **hotel_info,
                "TenKhachHang":    "Ẩn danh",
                "QuocTich":        "",
                "NgonNgu":         "vi",
                "LoaiKhach":       "",
                "SoDiem":          self.normalize_score(rating, scale=5.0),
                "NoiDungBinhLuan": None,
                "TieuDe":          "",
                "NgayDanhGia":     None,
                "LoaiPhongDaO":    "",
                "ReviewHash":      None,
                "NhanCamXuc":      None,
                "TenLoai":         "",
                "Gia":             float(
                    activity.get("price", {}).get("amount", 0)
                    if isinstance(activity.get("price"), dict)
                    else activity.get("price", 0)
                    or 0
                ),
                "DonViTien":       (
                    activity.get("price", {}).get("currency", "USD")
                    if isinstance(activity.get("price"), dict)
                    else "USD"
                ),
                "SucChua":         0,
            })

        return records

    def _parse_review(self, review: dict, hotel_info: dict) -> Optional[dict]:
        """Parse 1 review từ Klook XHR."""
        noi_dung = (
            review.get("reviewContent", "")
            or review.get("content", "")
            or review.get("comment", "")
            or review.get("text", "")
            or ""
        ).strip()

        if not noi_dung:
            return None

        review_hash = hashlib.md5(
            noi_dung.lower().encode("utf-8")
        ).hexdigest()

        nationality = review.get("nationality", "") or ""
        raw_lang = review.get("language", "") or review.get("lang", "") or ""
        ngon_ngu = (
            raw_lang.lower()
            if raw_lang and len(raw_lang) == 2
            else self.classify_language(noi_dung, nationality)
        )

        # Klook dùng thang 5 → normalize về 10
        raw_rating = (
            review.get("rating", 0)
            or review.get("score", 0)
            or review.get("reviewScore", 0)
            or 0
        )
        so_diem = self.normalize_score(raw_rating, scale=5.0)

        return {
            **hotel_info,
            "TenKhachHang":    (
                review.get("reviewerName", "")
                or review.get("userName", "")
                or review.get("author", "")
                or "Ẩn danh"
            ),
            "QuocTich":        nationality,
            "NgonNgu":         ngon_ngu,
            "LoaiKhach":       self.map_loai_khach(
                review.get("travelType", "")
                or review.get("tripType", "")
            ),
            "SoDiem":          so_diem,
            "NoiDungBinhLuan": noi_dung,
            "TieuDe":          (
                review.get("reviewTitle", "")
                or review.get("title", "")
                or ""
            ),
            "NgayDanhGia":     self._parse_date(
                review.get("reviewDate", "")
                or review.get("date", "")
                or review.get("createdAt", "")
            ),
            "LoaiPhongDaO":    "",
            "ReviewHash":      review_hash,
            "NhanCamXuc":      None,
            "NguonDuLieu":     self.SOURCE_NAME,
            "TenLoai":         "",
            "Gia":             0.0,
            "DonViTien":       "USD",
            "SucChua":         0,
        }

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """Extract từ HTML Klook khi XHR không bắt được."""
        records: list[dict] = []

        containers = soup.select(self.SELECTORS["container"])
        if not containers:
            containers = soup.select(
                "[class*='activity'], [class*='product'], [class*='card']"
            )

        for container in containers:
            try:
                records.extend(self._extract_activity_html(container))
            except Exception as exc:
                logger.debug(f"klook HTML extract lỗi: {exc}")

        logger.debug(
            f"klook HTML extract | "
            f"Containers={len(containers)} | "
            f"Records={len(records)}"
        )
        return records

    def _extract_activity_html(self, container: BeautifulSoup) -> list[dict]:
        """Extract 1 activity từ HTML Klook."""
        records: list[dict] = []

        name_el = container.select_one(self.SELECTORS["name"])
        ten_co_so = name_el.get_text(strip=True) if name_el else ""
        if not ten_co_so:
            return records

        addr_el = container.select_one(self.SELECTORS["address"])
        dia_chi = addr_el.get_text(strip=True) if addr_el else ""

        link_el = container.select_one("a[href]")
        url_goc = link_el.get("href", "") if link_el else ""
        if url_goc and not url_goc.startswith("http"):
            url_goc = f"https://www.klook.com{url_goc}"

        item_id = (
            container.get("data-activity-id", "")
            or container.get("data-id", "")
            or url_goc
        )

        city = self._extract_city(dia_chi)

        hotel_info = {
            "MoTa":          hashlib.md5(
                                 f"{self.SOURCE_NAME}_{item_id}".encode()
                             ).hexdigest(),
            "TenCoSo":       ten_co_so,
            "LoaiCoSo":      "Tour",
            "DiaChiChiTiet": dia_chi,
            "SoSao":         0.0,
            "UrlGoc":        url_goc,
            "NguonDuLieu":   self.SOURCE_NAME,
            "TinhThanh":     city,
            "VungMien":      self._detect_region(city),
        }

        rating_el = container.select_one(self.SELECTORS["rating"])
        rating_text = rating_el.get_text(strip=True) if rating_el else "0"
        so_diem = self.normalize_score(
            "".join(c for c in rating_text if c.isdigit() or c == "."),
            scale=5.0,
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
            "DonViTien":       "USD",
            "SucChua":         0,
        })

        return records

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
        city_lower = city.lower() if isinstance(city, str) else ""
        mien_bac = ["hà nội", "ha noi", "hanoi", "hải phòng", "quảng ninh", "sapa"]
        mien_trung = ["đà nẵng", "da nang", "danang", "huế", "hội an", "nha trang", "đà lạt"]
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
            "%Y-%m-%dT%H:%M:%S.%f",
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