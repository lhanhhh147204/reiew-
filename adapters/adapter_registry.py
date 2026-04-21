"""
adapters/adapter_registry.py
=============================
Registry để load adapter theo tên nguồn.

Functions
---------
load_adapter(source_name) -> BaseAdapter | None
    Load và khởi tạo adapter theo tên nguồn.
list_adapters() -> list[str]
    Liệt kê tất cả adapters có sẵn.
get_adapter_info(source_name) -> dict
    Lấy thông tin adapter.

Notes
-----
- Dynamic import theo tên file
- Tất cả adapters phải có class Adapter
- Tự động load config từ sources.yaml
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Optional

import yaml
from loguru import logger


# ── Sources Config ───────────────────────────────────────────

def _load_sources_config() -> dict:
    """Load sources.yaml config."""
    config_path = Path("config/sources.yaml")
    if not config_path.exists():
        logger.warning(f"sources.yaml không tồn tại | Path={config_path}")
        return {}
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
            return data.get("sources", {})
    except Exception as exc:
        logger.error(f"Load sources.yaml lỗi: {exc}")
        return {}


_SOURCES_CONFIG: dict = _load_sources_config()


# ── Adapter Registry ─────────────────────────────────────────

# Map source_name → module path
_ADAPTER_MAP: dict[str, str] = {
    # Phase 0
    "travel_com_vn":    "adapters.adapter_travel_com_vn",
    # Phase 1
    "traveloka":        "adapters.adapter_traveloka",
    "mytour":           "adapters.adapter_mytour",
    "ivivu":            "adapters.adapter_ivivu",
    "vntrip":           "adapters.adapter_vntrip",
    "gotadi":           "adapters.adapter_gotadi",
    "chudu24":          "adapters.adapter_chudu24",
    # Phase 2
    "vietnambooking":   "adapters.adapter_vietnambooking",
    "dulichvietnam":    "adapters.adapter_dulichvietnam",
    "tourde":           "adapters.adapter_tourde",
    "foody":            "adapters.adapter_foody",
    "diadiem":          "adapters.adapter_diadiem",
    "saigontourist":    "adapters.adapter_saigontourist",
    "vietnamtourism":   "adapters.adapter_vietnamtourism",
    # Phase 3
    "agoda":            "adapters.adapter_agoda",
    "booking":          "adapters.adapter_booking",
    "klook":            "adapters.adapter_klook",
    "cungcau":          "adapters.adapter_cungcau",
    "review_ivivu":     "adapters.adapter_review_ivivu",
    "tripadvisor":      "adapters.adapter_tripadvisor",
}


def load_adapter(source_name: str) -> Optional[object]:
    """
    Load và khởi tạo adapter theo tên nguồn.

    Parameters
    ----------
    source_name : str
        Tên nguồn (VD: 'traveloka', 'booking').

    Returns
    -------
    BaseAdapter or None
        Adapter instance đã khởi tạo, None nếu không tìm thấy.

    Examples
    --------
    >>> adapter = load_adapter("traveloka")
    >>> adapter.SOURCE_NAME
    'traveloka'
    """
    source_name = source_name.lower().strip()

    if source_name not in _ADAPTER_MAP:
        logger.error(
            f"Adapter không tồn tại | "
            f"Source={source_name} | "
            f"Available={list(_ADAPTER_MAP.keys())}"
        )
        return None

    module_path = _ADAPTER_MAP[source_name]

    try:
        module = importlib.import_module(module_path)
        adapter_class = getattr(module, "Adapter")

        # Lấy config từ sources.yaml
        source_config = _SOURCES_CONFIG.get(source_name, {})
        start_urls = source_config.get("start_urls", [])

        # Khởi tạo adapter
        adapter = adapter_class()

        # Inject start_urls nếu có trong config
        if start_urls:
            adapter._start_urls = start_urls

        logger.info(
            f"Adapter loaded | "
            f"Source={source_name} | "
            f"Module={module_path} | "
            f"StartURLs={len(start_urls)}"
        )
        return adapter

    except ImportError as exc:
        logger.error(
            f"Import adapter thất bại | "
            f"Source={source_name} | "
            f"Module={module_path} | "
            f"Error={exc}"
        )
        return None
    except AttributeError as exc:
        logger.error(
            f"Adapter class không tồn tại | "
            f"Module={module_path} | "
            f"Error={exc}"
        )
        return None
    except Exception as exc:
        logger.error(
            f"load_adapter lỗi | "
            f"Source={source_name} | "
            f"Error={exc}"
        )
        return None


def list_adapters() -> list[str]:
    """
    Liệt kê tất cả adapters có sẵn.

    Returns
    -------
    list[str]
        Danh sách tên nguồn.
    """
    return list(_ADAPTER_MAP.keys())


def get_adapter_info(source_name: str) -> dict:
    """
    Lấy thông tin adapter từ sources.yaml.

    Parameters
    ----------
    source_name : str
        Tên nguồn.

    Returns
    -------
    dict
        Thông tin cấu hình adapter.
    """
    source_config = _SOURCES_CONFIG.get(source_name, {})
    module_path = _ADAPTER_MAP.get(source_name, "")

    return {
        "source_name":  source_name,
        "module_path":  module_path,
        "phase":        source_config.get("phase", -1),
        "group":        source_config.get("group", ""),
        "type":         source_config.get("type", ""),
        "enabled":      source_config.get("enabled", True),
        "priority":     source_config.get("priority", 99),
        "pages":        source_config.get("pages", 20),
        "delay_range":  source_config.get("delay_range", [2.0, 4.0]),
        "need_captcha": source_config.get("need_captcha", False),
        "start_urls":   source_config.get("start_urls", []),
    }


def get_phase_sources(phase: int) -> list[str]:
    """
    Lấy danh sách nguồn theo phase.

    Parameters
    ----------
    phase : int
        Phase number (0-3).

    Returns
    -------
    list[str]
        Danh sách tên nguồn trong phase, sắp xếp theo priority.
    """
    sources = []
    for source_name, config in _SOURCES_CONFIG.items():
        if config.get("phase") == phase and config.get("enabled", True):
            sources.append((
                source_name,
                config.get("priority", 99),
            ))

    # Sắp xếp theo priority
    sources.sort(key=lambda x: x[1])
    return [s[0] for s in sources]