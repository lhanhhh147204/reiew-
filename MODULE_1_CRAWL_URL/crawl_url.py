"""
MODULE_1_CRAWL_URL/crawl_url.py
================================
Module 1 — Thu thập URLs và metadata từ các nguồn.

Functions
---------
doc_checkpoint(file_path) -> set
    Đọc checkpoint file, trả về set URLs đã xử lý.
ghi_checkpoint(file_path, url) -> None
    Ghi URL vào checkpoint file.
thu_thap_du_lieu(adapter, so_trang, checkpoint_set, ...) -> list
    Thu thập records từ adapter theo số trang.

Notes
-----
- Dùng Playwright async để render JS
- Bắt XHR requests song song với HTML parse
- Checkpoint để resume khi bị gián đoạn
- Proxy rotation qua ProxyMonitor
"""

from __future__ import annotations

import asyncio
import inspect

from pathlib import Path

from playwright.async_api import (
    Page,
    async_playwright,
)
import random
from typing import Optional
from loguru import logger
from playwright.async_api import Browser, BrowserContext
import playwright_stealth
from config import settings
from utils.proxy_manager import ProxyBannedException, ProxyMonitor


# ── Checkpoint ───────────────────────────────────────────────

def doc_checkpoint(file_path: str) -> set[str]:
    """
    Đọc checkpoint file, trả về set URLs đã xử lý.
    """
    checkpoint_set: set[str] = set()
    path = Path(file_path)

    if not path.exists():
        logger.info(f"Checkpoint file chưa tồn tại | File={file_path}")
        return checkpoint_set

    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                url = line.strip()
                if url:
                    checkpoint_set.add(url)

        logger.info(
            f"Checkpoint loaded | "
            f"File={file_path} | "
            f"Count={len(checkpoint_set):,}"
        )
        return checkpoint_set

    except (OSError, IOError) as exc:
        logger.error(f"doc_checkpoint lỗi: {exc}")
        return checkpoint_set


def ghi_checkpoint(file_path: str, url: str) -> None:
    """
    Ghi URL vào checkpoint file.
    """
    try:
        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{url}\n")

    except (OSError, IOError) as exc:
        logger.debug(f"ghi_checkpoint lỗi: {exc}")


# ── Helpers ───────────────────────────────────────────────────

async def _safe_parse(adapter, data) -> list:
    """
    FIX: Gọi adapter.parse_response() một cách an toàn.

    Vấn đề gốc: Một số adapter dùng asyncio.run() bên trong parse_response(),
    dẫn đến lỗi "asyncio.run() cannot be called from a running event loop"
    khi được gọi từ coroutine của Playwright.

    Giải pháp: Kiểm tra xem parse_response là coroutine hay function thường,
    rồi gọi tương ứng. Nếu adapter dùng asyncio.run() bên trong một sync function,
    ta chạy nó trong executor để tránh conflict event loop.
    """
    try:
        result = adapter.parse_response(data)

        # Nếu là coroutine → await bình thường
        if inspect.isawaitable(result):
            return await result

        # Nếu là sync function trả về list thẳng
        return result if result else []

    except RuntimeError as exc:
        if "asyncio.run() cannot be called from a running event loop" in str(exc):
            # Adapter dùng asyncio.run() bên trong sync function
            # → Chạy trong thread executor để tách event loop
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                adapter.parse_response,
                data
            )
            return result if result else []
        raise


# ── Browser Setup ────────────────────────────────────────────

async def tao_browser_context(
        playwright,
        proxy_monitor: Optional[ProxyMonitor] = None,
        use_mobile: bool = False,
    ) -> tuple[Browser, BrowserContext]:
    proxy_config = None
    if proxy_monitor:
        proxy_config = proxy_monitor.get_playwright_config()

    # 1. Bổ sung các args để trình duyệt trông "người" hơn
    browser = await playwright.chromium.launch(
        headless=True,
        args=[
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-blink-features=AutomationControlled", # Quan trọng nhất
            "--disable-infobars",
            "--window-position=0,0",
            "--ignore-certifcate-errors",
            "--ignore-certifcate-errors-spki-list",
            "--user-agent=" + (random.choice(settings.DESKTOP_USER_AGENTS) if not use_mobile else random.choice(settings.MOBILE_USER_AGENTS))
        ],
    )

    # 2. Cấu hình Context nâng cao
    context_kwargs = {
        "locale": "vi-VN",
        "timezone_id": "Asia/Ho_Chi_Minh",
        "java_script_enabled": True,
        "ignore_https_errors": True,
        "bypass_csp": True, # Bỏ qua chính sách bảo mật nội dung để load script dễ hơn
    }

    if proxy_config:
        context_kwargs["proxy"] = proxy_config

    context = await browser.new_context(**context_kwargs)

    # 3. Sử dụng Stealth Plugin thay vì viết init_script thủ công
    # Plugin này xử lý tốt hơn việc giả lập webdriver, plugins, và hardware concurrency
    # Áp dụng cho mọi trang mới được tạo trong context này
    async def apply_stealth(page):
        await playwright_stealth.stealth_async(page)

    context.on("page", apply_stealth)

    # 4. Thêm các header đặc trưng của trình duyệt thật
    await context.set_extra_http_headers({
        "sec-ch-ua": '"Google Chrome";v="123", "Not:A-Brand";v="8", "Chromium";v="123"',
        "sec-ch-ua-mobile": "?1" if use_mobile else "?0",
        "sec-ch-ua-platform": '"Android"' if use_mobile else '"Windows"',
        "Upgrade-Insecure-Requests": "1",
        "User-Agent": context_kwargs.get("user_agent", random.choice(settings.DESKTOP_USER_AGENTS)),
    })

    logger.debug(f"Browser context tạo thành công với Stealth Mode")
    return browser, context


# ── XHR Interceptor ──────────────────────────────────────────

class XHRInterceptor:
    """
    Bắt XHR/Fetch requests từ Playwright page.
    """

    def __init__(self, pattern: str) -> None:
        import re
        self._pattern = re.compile(pattern, re.IGNORECASE)
        self._responses: list[dict] = []
        self._lock = asyncio.Lock()

    async def on_response(self, response) -> None:
        try:
            url = response.url
            if not self._pattern.search(url):
                return

            if response.status not in (200, 201):
                return

            content_type = response.headers.get("content-type", "")
            if "json" not in content_type:
                return

            try:
                json_data = await response.json()
                async with self._lock:
                    self._responses.append({
                        "url":  url,
                        "data": json_data,
                    })
                logger.debug(f"XHR bắt được | URL={url[:80]}")
            except Exception:
                pass

        except Exception as exc:
            logger.debug(f"XHR interceptor lỗi: {exc}")

    async def get_responses(self) -> list[dict]:
        async with self._lock:
            return list(self._responses)

    async def clear(self) -> None:
        async with self._lock:
            self._responses.clear()


# ── Main Crawl Function ──────────────────────────────────────

async def thu_thap_du_lieu(
        adapter,
        so_trang,
        checkpoint_set,
        proxy_monitor=None,
        use_mobile=False,
        **kwargs
) -> list:
    date_from = kwargs.get('date_from')
    date_to = kwargs.get('date_to')
    records = []

    semaphore = asyncio.Semaphore(15)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            proxy={"server": "per-context"}  # Đây là "từ khóa" bắt buộc để dùng proxy riêng cho từng trang
        )
        async def crawl_mot_trang_song_song(p_num):
            async with semaphore:
                # Logic lấy proxy từ settings
                p_config = None
                if settings.ROTATING_PROXIES:
                    chosen_raw = random.choice(settings.ROTATING_PROXIES)
                    parts = chosen_raw.split(':')
                    if len(parts) == 4:
                        p_config = {
                            "server": f"http://{parts[0]}:{parts[1]}",
                            "username": parts[2],
                            "password": parts[3]
                        }

                context = None
                try:
                    # Bây giờ dòng này sẽ không còn bị lỗi nữa
                    context = await browser.new_context(
                        proxy=p_config,
                        user_agent=random.choice(
                            settings.DESKTOP_USER_AGENTS if not use_mobile
                            else settings.MOBILE_USER_AGENTS
                        )
                    )
                    page = await context.new_page()

                    await page.route(
                        "**/*.{png,jpg,jpeg,gif,svg,css,woff,woff2}",
                        lambda route: route.abort()
                    )

                    xhr_pattern = getattr(adapter, 'XHR_PATTERN', None)

                    # FIX: Build URL một lần duy nhất tại đây
                    # Không build lại trong _crawl_page nữa
                    if hasattr(adapter, 'build_url'):
                        target_url = adapter.build_url(p_num)
                    else:
                        target_url = f"https://travel.com.vn/du-lich-viet-nam.aspx?page={p_num}"

                    page_records = await _crawl_page(
                        page,
                        adapter,
                        target_url,   # Truyền URL đầy đủ, không build lại
                        xhr_pattern,
                        proxy_monitor
                    )

                    if page_records:
                        records.extend(page_records)
                        logger.info(f"✅ Trang {p_num}: Thu thập {len(page_records)} records")
                    else:
                        logger.warning(f"⚠️ Trang {p_num}: Không có records | URL={target_url}")

                except Exception as e:
                    logger.error(f"❌ Lỗi tại trang {p_num}: {e}")
                finally:
                    if context:
                        await context.close()

        tasks = [crawl_mot_trang_song_song(i) for i in range(1, so_trang + 1)]
        await asyncio.gather(*tasks)
        await browser.close()

    return records


async def _crawl_page(
        page: Page,
        adapter,
        page_url: str,
        xhr_pattern: Optional[str],
        proxy_monitor: Optional[ProxyMonitor],
) -> list[dict]:
    records: list[dict] = []

    try:
        interceptor = None
        if xhr_pattern:
            interceptor = XHRInterceptor(xhr_pattern)
            page.on("response", interceptor.on_response)

        # 1. Thực hiện điều hướng trang
        try:
            response = await page.goto(
                page_url,
                wait_until="domcontentloaded",
                timeout=60_000,
            )
        except Exception as timeout_exc:
            if proxy_monitor:
                await proxy_monitor.record_timeout()
            logger.error(f"Timeout khi goto {page_url}")
            return []  # Thoát sớm nếu không load được trang

        # 2. Kiểm tra status code và đợi dữ liệu render
        if response and response.status == 200:
            if proxy_monitor:
                proxy_monitor.record_success()

            try:
                # GIẢM THỜI GIAN ĐỢI HOẶC CHUYỂN SANG ĐỢI MỘT SELECTOR CỤ THỂ
                await page.wait_for_selector(".vtr-item, .tour-item", timeout=5000)
            except:
                logger.debug("Không thấy Selector mong muốn, thử parse trực tiếp HTML")

        elif response and response.status in (403, 429, 503):
            if proxy_monitor:
                await proxy_monitor.record_403()
            logger.warning(f"HTTP {response.status} | Bị block tại {page_url}")
            return []

        # 3. Scroll để kích hoạt lazy loading
        await _scroll_page(page)

        html_content = await page.content()
        if "du-lich-viet-nam" not in html_content and "tour-item" not in html_content:
            logger.warning(f"Nội dung nhận được có dấu hiệu bị chặn hoặc trống tại {page_url}")
        # 4. Ưu tiên XHR, sau đó đến HTML
        if interceptor:
            xhr_responses = await interceptor.get_responses()
            for xhr_resp in xhr_responses:
                xhr_records = await _safe_parse(adapter, xhr_resp["data"])
                if xhr_records:
                    records.extend(xhr_records)

        if not records and html_content:
            html_records = await _safe_parse(adapter, html_content)
            if html_records:
                records.extend(html_records)

        return records

    except Exception as exc:
        logger.error(f"_crawl_page lỗi nghiêm trọng | URL={page_url} | Error={exc}")
        return []
async def _scroll_page(page: Page) -> None:
    try:
        # Thay vì scroll bằng JS phức tạp, dùng mouse wheel cho tự nhiên
        for _ in range(3):
            await page.mouse.wheel(0, 800)
            await asyncio.sleep(1)
        # Đợi mạng rảnh nhưng không quá lâu
        await page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:
        pass # Bỏ qua lỗi scroll để tiếp tục parse, tránh văng script