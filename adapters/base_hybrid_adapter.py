"""
adapters/base_hybrid_adapter.py
================================
Base class cho Hybrid adapters (Nhóm C).

Classes
-------
BaseHybridAdapter
    Base class cho adapters dùng cả XHR + HTML.

Notes
-----
- Kế thừa từ BaseAdapter
- Hỗ trợ cả JSON (XHR) và HTML parse
- Implement _parse_xhr_data() và _extract_from_soup()
- Cookie/Session management
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_adapter import BaseAdapter


class BaseHybridAdapter(BaseAdapter):
    """
    Base class cho Hybrid adapters.

    Attributes
    ----------
    SELECTORS : dict[str, str]
        CSS selectors cho HTML parse.
    PAGINATION_PATTERN : str
        Pattern URL pagination.
    COOKIE_FILE : str
        Tên file lưu cookies.
    USE_MOBILE_UA : bool
        Dùng mobile user agent.

    Notes
    -----
    Subclass phải implement:
    - get_start_urls()
    - parse_response()
    - _parse_xhr_data() hoặc _extract_from_soup()
    """

    SELECTORS: dict[str, str] = {}
    PAGINATION_PATTERN: str = "?page={page}"
    COOKIE_FILE: str = ""
    USE_MOBILE_UA: bool = False

    def parse_response(self, raw_data: Any) -> list[dict]:
        """
        Parse response — tự động route theo type.

        Parameters
        ----------
        raw_data : Any
            dict → XHR JSON parse
            str  → HTML parse

        Returns
        -------
        list[dict]
            Records đã parse.
        """
        if isinstance(raw_data, dict):
            try:
                return self._parse_xhr_data(raw_data)
            except NotImplementedError:
                logger.debug(
                    f"{self.SOURCE_NAME}: _parse_xhr_data chưa implement"
                )
                return []
            except Exception as exc:
                logger.error(
                    f"{self.SOURCE_NAME} _parse_xhr_data lỗi: {exc}"
                )
                return []

        elif isinstance(raw_data, str):
            return self.parse_html(raw_data)

        logger.warning(
            f"{self.SOURCE_NAME}: raw_data type không hỗ trợ: "
            f"{type(raw_data)}"
        )
        return []

    def parse_html(self, html: str) -> list[dict]:
        """
        Parse HTML string.

        Parameters
        ----------
        html : str
            HTML content.

        Returns
        -------
        list[dict]
            Records đã parse.
        """
        if not html or len(html.strip()) < 100:
            return []

        try:
            soup = BeautifulSoup(html, "lxml")
            return self._extract_from_soup(soup)
        except Exception as exc:
            logger.error(
                f"{self.SOURCE_NAME} parse_html lỗi: {exc}"
            )
            return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """
        Parse XHR JSON — subclass override.

        Parameters
        ----------
        json_data : dict
            JSON data từ XHR.

        Returns
        -------
        list[dict]
            Records đã parse.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} phải implement _parse_xhr_data()"
        )

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """
        Extract từ HTML — subclass override.

        Parameters
        ----------
        soup : BeautifulSoup
            Parsed HTML.

        Returns
        -------
        list[dict]
            Records đã parse.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} phải implement _extract_from_soup()"
        )

    def load_cookies(self) -> list[dict]:
        """
        Load cookies từ file.

        Returns
        -------
        list[dict]
            Danh sách cookies, rỗng nếu không có file.
        """
        if not self.COOKIE_FILE:
            return []

        cookie_path = Path("config/cookies") / self.COOKIE_FILE
        if not cookie_path.exists():
            logger.debug(
                f"{self.SOURCE_NAME}: Cookie file không tồn tại | "
                f"Path={cookie_path}"
            )
            return []

        try:
            with open(cookie_path, "r", encoding="utf-8") as f:
                cookies = json.load(f)
            logger.debug(
                f"{self.SOURCE_NAME}: Loaded {len(cookies)} cookies"
            )
            return cookies
        except Exception as exc:
            logger.warning(
                f"{self.SOURCE_NAME}: Load cookies lỗi: {exc}"
            )
            return []

    def save_cookies(self, cookies: list[dict]) -> None:
        """
        Lưu cookies ra file.

        Parameters
        ----------
        cookies : list[dict]
            Danh sách cookies cần lưu.

        Returns
        -------
        None
        """
        if not self.COOKIE_FILE:
            return

        cookie_dir = Path("config/cookies")
        cookie_dir.mkdir(parents=True, exist_ok=True)
        cookie_path = cookie_dir / self.COOKIE_FILE

        try:
            with open(cookie_path, "w", encoding="utf-8") as f:
                json.dump(cookies, f, ensure_ascii=False, indent=2)
            logger.debug(
                f"{self.SOURCE_NAME}: Saved {len(cookies)} cookies | "
                f"Path={cookie_path}"
            )
        except Exception as exc:
            logger.warning(
                f"{self.SOURCE_NAME}: Save cookies lỗi: {exc}"
            )