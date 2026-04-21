"""
adapters/base_html_adapter.py
==============================
Base class cho HTML adapters (Nhóm B).

Classes
-------
BaseHTMLAdapter
    Base class cho adapters dùng HTML parse.

Notes
-----
- Kế thừa từ BaseAdapter
- Implement _extract_from_soup() trong subclass
- parse_response() tự động parse HTML → BeautifulSoup
"""

from __future__ import annotations

from typing import Any, Optional

from bs4 import BeautifulSoup
from loguru import logger

from adapters.base_adapter import BaseAdapter


class BaseHTMLAdapter(BaseAdapter):
    """
    Base class cho HTML adapters.

    Attributes
    ----------
    SELECTORS : dict[str, str]
        CSS selectors cho các elements.
    PAGINATION_PATTERN : str
        Pattern URL pagination.

    Notes
    -----
    Subclass phải implement:
    - get_start_urls()
    - _extract_from_soup(soup)
    """

    SELECTORS: dict[str, str] = {}
    PAGINATION_PATTERN: str = "?page={page}"

    def parse_response(self, raw_data: Any) -> list[dict]:
        """
        Parse response — route theo type.

        Parameters
        ----------
        raw_data : Any
            str  → HTML parse
            dict → bỏ qua (HTML adapter không parse JSON)

        Returns
        -------
        list[dict]
            Records đã parse.
        """
        if isinstance(raw_data, str):
            return self.parse_html(raw_data)

        elif isinstance(raw_data, dict):
            logger.debug(
                f"{self.SOURCE_NAME}: Nhận JSON nhưng là HTML adapter — bỏ qua"
            )
            return []

        logger.warning(
            f"{self.SOURCE_NAME}: raw_data type không hỗ trợ: "
            f"{type(raw_data)}"
        )
        return []

    def parse_html(self, html: str) -> list[dict]:
        """
        Parse HTML string thành records.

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
            logger.debug(
                f"{self.SOURCE_NAME}: HTML quá ngắn hoặc rỗng"
            )
            return []

        try:
            soup = BeautifulSoup(html, "lxml")
            return self._extract_from_soup(soup)

        except Exception as exc:
            logger.error(
                f"{self.SOURCE_NAME} parse_html lỗi: {exc}"
            )
            return []

    def _extract_from_soup(self, soup: BeautifulSoup) -> list[dict]:
        """
        Extract records từ BeautifulSoup object.

        Parameters
        ----------
        soup : BeautifulSoup
            Parsed HTML.

        Returns
        -------
        list[dict]
            Records đã extract.

        Notes
        -----
        Subclass phải override method này.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} phải implement _extract_from_soup()"
        )

    def get_next_page_url(
        self,
        soup: BeautifulSoup,
        current_url: str,
    ) -> Optional[str]:
        """
        Lấy URL trang tiếp theo từ pagination.

        Parameters
        ----------
        soup : BeautifulSoup
            Parsed HTML.
        current_url : str
            URL trang hiện tại.

        Returns
        -------
        str or None
            URL trang tiếp theo, None nếu không có.
        """
        next_selector = self.SELECTORS.get("next_page", "")
        if not next_selector:
            return None

        try:
            next_el = soup.select_one(next_selector)
            if not next_el:
                return None

            href = next_el.get("href", "")
            if not href:
                return None

            if href.startswith("http"):
                return href

            # Relative URL
            from urllib.parse import urljoin
            return urljoin(current_url, href)

        except Exception as exc:
            logger.debug(
                f"{self.SOURCE_NAME} get_next_page_url lỗi: {exc}"
            )
            return None