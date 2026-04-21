"""
utils/captcha_solver.py
========================
Captcha solver cho Travel Crawler v5.0.

Classes
-------
CaptchaSolver
    Giải captcha dùng OmoCaptcha API hoặc 2captcha.

Notes
-----
- Hỗ trợ: reCAPTCHA v2/v3, hCaptcha, image captcha
- Retry 3 lần khi giải thất bại
- Timeout 120s mỗi lần giải
"""

from __future__ import annotations

import asyncio
import base64
import time
from typing import Optional

import aiohttp
from loguru import logger

from config import settings


class CaptchaSolver:
    """
    Giải captcha dùng OmoCaptcha hoặc 2captcha API.

    Parameters
    ----------
    api_key : str
        API key của captcha service.
    service : str
        'omocaptcha' hoặc '2captcha'.
    timeout : int
        Timeout giải captcha (giây).
    """

    OMOCAPTCHA_SUBMIT = "https://omocaptcha.com/api/submit"
    OMOCAPTCHA_RESULT = "https://omocaptcha.com/api/result"
    TWOCAPTCHA_SUBMIT = "https://2captcha.com/in.php"
    TWOCAPTCHA_RESULT = "https://2captcha.com/res.php"

    def __init__(
        self,
        api_key: Optional[str] = None,
        service: str = "omocaptcha",
        timeout: int = 120,
    ) -> None:
        self.api_key = api_key or settings.OMOCAPTCHA_API_KEY or ""
        self.service = service
        self.timeout = timeout
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Lấy hoặc tạo aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=30)
            )
        return self._session

    async def giai_recaptcha_v2(
        self,
        site_key: str,
        page_url: str,
    ) -> Optional[str]:
        """
        Giải reCAPTCHA v2.

        Parameters
        ----------
        site_key : str
            reCAPTCHA site key.
        page_url : str
            URL trang chứa captcha.

        Returns
        -------
        str or None
            Token giải captcha, None nếu thất bại.
        """
        if not self.api_key:
            logger.warning("Không có captcha API key — bỏ qua giải captcha")
            return None

        logger.debug(
            f"Giải reCAPTCHA v2 | "
            f"SiteKey={site_key[:20]}... | "
            f"URL={page_url}"
        )

        for attempt in range(3):
            try:
                task_id = await self._submit_recaptcha_v2(site_key, page_url)
                if not task_id:
                    continue

                token = await self._poll_result(task_id)
                if token:
                    logger.debug(
                        f"reCAPTCHA v2 giải thành công | "
                        f"Attempt={attempt + 1} | "
                        f"Token={token[:30]}..."
                    )
                    return token

            except Exception as exc:
                logger.warning(
                    f"reCAPTCHA v2 thất bại | "
                    f"Attempt={attempt + 1}/3 | "
                    f"Error={exc}"
                )
                if attempt < 2:
                    await asyncio.sleep(2.0 * (attempt + 1))

        logger.error("reCAPTCHA v2 giải thất bại sau 3 lần")
        return None

    async def giai_recaptcha_v3(
        self,
        site_key: str,
        page_url: str,
        action: str = "submit",
        min_score: float = 0.7,
    ) -> Optional[str]:
        """
        Giải reCAPTCHA v3.

        Parameters
        ----------
        site_key : str
            reCAPTCHA v3 site key.
        page_url : str
            URL trang chứa captcha.
        action : str
            Action name (default: 'submit').
        min_score : float
            Minimum score yêu cầu (default: 0.7).

        Returns
        -------
        str or None
            Token giải captcha, None nếu thất bại.
        """
        if not self.api_key:
            logger.warning("Không có captcha API key — bỏ qua")
            return None

        logger.debug(
            f"Giải reCAPTCHA v3 | "
            f"Action={action} | "
            f"MinScore={min_score}"
        )

        for attempt in range(3):
            try:
                task_id = await self._submit_recaptcha_v3(
                    site_key, page_url, action, min_score
                )
                if not task_id:
                    continue

                token = await self._poll_result(task_id)
                if token:
                    logger.debug(
                        f"reCAPTCHA v3 giải thành công | "
                        f"Attempt={attempt + 1}"
                    )
                    return token

            except Exception as exc:
                logger.warning(
                    f"reCAPTCHA v3 thất bại | "
                    f"Attempt={attempt + 1}/3 | "
                    f"Error={exc}"
                )
                if attempt < 2:
                    await asyncio.sleep(2.0 * (attempt + 1))

        logger.error("reCAPTCHA v3 giải thất bại sau 3 lần")
        return None

    async def giai_hcaptcha(
        self,
        site_key: str,
        page_url: str,
    ) -> Optional[str]:
        """
        Giải hCaptcha.

        Parameters
        ----------
        site_key : str
            hCaptcha site key.
        page_url : str
            URL trang chứa captcha.

        Returns
        -------
        str or None
            Token giải captcha, None nếu thất bại.
        """
        if not self.api_key:
            return None

        logger.debug(f"Giải hCaptcha | SiteKey={site_key[:20]}...")

        for attempt in range(3):
            try:
                task_id = await self._submit_hcaptcha(site_key, page_url)
                if not task_id:
                    continue

                token = await self._poll_result(task_id)
                if token:
                    logger.debug(
                        f"hCaptcha giải thành công | "
                        f"Attempt={attempt + 1}"
                    )
                    return token

            except Exception as exc:
                logger.warning(
                    f"hCaptcha thất bại | "
                    f"Attempt={attempt + 1}/3 | "
                    f"Error={exc}"
                )
                if attempt < 2:
                    await asyncio.sleep(2.0 * (attempt + 1))

        logger.error("hCaptcha giải thất bại sau 3 lần")
        return None

    async def giai_image_captcha(
        self,
        image_bytes: bytes,
    ) -> Optional[str]:
        """
        Giải image captcha.

        Parameters
        ----------
        image_bytes : bytes
            Bytes của ảnh captcha.

        Returns
        -------
        str or None
            Text giải captcha, None nếu thất bại.
        """
        if not self.api_key:
            return None

        image_b64 = base64.b64encode(image_bytes).decode("utf-8")
        logger.debug(
            f"Giải image captcha | "
            f"Size={len(image_bytes) / 1024:.1f}KB"
        )

        for attempt in range(3):
            try:
                task_id = await self._submit_image_captcha(image_b64)
                if not task_id:
                    continue

                result = await self._poll_result(task_id)
                if result:
                    logger.debug(
                        f"Image captcha giải thành công | "
                        f"Result={result}"
                    )
                    return result

            except Exception as exc:
                logger.warning(
                    f"Image captcha thất bại | "
                    f"Attempt={attempt + 1}/3 | "
                    f"Error={exc}"
                )
                if attempt < 2:
                    await asyncio.sleep(2.0 * (attempt + 1))

        logger.error("Image captcha giải thất bại sau 3 lần")
        return None

    # ── Private Submit Methods ───────────────────────────────

    async def _submit_recaptcha_v2(
        self,
        site_key: str,
        page_url: str,
    ) -> Optional[str]:
        """Submit reCAPTCHA v2 task."""
        session = await self._get_session()

        if self.service == "omocaptcha":
            payload = {
                "key":      self.api_key,
                "method":   "userrecaptcha",
                "googlekey": site_key,
                "pageurl":  page_url,
                "json":     1,
            }
            async with session.post(
                self.OMOCAPTCHA_SUBMIT, data=payload
            ) as resp:
                data = await resp.json()
                if data.get("status") == 1:
                    return str(data.get("request", ""))

        elif self.service == "2captcha":
            payload = {
                "key":      self.api_key,
                "method":   "userrecaptcha",
                "googlekey": site_key,
                "pageurl":  page_url,
                "json":     1,
            }
            async with session.post(
                self.TWOCAPTCHA_SUBMIT, data=payload
            ) as resp:
                data = await resp.json()
                if data.get("status") == 1:
                    return str(data.get("request", ""))

        return None

    async def _submit_recaptcha_v3(
        self,
        site_key: str,
        page_url: str,
        action: str,
        min_score: float,
    ) -> Optional[str]:
        """Submit reCAPTCHA v3 task."""
        session = await self._get_session()

        payload = {
            "key":      self.api_key,
            "method":   "userrecaptcha",
            "version":  "v3",
            "googlekey": site_key,
            "pageurl":  page_url,
            "action":   action,
            "min_score": min_score,
            "json":     1,
        }

        url = (
            self.OMOCAPTCHA_SUBMIT
            if self.service == "omocaptcha"
            else self.TWOCAPTCHA_SUBMIT
        )

        async with session.post(url, data=payload) as resp:
            data = await resp.json()
            if data.get("status") == 1:
                return str(data.get("request", ""))

        return None

    async def _submit_hcaptcha(
        self,
        site_key: str,
        page_url: str,
    ) -> Optional[str]:
        """Submit hCaptcha task."""
        session = await self._get_session()

        payload = {
            "key":      self.api_key,
            "method":   "hcaptcha",
            "sitekey":  site_key,
            "pageurl":  page_url,
            "json":     1,
        }

        url = (
            self.OMOCAPTCHA_SUBMIT
            if self.service == "omocaptcha"
            else self.TWOCAPTCHA_SUBMIT
        )

        async with session.post(url, data=payload) as resp:
            data = await resp.json()
            if data.get("status") == 1:
                return str(data.get("request", ""))

        return None

    async def _submit_image_captcha(
        self,
        image_b64: str,
    ) -> Optional[str]:
        """Submit image captcha task."""
        session = await self._get_session()

        payload = {
            "key":    self.api_key,
            "method": "base64",
            "body":   image_b64,
            "json":   1,
        }

        url = (
            self.OMOCAPTCHA_SUBMIT
            if self.service == "omocaptcha"
            else self.TWOCAPTCHA_SUBMIT
        )

        async with session.post(url, data=payload) as resp:
            data = await resp.json()
            if data.get("status") == 1:
                return str(data.get("request", ""))

        return None

    async def _poll_result(
        self,
        task_id: str,
        poll_interval: float = 5.0,
    ) -> Optional[str]:
        """
        Poll kết quả captcha theo task_id.

        Parameters
        ----------
        task_id : str
            Task ID từ submit.
        poll_interval : float
            Khoảng cách giữa các lần poll (giây).

        Returns
        -------
        str or None
            Kết quả captcha, None nếu timeout.
        """
        session = await self._get_session()

        url = (
            self.OMOCAPTCHA_RESULT
            if self.service == "omocaptcha"
            else self.TWOCAPTCHA_RESULT
        )

        params = {
            "key":    self.api_key,
            "action": "get",
            "id":     task_id,
            "json":   1,
        }

        start_time = time.time()

        # Chờ 15s trước khi poll lần đầu
        await asyncio.sleep(15.0)

        while time.time() - start_time < self.timeout:
            try:
                async with session.get(url, params=params) as resp:
                    data = await resp.json()

                    if data.get("status") == 1:
                        return str(data.get("request", ""))

                    error = data.get("request", "")
                    if error not in ("CAPCHA_NOT_READY", "CAPTCHA_NOT_READY"):
                        logger.warning(
                            f"Captcha poll lỗi | "
                            f"TaskID={task_id} | "
                            f"Error={error}"
                        )
                        return None

            except Exception as exc:
                logger.debug(f"Captcha poll exception: {exc}")

            await asyncio.sleep(poll_interval)

        logger.warning(
            f"Captcha timeout | "
            f"TaskID={task_id} | "
            f"Timeout={self.timeout}s"
        )
        return None

    async def close(self) -> None:
        """Đóng aiohttp session."""
        if self._session and not self._session.closed:
            await self._session.close()
            logger.debug("CaptchaSolver session đã đóng")

    async def __aenter__(self) -> "CaptchaSolver":
        return self

    async def __aexit__(self, *args) -> None:
        await self.close()