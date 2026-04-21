"""
adapters/base_xhr_adapter.py
=============================
Base class cho XHR adapters (Nhóm A).

Classes
-------
BaseXHRAdapter
    Base class cho adapters dùng XHR/JSON API.

Notes
-----
- Kế thừa từ BaseAdapter
- Implement _parse_xhr_data() trong subclass
- parse_response() tự động route JSON → _parse_xhr_data()
"""

from __future__ import annotations

from typing import Any

from loguru import logger

from adapters.base_adapter import BaseAdapter


class BaseXHRAdapter(BaseAdapter):
    """
    Base class cho XHR adapters.

    Notes
    -----
    Subclass phải implement:
    - get_start_urls()
    - _parse_xhr_data(json_data)
    """

    def parse_response(self, raw_data: Any) -> list[dict]:
        """
        Parse response — route theo type.

        Parameters
        ----------
        raw_data : Any
            dict → XHR JSON parse
            str  → bỏ qua (XHR adapter không parse HTML)

        Returns
        -------
        list[dict]
            Records đã parse.
        """
        if isinstance(raw_data, dict):
            try:
                return self._parse_xhr_data(raw_data)
            except Exception as exc:
                logger.error(
                    f"{self.SOURCE_NAME} _parse_xhr_data lỗi: {exc}"
                )
                return []

        elif isinstance(raw_data, list):
            # Một số API trả về list trực tiếp
            try:
                return self._parse_xhr_data({"data": raw_data})
            except Exception as exc:
                logger.error(
                    f"{self.SOURCE_NAME} _parse_xhr_list lỗi: {exc}"
                )
                return []

        elif isinstance(raw_data, str):
            # XHR adapter không parse HTML
            logger.debug(
                f"{self.SOURCE_NAME}: Nhận HTML nhưng là XHR adapter — bỏ qua"
            )
            return []

        logger.warning(
            f"{self.SOURCE_NAME}: raw_data type không hỗ trợ: "
            f"{type(raw_data)}"
        )
        return []

    def _parse_xhr_data(self, json_data: dict) -> list[dict]:
        """
        Parse XHR JSON data.

        Parameters
        ----------
        json_data : dict
            JSON data từ XHR response.

        Returns
        -------
        list[dict]
            Records đã parse.

        Notes
        -----
        Subclass phải override method này.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} phải implement _parse_xhr_data()"
        )