"""
utils/logger.py
================
Setup Loguru logger cho Travel Crawler v5.0.

Functions
---------
setup_logger() -> None
    Cấu hình Loguru với file rotation và console output.
"""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

from config import settings


def setup_logger() -> None:
    """
    Cấu hình Loguru logger.

    Returns
    -------
    None

    Notes
    -----
    - Console: INFO level, màu sắc
    - File: DEBUG level, rotation 50MB, retention 7 ngày
    - Format: timestamp | level | module | message
    """
    # Xóa handler mặc định
    # ── Console Handler ──────────────────────────────────────
    logger.add(
        sys.stdout,
        level="INFO",
        colorize=True,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:"
            "<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        ),
        backtrace=True,
        diagnose=True,
    )

    # ── File Handler — DEBUG ─────────────────────────────────
    log_dir = Path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)

    logger.add(
        log_dir / "crawler_{time:YYYY-MM-DD}.log",
        level="DEBUG",
        rotation="50 MB",
        retention="7 days",
        compression="zip",
        encoding="utf-8",
        format=(
            "{time:YYYY-MM-DD HH:mm:ss.SSS} | "
            "{level: <8} | "
            "{name}:{function}:{line} | "
            "{message}"
        ),
        backtrace=True,
        diagnose=True,
        enqueue=True,  # Thread-safe async logging
    )

    # ── File Handler — ERROR only ────────────────────────────
    logger.add(
        log_dir / "errors_{time:YYYY-MM-DD}.log",
        level="ERROR",
        rotation="10 MB",
        retention="30 days",
        compression="zip",
        encoding="utf-8",
        format=(
            "{time:YYYY-MM-DD HH:mm:ss.SSS} | "
            "{level: <8} | "
            "{name}:{function}:{line} | "
            "{message}\n"
            "{exception}"
        ),
        backtrace=True,
        diagnose=True,
        enqueue=True,
    )

    logger.info(
        f"Logger khởi tạo | "
        f"LogDir={log_dir.absolute()} | "
        f"Level=DEBUG/INFO/ERROR"
    )
