# utils/dedup.py
from __future__ import annotations

import hashlib
import pickle
from pathlib import Path

from loguru import logger
from pybloom_live import ScalableBloomFilter

BLOOM_FILE = Path("checkpoint_bloom.bin")


def load_bloom_filter() -> ScalableBloomFilter:
    if BLOOM_FILE.exists():
        try:
            with open(BLOOM_FILE, "rb") as f:
                bf = pickle.load(f)
            logger.info(f"BloomFilter loaded | File={BLOOM_FILE}")
            return bf
        except Exception as exc:
            logger.warning(f"Load BloomFilter lỗi: {exc} — tạo mới")

    bf = ScalableBloomFilter(
        initial_capacity=100_000,
        error_rate=0.001,
        mode=ScalableBloomFilter.LARGE_SET_GROWTH,
    )
    logger.info("BloomFilter mới được tạo")
    return bf


def save_bloom_filter(bf: ScalableBloomFilter) -> None:
    try:
        with open(BLOOM_FILE, "wb") as f:
            pickle.dump(bf, f)
        logger.debug(f"BloomFilter saved | File={BLOOM_FILE}")
    except Exception as exc:
        logger.error(f"Save BloomFilter lỗi: {exc}")


def tinh_review_hash(text: str) -> str:
    if not text or not text.strip():
        return ""
    return hashlib.md5(
        text.lower().strip().encode("utf-8")
    ).hexdigest()


def tao_review_key(record: dict) -> str:
    nguon    = record.get("NguonDuLieu", "")
    ten      = record.get("TenCoSo", "")
    noi_dung = record.get("NoiDungBinhLuan", "")[:200]
    ngay     = str(record.get("NgayDanhGia", ""))
    key = f"{nguon}|{ten}|{noi_dung}|{ngay}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def kiem_tra_trung_lap(
    bf: ScalableBloomFilter,
    review_hash: str,
) -> bool:
    if not review_hash:
        return False
    return review_hash in bf


def them_vao_bloom(
    bf: ScalableBloomFilter,
    review_hash: str,
) -> None:
    if review_hash:
        bf.add(review_hash)


def kiem_tra_va_them_sync(
    bf: ScalableBloomFilter,
    key: str,
) -> bool:
    if not key:
        return False
    if key in bf:
        return True
    bf.add(key)
    return False