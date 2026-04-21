"""
utils/url_counter.py
=====================
LanguageCounter — đếm và giới hạn records VN/Quốc tế.

Classes
-------
LanguageCounter
    Thread-safe counter cho VN và Quốc tế records.

Notes
-----
- Dùng asyncio.Lock để thread-safety
- Tự động dừng khi đạt limit
- Hỗ trợ get_progress() cho báo cáo
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Literal

from loguru import logger


@dataclass
class LanguageCounter:
    """
    Thread-safe counter cho VN và Quốc tế records.

    Parameters
    ----------
    vn_limit : int
        Giới hạn records tiếng Việt.
    intl_limit : int
        Giới hạn records quốc tế.

    Attributes
    ----------
    _vn_count : int
        Số records VN đã đếm.
    _intl_count : int
        Số records QT đã đếm.
    _lock : asyncio.Lock
        Lock cho thread-safety.

    Examples
    --------
    >>> counter = LanguageCounter(vn_limit=25000, intl_limit=25000)
    >>> await counter.them("vi")
    True
    >>> counter.is_complete()
    False
    """

    vn_limit: int = 25_000
    intl_limit: int = 25_000
    _vn_count: int = field(default=0, init=False, repr=False)
    _intl_count: int = field(default=0, init=False, repr=False)
    _lock: asyncio.Lock = field(
        default_factory=asyncio.Lock,
        init=False,
        repr=False,
    )

    async def them(self, ngon_ngu: str) -> bool:
        """
        Thêm 1 record vào counter.

        Parameters
        ----------
        ngon_ngu : str
            Mã ngôn ngữ ('vi' hoặc khác).

        Returns
        -------
        bool
            True nếu thêm thành công (chưa đạt limit).
            False nếu đã đạt limit.
        """
        async with self._lock:
            if ngon_ngu == "vi":
                if self._vn_count >= self.vn_limit:
                    return False
                self._vn_count += 1
                return True
            else:
                if self._intl_count >= self.intl_limit:
                    return False
                self._intl_count += 1
                return True

    def them_sync(self, ngon_ngu: str) -> bool:
        """
        Phiên bản sync của them() — không dùng lock.

        Parameters
        ----------
        ngon_ngu : str
            Mã ngôn ngữ ('vi' hoặc khác).

        Returns
        -------
        bool
            True nếu thêm thành công, False nếu đạt limit.

        Notes
        -----
        Chỉ dùng trong single-thread context.
        """
        if ngon_ngu == "vi":
            if self._vn_count >= self.vn_limit:
                return False
            self._vn_count += 1
            return True
        else:
            if self._intl_count >= self.intl_limit:
                return False
            self._intl_count += 1
            return True

    def is_complete(self) -> bool:
        """
        Kiểm tra đã đạt cả 2 limits chưa.

        Returns
        -------
        bool
            True nếu cả VN và QT đều đạt limit.
        """
        return (
            self._vn_count >= self.vn_limit
            and self._intl_count >= self.intl_limit
        )

    def vn_is_full(self) -> bool:
        """
        Kiểm tra VN đã đạt limit chưa.

        Returns
        -------
        bool
            True nếu VN đã đạt limit.
        """
        return self._vn_count >= self.vn_limit

    def intl_is_full(self) -> bool:
        """
        Kiểm tra QT đã đạt limit chưa.

        Returns
        -------
        bool
            True nếu QT đã đạt limit.
        """
        return self._intl_count >= self.intl_limit

    def get_progress(self) -> dict:
        """
        Lấy thông tin tiến độ hiện tại.

        Returns
        -------
        dict
            Dict với các keys:
            - vn_count: int
            - vn_limit: int
            - vn_pct: float
            - intl_count: int
            - intl_limit: int
            - intl_pct: float
            - total_count: int
            - total_limit: int
            - total_pct: float
            - is_complete: bool
        """
        vn_pct = (
            self._vn_count / self.vn_limit * 100
            if self.vn_limit > 0
            else 0.0
        )
        intl_pct = (
            self._intl_count / self.intl_limit * 100
            if self.intl_limit > 0
            else 0.0
        )
        total_count = self._vn_count + self._intl_count
        total_limit = self.vn_limit + self.intl_limit
        total_pct = (
            total_count / total_limit * 100
            if total_limit > 0
            else 0.0
        )

        return {
            "vn_count":    self._vn_count,
            "vn_limit":    self.vn_limit,
            "vn_pct":      round(vn_pct, 1),
            "intl_count":  self._intl_count,
            "intl_limit":  self.intl_limit,
            "intl_pct":    round(intl_pct, 1),
            "total_count": total_count,
            "total_limit": total_limit,
            "total_pct":   round(total_pct, 1),
            "is_complete": self.is_complete(),
        }

    def log_progress(self) -> None:
        """
        Log tiến độ hiện tại ra logger.

        Returns
        -------
        None
        """
        progress = self.get_progress()
        logger.info(
            f"LanguageCounter | "
            f"VN={progress['vn_count']:,}/{progress['vn_limit']:,} "
            f"({progress['vn_pct']:.1f}%) | "
            f"QT={progress['intl_count']:,}/{progress['intl_limit']:,} "
            f"({progress['intl_pct']:.1f}%) | "
            f"Total={progress['total_count']:,}/{progress['total_limit']:,} "
            f"({progress['total_pct']:.1f}%) | "
            f"Complete={'✅' if progress['is_complete'] else '⏳'}"
        )

    def reset(self) -> None:
        """
        Reset counter về 0.

        Returns
        -------
        None

        Notes
        -----
        Chỉ dùng cho testing.
        """
        self._vn_count = 0
        self._intl_count = 0
        logger.debug("LanguageCounter đã reset về 0")

    @property
    def vn_count(self) -> int:
        """Số records VN hiện tại."""
        return self._vn_count

    @property
    def intl_count(self) -> int:
        """Số records QT hiện tại."""
        return self._intl_count

    @property
    def total_count(self) -> int:
        """Tổng số records hiện tại."""
        return self._vn_count + self._intl_count

    def __repr__(self) -> str:
        return (
            f"LanguageCounter("
            f"vn={self._vn_count}/{self.vn_limit}, "
            f"intl={self._intl_count}/{self.intl_limit})"
        )