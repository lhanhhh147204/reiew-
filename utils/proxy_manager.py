"""
utils/proxy_manager.py
======================
Quản lý 30 rotating proxies cho Playwright và requests.

Classes
-------
ProxyBannedException
    Raise khi toàn bộ proxy pool bị ban.
ProxyMonitor
    Load, xoay vòng, theo dõi lỗi proxy — thread-safe & async-safe.

Notes
-----
- Tương thích với crawl_url.py (Playwright async)
- get_playwright_config() → dict dùng trực tiếp trong browser context
- record_403(), record_timeout(), force_rotate() → giao tiếp với crawl_url
- Đọc proxy từ config/proxies.yaml
"""

from __future__ import annotations

import asyncio
import random
import yaml
from collections import defaultdict
from pathlib import Path
from threading import Lock
from typing import Optional

from loguru import logger


# ── Exceptions ───────────────────────────────────────────────

class ProxyBannedException(Exception):
    """Toàn bộ proxy pool bị ban hoặc hết proxy khả dụng."""
    pass


# ── ProxyMonitor ─────────────────────────────────────────────

class ProxyMonitor:
    """
    Quản lý 30 rotating proxies cho Playwright + requests.

    Parameters
    ----------
    config_path : str
        Đường dẫn file YAML chứa danh sách proxy.
    ban_threshold : int
        Số lần lỗi 403 trước khi loại proxy. Mặc định 5.
    timeout_threshold : int
        Số lần timeout trước khi rotate proxy. Mặc định 8.
    max_ban_ratio : float
        Tỷ lệ proxy bị ban tối đa trước khi raise ProxyBannedException.

    Examples
    --------
    Dùng với Playwright (trong crawl_url.py):
        monitor = ProxyMonitor("config/proxies.yaml")
        cfg = monitor.get_playwright_config()
        context = await browser.new_context(proxy=cfg)

    Dùng với requests (trong adapter):
        proxies = monitor.get_requests_proxy()
        response = requests.get(url, proxies=proxies)
    """

    def __init__(
            self,
            config_path: str = "config/Proxies_.yaml",
            ban_threshold: int = 5,
            timeout_threshold: int = 8,
            max_ban_ratio: float = 0.8,
            proxies: list = None,  # Thêm tham số này để nhận list proxy từ settings
    ) -> None:
        self.config_path = Path(config_path)
        self.ban_threshold = ban_threshold
        self.timeout_threshold = timeout_threshold
        self.max_ban_ratio = max_ban_ratio

        self._proxies: list[dict] = []
        self._banned: set[str] = set()
        self._error_count: defaultdict[str, int] = defaultdict(int)
        self._timeout_count: defaultdict[str, int] = defaultdict(int)
        self._success_count: defaultdict[str, int] = defaultdict(int)
        self._current_idx: int = 0
        self._lock = Lock()
        self._async_lock: Optional[asyncio.Lock] = None

        # Logic mới: Nếu có list truyền vào thì dùng luôn, không đọc file nữa
        if proxies:
            parsed = []
            for raw in proxies:
                proxy = self._parse_proxy(raw.strip())
                if proxy:
                    parsed.append(proxy)
            self._proxies = parsed
            logger.success(f"[ProxyMonitor] Đã nạp {len(self._proxies)} proxies từ settings")
        else:
            self._load_proxies()  # Chỉ đọc file nếu không có list truyền vào

        logger.info(
            f"[ProxyMonitor] Khởi tạo hoàn tất | "
            f"Total={len(self._proxies)} proxies"
        )
    # ── Load ─────────────────────────────────────────────────

    def _load_proxies(self) -> None:
        """Đọc và parse proxies từ YAML file."""
        if not self.config_path.exists():
            raise FileNotFoundError(
                f"Không tìm thấy file proxy: {self.config_path}\n"
                f"Hãy tạo file config/proxies.yaml với format:\n"
                f"  rotating_proxies:\n"
                f"    - 'host:port:username:password'\n"
            )

        with open(self.config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        # Override từ settings nếu có
        settings = data.get("settings", {})
        self.ban_threshold = settings.get("ban_threshold", self.ban_threshold)
        self.timeout_threshold = settings.get("timeout_threshold", self.timeout_threshold)

        raw_list = data.get("rotating_proxies", [])
        parsed = []

        for raw in raw_list:
            proxy = self._parse_proxy(raw.strip())
            if proxy:
                parsed.append(proxy)

        if not parsed:
            raise ValueError(
                "Không tìm thấy proxy hợp lệ trong file.\n"
                "Format đúng: host:port:username:password"
            )

        self._proxies = parsed
        logger.success(f"[ProxyMonitor] Loaded {len(self._proxies)} proxies")

    def _parse_proxy(self, raw: str) -> Optional[dict]:
        """
        Parse 'host:port:user:pass' → proxy dict.

        Returns None nếu format sai.
        """
        parts = raw.split(":")
        if len(parts) != 4:
            logger.warning(f"[ProxyMonitor] Format sai, bỏ qua: '{raw}'")
            return None

        host, port, username, password = parts
        key = f"{host}:{port}:{username}"

        return {
            "key":      key,
            "raw":      raw,
            "host":     host,
            "port":     port,
            "username": username,
            "password": password,
            # Cho thư viện requests
            "requests": {
                "http":  f"http://{username}:{password}@{host}:{port}",
                "https": f"http://{username}:{password}@{host}:{port}",
            },
            # Cho Playwright browser context
            "playwright": {
                "server":   f"http://{host}:{port}",
                "username": username,
                "password": password,
            },
        }

    # ── Async Lock (lazy) ────────────────────────────────────

    def _get_async_lock(self) -> asyncio.Lock:
        """Khởi tạo asyncio.Lock lazy (tránh lỗi khi tạo ngoài event loop)."""
        if self._async_lock is None:
            self._async_lock = asyncio.Lock()
        return self._async_lock

    # ── Active Pool ──────────────────────────────────────────

    def _active_proxies(self) -> list[dict]:
        """Danh sách proxy chưa bị ban."""
        return [p for p in self._proxies if p["key"] not in self._banned]

    def _check_pool_exhausted(self) -> None:
        """Raise nếu quá nhiều proxy bị ban."""
        total = len(self._proxies)
        banned = len(self._banned)
        if total == 0:
            raise ProxyBannedException("Không có proxy nào được load.")
        ratio = banned / total
        if ratio >= self.max_ban_ratio:
            raise ProxyBannedException(
                f"Quá nhiều proxy bị ban: {banned}/{total} ({ratio:.0%}). "
                f"Cần thêm proxy hoặc gọi monitor.reset()."
            )

    # ── Get Proxy ────────────────────────────────────────────

    def get_current(self) -> Optional[dict]:
        """Proxy đang dùng hiện tại (không xoay)."""
        with self._lock:
            active = self._active_proxies()
            if not active:
                return None
            return active[self._current_idx % len(active)]

    def get_next(self) -> dict:
        """
        Lấy proxy tiếp theo, xoay vòng tuần tự.

        Raises
        ------
        ProxyBannedException
            Nếu pool sắp cạn kiệt.
        """
        with self._lock:
            self._check_pool_exhausted()
            active = self._active_proxies()
            if not active:
                raise ProxyBannedException("Không còn proxy active.")
            self._current_idx = (self._current_idx + 1) % len(active)
            proxy = active[self._current_idx]
            logger.debug(
                f"[ProxyMonitor] Next proxy | "
                f"{proxy['key']} | "
                f"Active={len(active)}/{len(self._proxies)}"
            )
            return proxy

    def get_random(self) -> dict:
        """Lấy proxy ngẫu nhiên từ pool active."""
        with self._lock:
            self._check_pool_exhausted()
            active = self._active_proxies()
            return random.choice(active)

    def force_rotate(self) -> None:
        """
        Bắt buộc xoay proxy ngay (gọi từ crawl_url khi session reset).
        """
        with self._lock:
            active = self._active_proxies()
            if len(active) > 1:
                self._current_idx = (self._current_idx + 1) % len(active)
                proxy = active[self._current_idx]
                logger.info(f"[ProxyMonitor] Force rotate → {proxy['key']}")

    # ── Playwright & Requests Config ─────────────────────────

    def get_playwright_config(self) -> Optional[dict]:
        """
        Config cho Playwright browser context.

        Returns
        -------
        dict or None
            {"server": "http://...", "username": "...", "password": "..."}

        Examples
        --------
        context = await browser.new_context(
        ...     proxy=monitor.get_playwright_config()
        ... )
        """
        proxy = self.get_current()
        if not proxy:
            return None
        return proxy["playwright"]

    def get_requests_proxy(self) -> Optional[dict]:
        """
        Config cho thư viện requests.

        Returns
        -------
        dict or None
            {"http": "http://user:pass@host:port", "https": "..."}

        Examples
        --------
        >>> response = requests.get(url, proxies=monitor.get_requests_proxy())
        """
        proxy = self.get_current()
        if not proxy:
            return None
        return proxy["requests"]

    # ── Record Events (gọi từ crawl_url.py) ─────────────────

    def record_success(self) -> None:
        """Gọi khi request thành công HTTP 200."""
        proxy = self.get_current()
        if not proxy:
            return
        with self._lock:
            key = proxy["key"]
            self._success_count[key] += 1
            # Giảm dần error count sau thành công
            if self._error_count[key] > 0:
                self._error_count[key] -= 1

    async def record_403(self) -> bool:
        """
        Gọi khi nhận HTTP 403 — có thể bị block.
        Tự động ban và rotate nếu vượt threshold.

        Returns
        -------
        bool
            True nếu đã rotate sang proxy mới.
        """
        lock = self._get_async_lock()
        async with lock:
            proxy = self.get_current()
            if not proxy:
                return False

            key = proxy["key"]
            self._error_count[key] += 1
            count = self._error_count[key]

            logger.warning(
                f"[ProxyMonitor] 403 | "
                f"Proxy={key} | "
                f"{count}/{self.ban_threshold}"
            )

            if count >= self.ban_threshold:
                self._banned.add(key)
                logger.warning(
                    f"[ProxyMonitor] BAN proxy | {key} | "
                    f"Banned={len(self._banned)}/{len(self._proxies)}"
                )
                self._check_pool_exhausted()

                # Rotate sang proxy tiếp theo
                active = self._active_proxies()
                if active:
                    self._current_idx = self._current_idx % len(active)
                    new_proxy = active[self._current_idx]
                    logger.info(f"[ProxyMonitor] Rotate → {new_proxy['key']}")
                    return True

            return False

    async def record_timeout(self) -> bool:
        """
        Gọi khi request bị timeout.
        Rotate proxy nếu timeout quá nhiều lần liên tiếp.

        Returns
        -------
        bool
            True nếu đã rotate sang proxy mới.
        """
        lock = self._get_async_lock()
        async with lock:
            proxy = self.get_current()
            if not proxy:
                return False

            key = proxy["key"]
            self._timeout_count[key] += 1
            count = self._timeout_count[key]

            logger.warning(
                f"[ProxyMonitor] Timeout | "
                f"Proxy={key} | "
                f"{count}/{self.timeout_threshold}"
            )

            if count >= self.timeout_threshold:
                self._timeout_count[key] = 0  # reset, không ban hẳn
                active = self._active_proxies()
                if len(active) > 1:
                    self._current_idx = (self._current_idx + 1) % len(active)
                    new_proxy = active[self._current_idx]
                    logger.info(
                        f"[ProxyMonitor] Rotate sau timeout → {new_proxy['key']}"
                    )
                    return True

            return False

    # ── Status & Utils ───────────────────────────────────────

    def status(self) -> dict:
        """Trạng thái đầy đủ proxy pool."""
        active = self._active_proxies()
        current = self.get_current()
        return {
            "total":          len(self._proxies),
            "active":         len(active),
            "banned":         len(self._banned),
            "current_proxy":  current["key"] if current else None,
            "banned_list":    list(self._banned),
            "error_counts":   dict(self._error_count),
            "timeout_counts": dict(self._timeout_count),
            "success_counts": dict(self._success_count),
        }

    def reset(self) -> None:
        """Reset toàn bộ ban list và counts (dùng khi restart)."""
        with self._lock:
            self._banned.clear()
            self._error_count.clear()
            self._timeout_count.clear()
            self._current_idx = 0
            logger.info("[ProxyMonitor] Reset toàn bộ proxy pool")

    def __len__(self) -> int:
        return len(self._active_proxies())

    def __repr__(self) -> str:
        return (
            f"<ProxyMonitor "
            f"total={len(self._proxies)} "
            f"active={len(self._active_proxies())} "
            f"banned={len(self._banned)}>"
        )


# ── Singleton ────────────────────────────────────────────────

_monitor_instance: Optional[ProxyMonitor] = None


def get_proxy_monitor(config_path: str = "config/Proxies_.yaml") -> ProxyMonitor:
    """
    Singleton ProxyMonitor dùng chung toàn project.

    Parameters
    ----------
    config_path : str
        Chỉ dùng lần đầu tạo instance.

    Returns
    -------
    ProxyMonitor
    """
    global _monitor_instance
    if _monitor_instance is None:
        _monitor_instance = ProxyMonitor(config_path)
    return _monitor_instance