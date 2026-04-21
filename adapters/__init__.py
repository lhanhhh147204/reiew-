"""
adapters/__init__.py
=====================
Adapters package cho Travel Crawler v5.0.
"""

from adapters.adapter_registry import (
    get_adapter_info,
    get_phase_sources,
    list_adapters,
    load_adapter,
)

__all__ = [
    "load_adapter",
    "list_adapters",
    "get_adapter_info",
    "get_phase_sources",
]