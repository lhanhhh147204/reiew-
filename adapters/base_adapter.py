"""
adapters/base_adapter.py
=========================
Base class cho tất cả adapters.

Classes
-------
BaseAdapter
    Abstract base class với proxy support, anti-bot config, và helper methods.

Notes
-----
- Tất cả adapters phải kế thừa từ class này
- Bắt buộc implement: parse_response(), get_start_urls()
- Tuỳ chọn implement: get_next_page_url() để hỗ trợ pagination động
- Helper methods: normalize_score, classify_language,
  map_loai_co_so, map_loai_khach, tao_review_hash,
  clean_text, extract_number, safe_get
"""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

from loguru import logger


class BaseAdapter(ABC):
    """
    Abstract base class cho tất cả adapters.

    Attributes
    ----------
    SOURCE_NAME : str
        Tên nguồn dữ liệu (unique), VD: "agoda", "booking".
    BASE_URL : str
        Domain gốc của nguồn, VD: "https://www.agoda.com".
    XHR_PATTERN : str or None
        Regex pattern để bắt XHR/Fetch requests trong Playwright.
        None = chỉ parse HTML.
        VD: r"/api/v\\d+/reviews" hoặc r"graphql"
    USE_MOBILE_UA : bool
        True = dùng mobile user-agent (cho nguồn có mobile-only API).
    PAGINATION_PATTERN : str
        Pattern URL phân trang, dùng {page} làm placeholder.
        VD: "?page={page}", "&pageIndex={page}", "/p{page}"
    ANTI_BOT_STRATEGY : dict
        Cấu hình chống bot:
        - delay_range: (min, max) giây giữa requests
        - need_captcha: True nếu cần giải captcha
        - session_reset_after: số request trước khi reset session/proxy
        - ua_rotate: True = xoay user-agent mỗi request
        - mobile_ua: True = dùng mobile UA
    _start_urls : list[str]
        Start URLs inject từ adapter_registry.py.
    """

    SOURCE_NAME: str = "base"
    BASE_URL: str = ""
    XHR_PATTERN: Optional[str] = None
    USE_MOBILE_UA: bool = False
    PAGINATION_PATTERN: str = "?page={page}"

    ANTI_BOT_STRATEGY: dict = {
        "delay_range":         (2.0, 4.0),
        "need_captcha":        False,
        "session_reset_after": 80,
        "ua_rotate":           True,
        "mobile_ua":           False,
    }

    def __init__(self) -> None:
        self._start_urls: list[str] = []

    # ── Abstract Methods (BẮT BUỘC implement) ────────────────

    @abstractmethod
    def get_start_urls(self) -> list[str]:
        """
        Trả về danh sách start URLs để bắt đầu crawl.

        Returns
        -------
        list[str]
            Danh sách URLs (listing pages, search pages, v.v.)

        Examples
        --------
        def get_start_urls(self):
            return [
                "https://www.agoda.com/vietnam/hotels/",
                "https://www.agoda.com/vietnam/resorts/",
            ]
        """
        ...

    @abstractmethod
    def parse_response(self, raw_data: Any) -> list[dict]:
        """
        Parse response data thành list records chuẩn hóa.

        Parameters
        ----------
        raw_data : Any
            - str: HTML content từ Playwright page.content()
            - dict: JSON data từ XHR interceptor.

        Returns
        -------
        list[dict]
            Danh sách records. Mỗi record là 1 item (hotel, tour, review...).
            Nên bao gồm ít nhất: source_name, url, title.

        Notes
        -----
        - Kiểm tra type(raw_data) để phân biệt HTML vs JSON
        - Không raise exception — log lỗi và trả về [] nếu parse thất bại
        """
        ...

    # ── Optional Override ────────────────────────────────────

    def get_next_page_url(
        self,
        current_url: str,
        page_num: int,
        html_content: str = "",
    ) -> Optional[str]:
        """
        Build URL trang tiếp theo.

        Override nếu nguồn dùng pagination phức tạp (cursor, token...).
        Mặc định dùng PAGINATION_PATTERN.

        Parameters
        ----------
        current_url : str
            URL trang hiện tại.
        page_num : int
            Số trang tiếp theo.
        html_content : str
            HTML trang hiện tại (dùng để tìm "next" button nếu cần).

        Returns
        -------
        str or None
            URL trang tiếp theo. None = không còn trang nào.
        """
        return None  # crawl_url.py sẽ dùng PAGINATION_PATTERN mặc định

    # ── Scale Target ─────────────────────────────────────────

    def estimate_pages_for_target(self, target_records: int, records_per_page: int = 20) -> int:
        """
        Ước tính số trang cần crawl để đạt target records.

        Parameters
        ----------
        target_records : int
            Số records cần thu thập (VD: 1_000_000).
        records_per_page : int
            Số records mỗi trang (mặc định 20).

        Returns
        -------
        int
            Số trang cần crawl.

        Examples
        --------
        >>> adapter.estimate_pages_for_target(1_000_000, records_per_page=25)
        40000
        """
        import math
        pages = math.ceil(target_records / max(records_per_page, 1))
        logger.info(
            f"[{self.SOURCE_NAME}] Target {target_records:,} records "
            f"≈ {pages:,} pages (×{records_per_page}/page)"
        )
        return pages

    # ── Helper: Text Cleaning ────────────────────────────────

    def clean_text(self, text: Any, max_length: int = 0) -> str:
        """
        Làm sạch text: strip whitespace, chuẩn hóa khoảng trắng.

        Parameters
        ----------
        text : Any
            Chuỗi cần làm sạch.
        max_length : int
            Cắt chuỗi nếu > max_length (0 = không cắt).

        Returns
        -------
        str
            Chuỗi đã làm sạch.
        """
        if not text:
            return ""
        result = re.sub(r"\s+", " ", str(text)).strip()
        if max_length > 0:
            result = result[:max_length]
        return result

    def extract_number(self, text: Any, default: float = 0.0) -> float:
        """
        Trích xuất số đầu tiên từ chuỗi.

        Parameters
        ----------
        text : Any
            Chuỗi chứa số, VD: "4.5/5", "1,234 reviews", "$99.99".
        default : float
            Giá trị mặc định nếu không tìm thấy số.

        Returns
        -------
        float

        Examples
        --------
        >>> adapter.extract_number("4.5/5")
        4.5
        >>> adapter.extract_number("1,234 reviews")
        1234.0
        """
        if text is None:
            return default
        text_str = str(text).replace(",", "")
        match = re.search(r"[\d]+(?:\.\d+)?", text_str)
        if match:
            try:
                return float(match.group())
            except ValueError:
                pass
        return default

    def safe_get(self, data: dict, *keys, default: Any = None) -> Any:
        """
        Lấy giá trị nested dict an toàn (không raise KeyError).

        Parameters
        ----------
        data : dict
            Dict gốc.
        *keys : str
            Chuỗi keys theo thứ tự nested.
        default : Any
            Giá trị mặc định nếu không tìm thấy.

        Returns
        -------
        Any

        Examples
        --------
        >>> self.safe_get(data, "hotel", "rating", "score", default=0)
        """
        try:
            for key in keys:
                if isinstance(data, dict):
                    data = data.get(key)
                elif isinstance(data, list) and isinstance(key, int):
                    data = data[key]
                else:
                    return default
                if data is None:
                    return default
            return data
        except (KeyError, IndexError, TypeError):
            return default

    def build_absolute_url(self, path: str) -> str:
        """
        Chuyển relative URL thành absolute URL.

        Parameters
        ----------
        path : str
            Relative hoặc absolute path.

        Returns
        -------
        str
            Absolute URL với BASE_URL.

        Examples
        --------
        >>> adapter.build_absolute_url("/hotel/123")
        "https://www.agoda.com/hotel/123"
        """
        if not path:
            return ""
        if path.startswith("http"):
            return path
        return urljoin(self.BASE_URL, path)

    # ── Helper: Score Normalization ──────────────────────────

    def normalize_score(
        self,
        raw_score: Any,
        scale: float = 10.0,
    ) -> float:
        """
        Chuẩn hóa điểm về thang 10.

        Parameters
        ----------
        raw_score : Any
            Điểm gốc (str, int, float).
        scale : float
            Thang điểm gốc (5.0, 10.0, 100.0 ...).

        Returns
        -------
        float
            Điểm trong [0.0, 10.0].

        Examples
        --------
        >>> adapter.normalize_score(4.5, scale=5.0)
        9.0
        >>> adapter.normalize_score(85, scale=100.0)
        8.5
        >>> adapter.normalize_score("8.6/10")
        8.6
        """
        try:
            if raw_score is None or raw_score == "":
                return 0.0

            if isinstance(raw_score, str):
                raw_score = re.sub(r"[^\d.]", "", raw_score.split("/")[0])
                if not raw_score:
                    return 0.0

            score = float(raw_score)
            if scale <= 0:
                return 0.0

            normalized = (score / scale) * 10.0
            return round(max(0.0, min(10.0, normalized)), 1)

        except (ValueError, TypeError, ZeroDivisionError):
            return 0.0

    # ── Helper: Language Detection ───────────────────────────

    def classify_language(
        self,
        text: str,
        nationality: str = "",
    ) -> str:
        """
        Phân loại ngôn ngữ từ text.

        Parameters
        ----------
        text : str
            Nội dung cần phân loại.
        nationality : str
            Quốc tịch gợi ý (fallback).

        Returns
        -------
        str
            Mã ngôn ngữ ISO 2 ký tự: vi/en/zh/ja/ko/fr/de/ru.
        """
        if not text or len(text.strip()) < 3:
            return "vi"

        text_lower = text.lower()

        # Vietnamese
        vi_chars = set(
            "àáâãèéêìíòóôõùúýăđơư"
            "ạảấầẩẫậắằẳẵặẹẻẽếềểễệ"
            "ỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ"
        )
        if sum(1 for c in text_lower if c in vi_chars) > 2:
            return "vi"

        # Chinese
        if sum(1 for c in text if "\u4e00" <= c <= "\u9fff") > 2:
            return "zh"

        # Japanese
        if sum(
            1 for c in text
            if "\u3040" <= c <= "\u309f" or "\u30a0" <= c <= "\u30ff"
        ) > 2:
            return "ja"

        # Korean
        if sum(1 for c in text if "\uac00" <= c <= "\ud7a3") > 2:
            return "ko"

        # English keywords
        en_words = ["the", "and", "was", "were", "good", "great",
                    "nice", "clean", "staff", "room", "hotel"]
        if sum(1 for w in en_words if f" {w} " in f" {text_lower} ") >= 2:
            return "en"

        # Nationality fallback
        nat_map = {
            "china": "zh", "taiwan": "zh", "hong kong": "zh",
            "japan": "ja", "korea": "ko", "south korea": "ko",
            "france": "fr", "germany": "de", "russia": "ru",
            "usa": "en", "uk": "en", "australia": "en",
            "canada": "en", "singapore": "en", "vietnam": "vi",
        }
        nat_lower = nationality.lower()
        for country, lang in nat_map.items():
            if country in nat_lower:
                return lang

        return "en"

    # ── Helper: Type Mapping ─────────────────────────────────

    def map_loai_co_so(self, raw_type: str) -> str:
        """
        Map loại cơ sở lưu trú về chuẩn.

        Parameters
        ----------
        raw_type : str
            Loại gốc từ nguồn.

        Returns
        -------
        str
            Một trong: Khách Sạn / Resort / Homestay / Villa /
            Hostel / Nhà Nghỉ / Căn Hộ / Tour / Nhà Hàng.
        """
        if not raw_type:
            return "Khách Sạn"

        raw_lower = raw_type.lower().strip()

        type_map = {
            "hotel":        "Khách Sạn",
            "khach san":    "Khách Sạn",
            "khách sạn":    "Khách Sạn",
            "resort":       "Resort",
            "homestay":     "Homestay",
            "home stay":    "Homestay",
            "villa":        "Villa",
            "biet thu":     "Villa",
            "biệt thự":     "Villa",
            "hostel":       "Hostel",
            "nha nghi":     "Nhà Nghỉ",
            "nhà nghỉ":     "Nhà Nghỉ",
            "apartment":    "Căn Hộ",
            "can ho":       "Căn Hộ",
            "căn hộ":       "Căn Hộ",
            "tour":         "Tour",
            "activity":     "Tour",
            "hoat dong":    "Tour",
            "restaurant":   "Nhà Hàng",
            "nha hang":     "Nhà Hàng",
            "nhà hàng":     "Nhà Hàng",
        }

        for key, value in type_map.items():
            if key in raw_lower:
                return value

        return "Khách Sạn"

    def map_loai_khach(self, raw_type: str) -> str:
        """
        Map loại khách về chuẩn.

        Parameters
        ----------
        raw_type : str
            Loại khách gốc từ nguồn.

        Returns
        -------
        str
            Một trong: Cặp đôi / Gia đình / Du lịch một mình /
            Công tác / Nhóm bạn / "" nếu không xác định.
        """
        if not raw_type:
            return ""

        raw_lower = raw_type.lower().strip()

        khach_map = {
            "couple":       "Cặp đôi",
            "couples":      "Cặp đôi",
            "cap doi":      "Cặp đôi",
            "cặp đôi":      "Cặp đôi",
            "romantic":     "Cặp đôi",
            "family":       "Gia đình",
            "families":     "Gia đình",
            "gia dinh":     "Gia đình",
            "gia đình":     "Gia đình",
            "solo":         "Du lịch một mình",
            "alone":        "Du lịch một mình",
            "single":       "Du lịch một mình",
            "mot minh":     "Du lịch một mình",
            "một mình":     "Du lịch một mình",
            "business":     "Công tác",
            "cong tac":     "Công tác",
            "công tác":     "Công tác",
            "work":         "Công tác",
            "group":        "Nhóm bạn",
            "friends":      "Nhóm bạn",
            "nhom ban":     "Nhóm bạn",
            "nhóm bạn":     "Nhóm bạn",
            "friend":       "Nhóm bạn",
        }

        for key, value in khach_map.items():
            if key in raw_lower:
                return value

        return ""

    # ── Helper: Hashing ──────────────────────────────────────

    def tao_review_hash(self, text: str) -> str:
        """
        Tạo MD5 hash từ nội dung review (dùng để dedup).

        Parameters
        ----------
        text : str
            Nội dung review.

        Returns
        -------
        str
            MD5 hash 32 ký tự, hoặc "" nếu text rỗng.
        """
        if not text:
            return ""
        return hashlib.md5(
            text.lower().strip().encode("utf-8")
        ).hexdigest()

    def tao_item_id(self, *fields: str) -> str:
        """
        Tạo unique ID cho 1 item từ nhiều fields.

        Parameters
        ----------
        *fields : str
            Các trường dùng để tạo ID (source, url, title...).

        Returns
        -------
        str
            SHA1 hash 40 ký tự.

        Examples
        --------
        >>> self.tao_item_id("agoda", url, title)
        "a3f2e1..."
        """
        combined = "|".join(str(f).lower().strip() for f in fields if f)
        return hashlib.sha1(combined.encode("utf-8")).hexdigest()

    # ── Debug ────────────────────────────────────────────────

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"source={self.SOURCE_NAME}, "
            f"xhr={'Yes' if self.XHR_PATTERN else 'No'}, "
            f"mobile={self.USE_MOBILE_UA})"
        )