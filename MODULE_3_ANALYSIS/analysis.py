"""
MODULE_3_ANALYSIS/analysis.py
==============================
Module 3 — Phân tích cảm xúc dùng LLM (Gemini/OpenAI).

Functions
---------
phan_tich_cam_xuc_batch(records, llm_client) -> list[tuple]
    Phân tích cảm xúc cho batch records.
tao_prompt(noi_dung, ngon_ngu) -> str
    Tạo prompt cho LLM.
parse_llm_response(response_text) -> str
    Parse kết quả từ LLM response.
chay_phan_tich(conn, batch_size, llm_provider) -> dict
    Chạy phân tích toàn bộ records chưa có nhãn.

Notes
-----
- Hỗ trợ: Gemini Pro, OpenAI GPT-4o-mini
- Batch 20 records/lần gọi LLM
- Retry 3 lần khi LLM thất bại
- Labels: Tích cực | Tiêu cực | Trung lập
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Optional

import pyodbc
from loguru import logger

from config import settings
from utils.db import update_nhan_cam_xuc


# ── Label Constants ──────────────────────────────────────────

LABEL_TICH_CUC = "Tích cực"
LABEL_TIEU_CUC = "Tiêu cực"
LABEL_TRUNG_LAP = "Trung lập"
VALID_LABELS = {LABEL_TICH_CUC, LABEL_TIEU_CUC, LABEL_TRUNG_LAP}


# ── Prompt Builder ───────────────────────────────────────────

def tao_prompt(
    reviews: list[dict],
    ngon_ngu: str = "vi",
) -> str:
    """
    Tạo prompt cho LLM phân tích cảm xúc batch.

    Parameters
    ----------
    reviews : list[dict]
        Danh sách {'id': MaDanhGia, 'text': NoiDungBinhLuan}.
    ngon_ngu : str
        Ngôn ngữ chính của batch ('vi' hoặc 'en').

    Returns
    -------
    str
        Prompt string cho LLM.
    """
    reviews_json = json.dumps(
        reviews,
        ensure_ascii=False,
        indent=2,
    )

    if ngon_ngu == "vi":
        instruction = (
            "Bạn là chuyên gia phân tích cảm xúc đánh giá du lịch. "
            "Phân tích cảm xúc cho từng đánh giá sau và trả về JSON. "
            "Nhãn chỉ được là: 'Tích cực', 'Tiêu cực', hoặc 'Trung lập'."
        )
    else:
        instruction = (
            "You are a travel review sentiment analysis expert. "
            "Analyze the sentiment of each review and return JSON. "
            "Labels must be exactly: 'Tích cực', 'Tiêu cực', or 'Trung lập'."
        )

    prompt = f"""{instruction}

Input reviews:
{reviews_json}

Trả về JSON array với format:
[
  {{"id": <MaDanhGia>, "label": "<Tích cực|Tiêu cực|Trung lập>"}},
  ...
]

Chỉ trả về JSON array, không có text khác."""

    return prompt


# ── LLM Response Parser ──────────────────────────────────────

def parse_llm_response(response_text: str) -> list[dict]:
    """
    Parse kết quả từ LLM response.

    Parameters
    ----------
    response_text : str
        Raw text từ LLM.

    Returns
    -------
    list[dict]
        Danh sách {'id': int, 'label': str}.
    """
    if not response_text:
        return []

    # Tìm JSON array trong response
    # BUG FIX: regex cũ r"\$.*?\$" tìm chuỗi giữa 2 ký tự $ — không bao giờ
    # match JSON array từ LLM → parse luôn thất bại → toàn bộ phân tích
    # dùng rule-based fallback, không dùng Gemini/OpenAI thật sự.
    json_match = re.search(
        r"\[.*\]",
        response_text,
        re.DOTALL,
    )

    if not json_match:
        logger.debug(
            f"parse_llm_response: Không tìm thấy JSON | "
            f"Response={response_text[:100]}"
        )
        return []

    try:
        results = json.loads(json_match.group())

        # Validate và normalize
        validated: list[dict] = []
        for item in results:
            if not isinstance(item, dict):
                continue

            item_id = item.get("id")
            label = str(item.get("label", "")).strip()

            if item_id is None:
                continue

            # Normalize label
            if label not in VALID_LABELS:
                label_lower = label.lower()
                if any(k in label_lower for k in ["tích", "positive", "good", "great"]):
                    label = LABEL_TICH_CUC
                elif any(k in label_lower for k in ["tiêu", "negative", "bad", "poor"]):
                    label = LABEL_TIEU_CUC
                else:
                    label = LABEL_TRUNG_LAP

            validated.append({"id": item_id, "label": label})

        return validated

    except (json.JSONDecodeError, ValueError) as exc:
        logger.debug(f"parse_llm_response JSON lỗi: {exc}")
        return []


# ── Gemini Client ────────────────────────────────────────────

async def goi_gemini(
    prompt: str,
    api_key: str,
    model: str = "gemini-1.5-flash",  # BUG FIX: gemini-pro deprecated từ 2024
) -> Optional[str]:
    """
    Gọi Gemini API.

    Parameters
    ----------
    prompt : str
        Prompt gửi cho Gemini.
    api_key : str
        Gemini API key.
    model : str
        Model name.

    Returns
    -------
    str or None
        Response text, None nếu thất bại.
    """
    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)

        gemini_model = genai.GenerativeModel(model)

        response = await asyncio.to_thread(
            gemini_model.generate_content,
            prompt,
            generation_config={
                "temperature":     0.1,
                "max_output_tokens": 2048,
                "top_p":           0.8,
                "top_k":           40,
            },
        )

        if response and response.text:
            return response.text.strip()

        return None

    except Exception as exc:
        logger.warning(f"goi_gemini lỗi: {exc}")
        return None


# ── OpenAI Client ────────────────────────────────────────────

async def goi_openai(
    prompt: str,
    api_key: str,
    model: str = "gpt-4o-mini",
) -> Optional[str]:
    """
    Gọi OpenAI API.

    Parameters
    ----------
    prompt : str
        Prompt gửi cho OpenAI.
    api_key : str
        OpenAI API key.
    model : str
        Model name.

    Returns
    -------
    str or None
        Response text, None nếu thất bại.
    """
    try:
        import openai
        client = openai.AsyncOpenAI(api_key=api_key)

        response = await client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role":    "system",
                    "content": (
                        "Bạn là chuyên gia phân tích cảm xúc "
                        "đánh giá du lịch. Chỉ trả về JSON array."
                    ),
                },
                {
                    "role":    "user",
                    "content": prompt,
                },
            ],
            temperature=0.1,
            max_tokens=2048,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        if content:
            return content.strip()

        return None

    except Exception as exc:
        logger.warning(f"goi_openai lỗi: {exc}")
        return None


# ── Batch Analysis ───────────────────────────────────────────

async def phan_tich_cam_xuc_batch(
    records: list[dict],
    llm_provider: str = "gemini",
) -> list[tuple[str, int]]:
    """
    Phân tích cảm xúc cho batch records.

    Parameters
    ----------
    records : list[dict]
        Danh sách {'MaDanhGia': int, 'NoiDungBinhLuan': str,
                   'NgonNgu': str}.
    llm_provider : str
        'gemini' hoặc 'openai'.

    Returns
    -------
    list[tuple[str, int]]
        Danh sách (NhanCamXuc, MaDanhGia).
    """
    if not records:
        return []

    # Chuẩn bị input cho LLM
    reviews_input = [
        {
            "id":   r["MaDanhGia"],
            "text": str(r.get("NoiDungBinhLuan", ""))[:500],
        }
        for r in records
        if r.get("MaDanhGia") and r.get("NoiDungBinhLuan")
    ]

    if not reviews_input:
        return []

    # Xác định ngôn ngữ chính của batch
    ngon_ngu_list = [r.get("NgonNgu", "vi") for r in records]
    ngon_ngu_chinh = (
        "vi" if ngon_ngu_list.count("vi") >= len(ngon_ngu_list) / 2
        else "en"
    )

    # Tạo prompt
    prompt = tao_prompt(reviews_input, ngon_ngu_chinh)

    # Gọi LLM với retry
    response_text = None
    max_retries = 3

    for attempt in range(max_retries):
        try:
            if llm_provider == "gemini" and settings.GEMINI_API_KEY:
                response_text = await goi_gemini(
                    prompt=prompt,
                    api_key=settings.GEMINI_API_KEY,
                    model=settings.GEMINI_MODEL,
                )
            elif llm_provider == "openai" and settings.OPENAI_API_KEY:
                response_text = await goi_openai(
                    prompt=prompt,
                    api_key=settings.OPENAI_API_KEY,
                    model=settings.OPENAI_MODEL,
                )
            else:
                logger.warning(
                    f"Không có API key cho {llm_provider} — "
                    f"dùng rule-based fallback"
                )
                return _rule_based_fallback(records)

            if response_text:
                break

        except Exception as exc:
            logger.warning(
                f"LLM call thất bại | "
                f"Attempt={attempt + 1}/{max_retries} | "
                f"Error={exc}"
            )
            if attempt < max_retries - 1:
                await asyncio.sleep(2.0 * (attempt + 1))

    if not response_text:
        logger.warning(
            f"LLM không trả về kết quả | "
            f"Dùng rule-based fallback"
        )
        return _rule_based_fallback(records)

    # Parse response
    parsed = parse_llm_response(response_text)

    if not parsed:
        logger.warning("parse_llm_response trả về rỗng — dùng fallback")
        return _rule_based_fallback(records)

    # Convert sang format (label, id)
    results: list[tuple[str, int]] = []
    for item in parsed:
        results.append((item["label"], item["id"]))

    logger.debug(
        f"phan_tich_cam_xuc_batch | "
        f"Input={len(records)} | "
        f"Output={len(results)} | "
        f"Provider={llm_provider}"
    )
    return results


# ── Rule-based Fallback ──────────────────────────────────────

def _rule_based_fallback(
    records: list[dict],
) -> list[tuple[str, int]]:
    """
    Phân tích cảm xúc bằng rule-based khi LLM thất bại.

    Parameters
    ----------
    records : list[dict]
        Danh sách records cần phân tích.

    Returns
    -------
    list[tuple[str, int]]
        Danh sách (NhanCamXuc, MaDanhGia).
    """
    # Từ khóa tích cực
    positive_keywords = [
        "tốt", "tuyệt", "xuất sắc", "hài lòng", "thích", "đẹp",
        "sạch", "thân thiện", "chuyên nghiệp", "ngon", "thoải mái",
        "good", "great", "excellent", "amazing", "wonderful", "perfect",
        "clean", "friendly", "recommend", "love", "best", "fantastic",
        "comfortable", "beautiful", "nice", "awesome", "superb",
    ]

    # Từ khóa tiêu cực
    negative_keywords = [
        "tệ", "kém", "thất vọng", "bẩn", "ồn", "chậm", "đắt",
        "không hài lòng", "tồi", "xấu", "lạnh", "nóng", "hỏng",
        "bad", "poor", "terrible", "awful", "dirty", "noisy", "slow",
        "expensive", "disappointed", "worst", "horrible", "disgusting",
        "rude", "unfriendly", "broken", "cold", "hot", "smelly",
    ]

    results: list[tuple[str, int]] = []

    for record in records:
        ma_danh_gia = record.get("MaDanhGia")
        if not ma_danh_gia:
            continue

        noi_dung = str(record.get("NoiDungBinhLuan", "")).lower()
        so_diem = float(record.get("SoDiem", 0) or 0)

        # Đếm từ khóa
        pos_count = sum(1 for kw in positive_keywords if kw in noi_dung)
        neg_count = sum(1 for kw in negative_keywords if kw in noi_dung)

        # Kết hợp điểm số và từ khóa
        if so_diem >= 8.0 or (pos_count > neg_count and so_diem >= 6.0):
            label = LABEL_TICH_CUC
        elif so_diem <= 4.0 or (neg_count > pos_count and so_diem <= 6.0):
            label = LABEL_TIEU_CUC
        else:
            label = LABEL_TRUNG_LAP

        results.append((label, ma_danh_gia))

    return results


# ── Main Analysis Runner ─────────────────────────────────────

async def chay_phan_tich(
    conn: pyodbc.Connection,
    batch_size: int = 20,
    llm_provider: str = "gemini",
) -> dict:
    """
    Chạy phân tích toàn bộ records chưa có nhãn cảm xúc.

    Parameters
    ----------
    conn : pyodbc.Connection
        SQL Server connection.
    batch_size : int
        Số records mỗi lần gọi LLM (default 20).
    llm_provider : str
        'gemini' hoặc 'openai'.

    Returns
    -------
    dict
        Kết quả với keys:
        - total_analyzed: int
        - tich_cuc: int
        - tieu_cuc: int
        - trung_lap: int
        - batches: int
        - errors: int
    """
    stats = {
        "total_analyzed": 0,
        "tich_cuc":       0,
        "tieu_cuc":       0,
        "trung_lap":      0,
        "batches":        0,
        "errors":         0,
    }

    logger.info(
        f"Module 3 bắt đầu | "
        f"Provider={llm_provider} | "
        f"BatchSize={batch_size}"
    )

    try:
        cursor = conn.cursor()

        # Lấy tổng số records chưa phân tích
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM DanhGia
            WHERE NhanCamXuc IS NULL
                AND NoiDungBinhLuan IS NOT NULL
                AND LEN(NoiDungBinhLuan) > 10
            """
        )
        row = cursor.fetchone()
        total_pending = row[0] if row else 0

        logger.info(
            f"Records chưa phân tích: {total_pending:,}"
        )

        if total_pending == 0:
            logger.info("Không có records cần phân tích")
            return stats

        # Xử lý theo batch
        offset = 0
        while True:
            # Lấy batch records
            cursor.execute(
                """
                SELECT TOP (?)
                    MaDanhGia,
                    NoiDungBinhLuan,
                    NgonNgu,
                    SoDiem
                FROM DanhGia
                WHERE NhanCamXuc IS NULL
                    AND NoiDungBinhLuan IS NOT NULL
                    AND LEN(NoiDungBinhLuan) > 10
                ORDER BY MaDanhGia ASC
                OFFSET ? ROWS
                """,
                (batch_size, offset),
            )
            rows = cursor.fetchall()

            if not rows:
                break

            batch_records = [
                {
                    "MaDanhGia":        row[0],
                    "NoiDungBinhLuan":  row[1],
                    "NgonNgu":          row[2] or "vi",
                    "SoDiem":           float(row[3] or 0),
                }
                for row in rows
            ]

            # Phân tích cảm xúc
            try:
                results = await phan_tich_cam_xuc_batch(
                    records=batch_records,
                    llm_provider=llm_provider,
                )

                if results:
                    # Update DB
                    update_nhan_cam_xuc(conn, results)

                    # Đếm labels
                    for label, _ in results:
                        if label == LABEL_TICH_CUC:
                            stats["tich_cuc"] += 1
                        elif label == LABEL_TIEU_CUC:
                            stats["tieu_cuc"] += 1
                        else:
                            stats["trung_lap"] += 1

                    stats["total_analyzed"] += len(results)

                stats["batches"] += 1
                offset += batch_size

                # Log tiến độ
                if stats["batches"] % 10 == 0:
                    logger.info(
                        f"Phân tích tiến độ | "
                        f"Batches={stats['batches']} | "
                        f"Analyzed={stats['total_analyzed']:,} | "
                        f"Tích cực={stats['tich_cuc']:,} | "
                        f"Tiêu cực={stats['tieu_cuc']:,} | "
                        f"Trung lập={stats['trung_lap']:,}"
                    )

                # Rate limit delay
                await asyncio.sleep(1.0)

            except Exception as exc:
                logger.error(
                    f"Batch phân tích lỗi | "
                    f"Offset={offset} | "
                    f"Error={exc}"
                )
                stats["errors"] += 1
                offset += batch_size
                await asyncio.sleep(5.0)
                continue

    except pyodbc.Error as exc:
        logger.error(f"chay_phan_tich DB lỗi: {exc}")

    logger.success(
        f"Module 3 hoàn thành | "
        f"Analyzed={stats['total_analyzed']:,} | "
        f"Tích cực={stats['tich_cuc']:,} | "
        f"Tiêu cực={stats['tieu_cuc']:,} | "
        f"Trung lập={stats['trung_lap']:,} | "
        f"Batches={stats['batches']} | "
        f"Errors={stats['errors']}"
    )
    return stats