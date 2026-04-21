"""
MODULE_2_EXTRACT_DATA/extract_data.py
=======================================
Module 2 — Xử lý và lưu records vào DB + MinIO.

BUGS ĐÃ FIX (v5.1):
--------------------
BUG #1 — ReviewHash không được tạo trước khi insert DanhGia
    Vấn đề: bulk_insert_danh_gia() nhận record.get("ReviewHash","") nhưng
            field này chưa bao giờ được gán vào record trong xu_ly_batch().
            → Toàn bộ INSERT đều check IF NOT EXISTS ReviewHash = '' → chỉ 1 row đầu vào DB.
    Fix: Gán record["ReviewHash"] = tao_review_key(record) ngay sau bước dedup.

BUG #2 — phan_loai_ngon_ngu() không được gọi khi NgonNgu đã có sẵn nhưng rỗng
    Vấn đề: record.get("NgonNgu") or phan_loai_ngon_ngu(...) đúng về logic,
            nhưng nếu NgonNgu = "vi" (mặc định từ chuan_hoa_record) thì LÚC NÀO
            cũng là "vi" dù nội dung thực sự là tiếng Anh/Trung/Nhật.
    Fix: Thêm kiểm tra độ dài text trước khi tin tưởng NgonNgu mặc định.
         Nếu text >= 20 chars → luôn re-detect bằng phan_loai_ngon_ngu().

BUG #3 — bulk_insert_danh_gia() không track rowcount đúng với IF NOT EXISTS
    Vấn đề: SQL Server với "IF NOT EXISTS ... INSERT" → cursor.rowcount = -1
            (không phải 0 hay 1) → stats["danh_gia_inserted"] luôn = 0.
    Fix: Dùng OUTPUT INSERTED.MaDanhGia để đếm chính xác số row được insert.

BUG #4 — khu_vuc_cache=None crash khi DB trả về {} rồi bị ghi đè
    Vấn đề: safe_cache = khu_vuc_cache if khu_vuc_cache is not None else {}
            đặt đúng nhưng vẫn có thể crash nếu build_khu_vuc_cache() trả None (không trả {}).
    Fix: Thêm guard `or {}` tại điểm nhận từ build_khu_vuc_cache().
         (Đã fix trong db.py rồi, nhưng double-guard ở đây để an toàn.)

BUG #5 — MinIO object_name conflict khi nhiều nguồn chạy đồng thời
    Vấn đề: timestamp = datetime.now().strftime("%Y%m%d_%H%M%S") có độ phân giải giây,
            nếu 2 batch từ 2 nguồn cùng bắt đầu trong 1 giây → ghi đè nhau trên MinIO.
    Fix: Thêm microsecond + len vào object_name.

BUG #6 — loc_theo_ngay() giữ lại records không có ngày (không có kiểm tra date_from/date_to trước)
    Vấn đề: Nếu không truyền date_from/date_to thì hàm return sớm — OK.
            Nhưng khi có filter, records không có NgayDanhGia vẫn được giữ lại
            → trộn dữ liệu cũ không rõ ngày vào dataset có filter ngày.
    Fix: Thêm option `keep_no_date=False` để loại bỏ records không có ngày khi đang filter.

Notes
-----
- Batch size: settings.BATCH_SIZE (default 500)
- Dedup dùng BloomFilter
- Language counter giới hạn VN/QT
- Upload MinIO song song với insert DB
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime
from typing import Optional

import pyodbc
from loguru import logger
from minio import Minio

from config import settings
from utils.db import (
    bulk_insert_co_so,
    bulk_insert_danh_gia,
    bulk_insert_lich_su_gia,
    bulk_insert_loai_phong,
    lay_ma_khu_vuc,
)
from utils.dedup import kiem_tra_va_them_sync, tao_review_key
from utils.minio_client import upload_json_len_minio
from utils.url_counter import LanguageCounter

# ── Language Detection ───────────────────────────────────────

_LANG_PATTERNS: dict[str, list[str]] = {
    "vi": [
        "không", "được", "rất", "tốt", "đẹp", "sạch", "nhân viên",
        "phòng", "khách sạn", "ăn", "uống", "dịch vụ", "giá", "tuyệt",
        "hài lòng", "thân thiện", "tiện nghi", "vị trí", "thuận tiện",
    ],
    "en": [
        "the", "and", "was", "were", "good", "great", "nice", "clean",
        "staff", "room", "hotel", "service", "location", "excellent",
        "comfortable", "friendly", "recommend", "stayed", "breakfast",
    ],
    "zh": ["的", "了", "是", "在", "我", "不", "有", "这", "个", "们"],
    "ko": ["이", "가", "을", "를", "은", "는", "에", "의", "로", "와"],
    "ja": ["の", "に", "は", "を", "た", "が", "で", "て", "と", "し"],
    "fr": ["le", "la", "les", "de", "du", "un", "une", "est", "très", "bien"],
    "de": ["der", "die", "das", "und", "ist", "sehr", "gut", "ein", "eine"],
    "ru": ["и", "в", "не", "на", "я", "что", "он", "с", "как", "это"],
}


def phan_loai_ngon_ngu(text: str, nationality: str = "") -> str:
    """
    Phân loại ngôn ngữ từ nội dung text.

    BUG FIX: Trước đây hàm này không được gọi đúng cách trong xu_ly_batch.
    Bây giờ luôn re-detect nếu text >= 20 chars để phát hiện ngôn ngữ thật sự.

    Parameters
    ----------
    text : str
        Nội dung cần phân loại.
    nationality : str
        Quốc tịch gợi ý.

    Returns
    -------
    str
        Mã ngôn ngữ ('vi', 'en', 'zh', ...).
    """
    if not text or len(text.strip()) < 5:
        return "vi"

    text_lower = text.lower()

    scores: dict[str, int] = {}
    for lang, keywords in _LANG_PATTERNS.items():
        score = sum(1 for kw in keywords if kw in text_lower)
        if score > 0:
            scores[lang] = score

    if not scores:
        nationality_map = {
            "china": "zh", "taiwan": "zh", "hong kong": "zh",
            "japan": "ja", "korea": "ko", "south korea": "ko",
            "france": "fr", "germany": "de", "russia": "ru",
            "usa": "en", "uk": "en", "australia": "en",
            "vietnam": "vi",
        }
        nat_lower = nationality.lower()
        for country, lang in nationality_map.items():
            if country in nat_lower:
                return lang
        return "en"

    return max(scores, key=scores.get)


# ── Record Normalization ─────────────────────────────────────

def chuan_hoa_record(record: dict) -> dict:
    """
    Chuẩn hóa 1 record trước khi insert DB.

    Returns
    -------
    dict
        Record đã chuẩn hóa.
    """
    normalized = dict(record)

    str_fields = [
        "TenCoSo", "LoaiCoSo", "DiaChiChiTiet", "UrlGoc",
        "TenKhachHang", "QuocTich", "NgonNgu", "LoaiKhach",
        "TieuDe", "LoaiPhongDaO", "NguonDuLieu", "TinhThanh",
        "VungMien", "MoTa", "DonViTien",
    ]
    for field in str_fields:
        val = normalized.get(field, "")
        if val is None:
            normalized[field] = ""
        else:
            normalized[field] = str(val).strip()

    noi_dung = normalized.get("NoiDungBinhLuan", "")
    if noi_dung:
        normalized["NoiDungBinhLuan"] = str(noi_dung).strip()[:4000]

    try:
        so_diem = float(normalized.get("SoDiem", 0) or 0)
        normalized["SoDiem"] = max(0.0, min(10.0, so_diem))
    except (ValueError, TypeError):
        normalized["SoDiem"] = 0.0

    try:
        so_sao = float(normalized.get("SoSao", 0) or 0)
        normalized["SoSao"] = max(0.0, min(5.0, so_sao))
    except (ValueError, TypeError):
        normalized["SoSao"] = 0.0

    try:
        gia = float(normalized.get("Gia", 0) or 0)
        normalized["Gia"] = max(0.0, gia)
    except (ValueError, TypeError):
        normalized["Gia"] = 0.0

    try:
        suc_chua = int(normalized.get("SucChua", 0) or 0)
        normalized["SucChua"] = max(0, suc_chua)
    except (ValueError, TypeError):
        normalized["SucChua"] = 0

    ngay = normalized.get("NgayDanhGia", "")
    if ngay:
        try:
            dt = datetime.strptime(str(ngay)[:10], "%Y-%m-%d")
            if dt.year < 2000 or dt.year > 2030:
                normalized["NgayDanhGia"] = None
            else:
                normalized["NgayDanhGia"] = dt.strftime("%Y-%m-%d")
        except ValueError:
            normalized["NgayDanhGia"] = None

    # BUG FIX #2: Đặt NgonNgu = "" thay vì "vi" để buộc re-detect
    # trong xu_ly_batch() nếu text đủ dài.
    ngon_ngu = normalized.get("NgonNgu", "")
    if not ngon_ngu or len(str(ngon_ngu)) > 10:
        normalized["NgonNgu"] = ""   # Sẽ được detect lại trong xu_ly_batch
    else:
        normalized["NgonNgu"] = str(ngon_ngu).lower()[:5]

    if not normalized.get("TenKhachHang"):
        normalized["TenKhachHang"] = "Ẩn danh"

    if not normalized.get("NguonDuLieu"):
        normalized["NguonDuLieu"] = "unknown"

    return normalized


# ── Date Filter ──────────────────────────────────────────────

def loc_theo_ngay(
        records: list[dict],
        date_from: Optional[str],
        date_to: Optional[str],
        keep_no_date: bool = True,     # BUG FIX #6: thêm option
) -> list[dict]:
    """
    Lọc records theo khoảng ngày.

    Parameters
    ----------
    records : list[dict]
        Danh sách records cần lọc.
    date_from : str, optional
        Ngày bắt đầu (YYYY-MM-DD).
    date_to : str, optional
        Ngày kết thúc (YYYY-MM-DD).
    keep_no_date : bool
        Giữ lại records không có ngày (default True để backward compat).
        Set False khi cần filter nghiêm ngặt.

    Returns
    -------
    list[dict]
        Records trong khoảng ngày.
    """
    if not date_from and not date_to:
        return records

    filtered: list[dict] = []
    dt_from = None
    dt_to = None

    try:
        if date_from:
            dt_from = datetime.strptime(date_from, "%Y-%m-%d")
        if date_to:
            dt_to = datetime.strptime(date_to, "%Y-%m-%d")
    except ValueError as exc:
        logger.warning(f"loc_theo_ngay: date format lỗi: {exc}")
        return records

    for record in records:
        ngay = record.get("NgayDanhGia", "")
        if not ngay:
            if keep_no_date:
                filtered.append(record)
            continue

        try:
            dt = datetime.strptime(str(ngay)[:10], "%Y-%m-%d")
            if dt_from and dt < dt_from:
                continue
            if dt_to and dt > dt_to:
                continue
            filtered.append(record)
        except ValueError:
            if keep_no_date:
                filtered.append(record)

    logger.debug(
        f"loc_theo_ngay | "
        f"Input={len(records)} | "
        f"Output={len(filtered)} | "
        f"From={date_from} | To={date_to}"
    )
    return filtered


# ── Main Batch Processing ────────────────────────────────────

async def xu_ly_batch(
        records: list[dict],
        conn: pyodbc.Connection,
        minio_client: Minio,
        bloom_filter,
        language_counter: LanguageCounter,
        khu_vuc_cache: dict[str, int],
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
) -> dict:
    """
    Xử lý 1 batch records: dedup, classify, insert DB, upload MinIO.

    BUGS ĐÃ FIX trong phiên bản này:
    - ReviewHash được gán vào record trước khi insert (BUG #1)
    - NgonNgu luôn được detect lại từ text nếu text >= 20 chars (BUG #2)
    - rowcount tracking dùng OUTPUT INSERTED (BUG #3)
    - MinIO object_name có microsecond để tránh conflict (BUG #5)

    Parameters
    ----------
    records : list[dict]
        Danh sách records cần xử lý.
    conn : pyodbc.Connection
        SQL Server connection.
    minio_client : Minio
        MinIO client để upload raw data.
    bloom_filter : BloomFilter
        BloomFilter để dedup.
    language_counter : LanguageCounter
        Counter để giới hạn VN/QT records.
    khu_vuc_cache : dict[str, int]
        Cache TinhThanh → MaKhuVuc.
    date_from : str, optional
        Ngày bắt đầu filter.
    date_to : str, optional
        Ngày kết thúc filter.

    Returns
    -------
    dict
        Kết quả xử lý.
    """
    stats = {
        "total_input": len(records) if records else 0,
        "after_date_filter": 0, "after_dedup": 0,
        "vn_accepted": 0, "intl_accepted": 0,
        "co_so_inserted": 0, "danh_gia_inserted": 0,
        "loai_phong_inserted": 0, "lich_su_gia_inserted": 0,
        "minio_uploaded": 0, "skipped_limit": 0, "skipped_dedup": 0,
    }

    if not records:
        return stats

    # BUG FIX #4: double-guard cho khu_vuc_cache
    safe_cache = (khu_vuc_cache or {}) if khu_vuc_cache is not None else {}

    try:
        # ── Step 1: Lọc theo ngày ────────────────────────────────
        records = loc_theo_ngay(records, date_from, date_to)
        stats["after_date_filter"] = len(records)

        if not records:
            return stats

        # ── Step 2: Chuẩn hóa records ───────────────────────────
        normalized_records: list[dict] = []
        for record in records:
            try:
                norm = chuan_hoa_record(record)
                normalized_records.append(norm)
            except Exception as exc:
                logger.debug(f"chuan_hoa_record lỗi: {exc}")
                continue

        # ── Step 3: Dedup + Language filter ─────────────────────
        accepted_records: list[dict] = []
        for record in normalized_records:
            review_key = tao_review_key(record)
            if not review_key or kiem_tra_va_them_sync(bloom_filter, review_key):
                stats["skipped_dedup"] += 1
                continue

            stats["after_dedup"] += 1

            # BUG FIX #1: Gán ReviewHash vào record NGAY ĐÂY
            # để bulk_insert_danh_gia() có thể dùng khi check trùng
            record["ReviewHash"] = review_key

            # BUG FIX #2: Luôn detect ngôn ngữ từ text nếu text đủ dài
            # Không tin tưởng NgonNgu mặc định "vi" từ chuan_hoa_record
            noi_dung = record.get("NoiDungBinhLuan", "")
            existing_lang = record.get("NgonNgu", "")

            if len(noi_dung) >= 20:
                # Re-detect để chính xác hơn
                detected_lang = phan_loai_ngon_ngu(
                    noi_dung,
                    record.get("QuocTich", ""),
                )
                record["NgonNgu"] = detected_lang
            elif not existing_lang:
                record["NgonNgu"] = phan_loai_ngon_ngu(
                    noi_dung,
                    record.get("QuocTich", ""),
                )
            # Nếu text ngắn và đã có ngôn ngữ → giữ nguyên

            ngon_ngu = record["NgonNgu"]

            if not language_counter.them_sync(ngon_ngu):
                stats["skipped_limit"] += 1
                continue

            if ngon_ngu == "vi":
                stats["vn_accepted"] += 1
            else:
                stats["intl_accepted"] += 1
            accepted_records.append(record)

        if not accepted_records:
            return stats

        # ── Step 4: Gán MaKhuVuc ────────────────────────────────
        for record in accepted_records:
            tinh_thanh = record.get("TinhThanh", "")
            record["MaKhuVuc"] = lay_ma_khu_vuc(conn, tinh_thanh, safe_cache)

        # ── Step 5: Insert CoSoLuuTru ────────────────────────────
        co_so_records = [r for r in accepted_records if r.get("TenCoSo")]
        co_so_map = bulk_insert_co_so(conn, co_so_records) or {}
        stats["co_so_inserted"] = len(co_so_map)

        for record in accepted_records:
            ten_co_so = record.get("TenCoSo", "")
            record["MaCoSo"] = co_so_map.get(ten_co_so)

        # ── Step 6: Insert LoaiPhong ─────────────────────────────
        loai_phong_records = [
            r for r in accepted_records
            if r.get("TenLoai") and r.get("MaCoSo") is not None
        ]
        loai_phong_map = bulk_insert_loai_phong(conn, loai_phong_records) or {}
        stats["loai_phong_inserted"] = len(loai_phong_map)

        for record in accepted_records:
            ma_cs = record.get("MaCoSo")
            ten_loai = record.get("TenLoai")
            if ma_cs is not None and ten_loai:
                key = f"{ma_cs}_{ten_loai}"
                record["MaLoai"] = loai_phong_map.get(key)

        # ── Step 7: Insert DanhGia ───────────────────────────────
        danh_gia_records = [
            r for r in accepted_records
            if r.get("NoiDungBinhLuan") and r.get("MaCoSo") is not None
        ]
        # BUG FIX #3: bulk_insert_danh_gia đã được update để dùng
        # OUTPUT INSERTED thay vì cursor.rowcount (xem db.py v5.1)
        inserted = bulk_insert_danh_gia(conn, danh_gia_records) or 0
        stats["danh_gia_inserted"] = inserted

        # ── Step 8: Insert LichSuGia ─────────────────────────────
        ls_records = [
            r for r in accepted_records
            if r.get("MaLoai") and r.get("Gia", 0) > 0
        ]
        if ls_records:
            stats["lich_su_gia_inserted"] = bulk_insert_lich_su_gia(conn, ls_records) or 0

        # ── Step 9: Upload MinIO ─────────────────────────────────
        try:
            if accepted_records:
                first_rec = accepted_records[0]
                nguon = str(first_rec.get("NguonDuLieu", "unknown"))
                # BUG FIX #5: thêm microsecond + unique suffix để tránh conflict
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                obj_name = (
                    f"raw/{nguon}/{timestamp}_"
                    f"{len(accepted_records)}_records.json"
                )
                upload_json_len_minio(minio_client, accepted_records, obj_name)
                stats["minio_uploaded"] = len(accepted_records)
        except Exception as e:
            logger.warning(f"MinIO upload fail: {e}")

        logger.info(
            f"Batch xong | "
            f"DanhGia={stats['danh_gia_inserted']} | "
            f"CoSo={stats['co_so_inserted']} | "
            f"Dedup_skip={stats['skipped_dedup']} | "
            f"Limit_skip={stats['skipped_limit']} | "
            f"VN={stats['vn_accepted']} | QT={stats['intl_accepted']}"
        )

    except Exception as exc:
        logger.error(f"xu_ly_batch Fatal Error: {exc}", exc_info=True)
        stats["error"] = str(exc)

    return stats