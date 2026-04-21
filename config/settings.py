"""
config/settings.py
===================
Cấu hình toàn hệ thống Travel Crawler v5.0.
Tự động tích hợp cấu hình từ file Proxies.yaml.
"""

from __future__ import annotations
import os
import yaml
from typing import Optional, List
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Cấu hình toàn hệ thống."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    # ── SQL Server ───────────────────────────────────────────
    SQL_SERVER:   str = Field(default="LEHOANGANH2004")
    SQL_DATABASE: str = Field(default="BIG_DATA")
    SQL_USERNAME: str = Field(default="")
    SQL_PASSWORD: str = Field(default="")

    # ── MinIO ────────────────────────────────────────────────
    MINIO_ENDPOINT:   str  = Field(default="localhost:9000")
    MINIO_ACCESS_KEY: str  = Field(default="minioadmin")
    MINIO_SECRET_KEY: str  = Field(default="minioadmin")
    MINIO_BUCKET:     str  = Field(default="du-lieu-du-lich")
    MINIO_SECURE:     bool = Field(default=False)

    # ── LLM ─────────────────────────────────────────────────
    GEMINI_API_KEY: str = Field(default="AIzaSyD7FRisgBd_aSzLVe9qbmoT-QqcijEsyCk")
    GEMINI_MODEL:   str = Field(default="gemini-1.5-flash")
    OPENAI_MODEL:   str = Field(default="gpt-4o-mini")

    # ── Captcha ──────────────────────────────────────────────
    OMOCAPTCHA_API_KEY: str = Field(default="OMO_3CLGVJG4KUYSQJK9C7JPLHOP9GCLI24HL1F6REMTAYJTPXKTB3POZWASUBQM1A1776687273")

    # ── Crawler Settings ─────────────────────────────────────
    VN_REVIEW_LIMIT:   int = Field(default=25_000)
    INTL_REVIEW_LIMIT: int = Field(default=25_000)
    BATCH_SIZE:        int = Field(default=1000)
    CHECKPOINT_FILE:   str = Field(default="checkpoint.log")

    # ── Proxy Settings (Khai báo để tránh lỗi AttributeError) ──
    PROXY_HOST:          Optional[str] = Field(default=None)
    PROXY_PORT:          int           = Field(default=1080)
    PROXY_TIMEOUT:       int           = Field(default=15)
    PROXY_MAX_RETRIES:   int           = Field(default=3)
    PROXY_ROTATE_MODE:   str           = Field(default="cycle")
    PROXY_BAN_THRESHOLD: int           = Field(default=5)
    ROTATING_PROXIES:    List[str]     = Field(default_factory=list)

    DEBUG: bool = Field(default=False)
    # ── User Agents ──────────────────────────────────────────
    DESKTOP_USER_AGENTS: list[str] = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
    ]
    MOBILE_USER_AGENTS: list[str] = [
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
    ]

    # ── Validators ───────────────────────────────────────────
    @field_validator("VN_REVIEW_LIMIT", "INTL_REVIEW_LIMIT", "BATCH_SIZE")
    @classmethod
    def validate_positive_int(cls, v: int) -> int:
        if v <= 0:
            raise ValueError(f"Phải là số dương, nhận được: {v}")
        return v

    @field_validator("PROXY_PORT")
    @classmethod
    def validate_port(cls, v: int) -> int:
        if not (1 <= v <= 65535):
            raise ValueError(f"Port phải trong [1, 65535], nhận được: {v}")
        return v

# ── Khởi tạo Singleton ──
settings = Settings()

# ── Hàm Load Proxy từ file YAML ──
def load_proxies_from_yaml():
    """Nạp dữ liệu từ file Proxies.yaml vào đối tượng settings."""
    # Tìm file Proxies.yaml ở thư mục gốc của project
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    yaml_path = os.path.join(base_dir, "Proxies.yaml")

    if os.path.exists(yaml_path):
        try:
            with open(yaml_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)

                # 1. Nạp danh sách proxy
                proxies = data.get('rotating_proxies', [])
                settings.ROTATING_PROXIES = proxies

                # 2. Nạp các cấu hình đi kèm
                y_settings = data.get('settings', {})
                settings.PROXY_TIMEOUT = y_settings.get('timeout', settings.PROXY_TIMEOUT)
                settings.PROXY_MAX_RETRIES = y_settings.get('max_retries', settings.PROXY_MAX_RETRIES)
                settings.PROXY_ROTATE_MODE = y_settings.get('rotate_mode', settings.PROXY_ROTATE_MODE)
                settings.PROXY_BAN_THRESHOLD = y_settings.get('ban_threshold', settings.PROXY_BAN_THRESHOLD)

                # 3. Gán PROXY_HOST để vượt qua check logic trong main.py
                if proxies:
                    # Lấy IP của proxy đầu tiên gán làm Host đại diện
                    settings.PROXY_HOST = proxies[0].split(':')[0]

                print(f"✅ Đã nạp {len(proxies)} proxies từ file YAML.")
        except Exception as e:
            print(f"⚠️ Lỗi khi đọc file YAML: {e}")
    else:
        print("⚠️ Không tìm thấy file Proxies.yaml, sử dụng cấu hình mặc định.")

# Thực thi nạp proxy ngay khi module được gọi
load_proxies_from_yaml()