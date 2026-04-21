"""
utils/db.py (v5.1 — PATCHED)
==============================
BUG FIX duy nhất so với v5.0:

BUG #3 — bulk_insert_danh_gia() rowcount luôn = -1
    Vấn đề: "IF NOT EXISTS ... BEGIN INSERT ... END" trong SQL Server
            không trả về rowcount cho câu IF block → cursor.rowcount = -1.
            → stats["danh_gia_inserted"] luôn = 0 dù data đã được insert.
    Fix: Dùng OUTPUT INSERTED.MaDanhGia để đếm chính xác.
         Đổi SQL sang dạng INSERT ... SELECT WHERE NOT EXISTS.
"""

from __future__ import annotations

import time
from typing import Optional

import pyodbc
from loguru import logger

from config import settings


# ── Connection ───────────────────────────────────────────────

def khoi_tao_ket_noi_sql() -> pyodbc.Connection:
    """
    Tạo kết nối SQL Server dùng Windows Authentication hoặc SQL Auth.
    """
    from config.settings import settings

    _use_windows_auth = not (settings.SQL_USERNAME and settings.SQL_USERNAME.strip())

    if _use_windows_auth:
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={settings.SQL_SERVER};"
            f"DATABASE={settings.SQL_DATABASE};"
            f"Trusted_Connection=yes;"
            f"TrustServerCertificate=yes;"
            f"Timeout=30;"
        )
    else:
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={settings.SQL_SERVER};"
            f"DATABASE={settings.SQL_DATABASE};"
            f"UID={settings.SQL_USERNAME};"
            f"PWD={settings.SQL_PASSWORD};"
            f"TrustServerCertificate=yes;"
            f"Connection Timeout=30;"
        )

    max_retries = 3
    for attempt in range(max_retries):
        try:
            conn = pyodbc.connect(conn_str, autocommit=False)
            conn.setdecoding(pyodbc.SQL_CHAR, encoding="utf-8")
            conn.setdecoding(pyodbc.SQL_WCHAR, encoding="utf-16-le")
            conn.setencoding(encoding="utf-8")
            logger.info(
                f"SQL Server kết nối thành công | "
                f"Server={settings.SQL_SERVER} | "
                f"DB={settings.SQL_DATABASE} | "
                f"Auth={'Windows' if _use_windows_auth else 'SQL'}"
            )
            return conn
        except pyodbc.Error as exc:
            logger.warning(
                f"SQL Server kết nối thất bại | "
                f"Attempt={attempt + 1}/{max_retries} | "
                f"Error={exc}"
            )
            if attempt < max_retries - 1:
                time.sleep(2.0 * (attempt + 1))
            else:
                raise


# ── KhuVuc Cache ─────────────────────────────────────────────

def build_khu_vuc_cache(conn: pyodbc.Connection) -> dict[str, int]:
    cache: dict[str, int] = {}
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT MaKhuVuc, TinhThanh FROM KhuVuc")
        rows = cursor.fetchall()
        for row in rows:
            ma_khu_vuc, tinh_thanh = row[0], row[1]
            if tinh_thanh:
                cache[tinh_thanh.lower().strip()] = ma_khu_vuc

        logger.info(f"KhuVuc cache built | Count={len(cache)}")
        return cache

    except pyodbc.Error as exc:
        logger.error(f"build_khu_vuc_cache lỗi: {exc}")
        return {}


def lay_ma_khu_vuc(
    conn: pyodbc.Connection,
    tinh_thanh: str,
    cache: dict[str, int],
) -> Optional[int]:
    if not tinh_thanh:
        return None

    key = tinh_thanh.lower().strip()

    if key in cache:
        return cache[key]

    for cached_key, ma_khu_vuc in cache.items():
        if key in cached_key or cached_key in key:
            cache[key] = ma_khu_vuc
            return ma_khu_vuc

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 1 MaKhuVuc
            FROM KhuVuc
            WHERE LOWER(TinhThanh) LIKE ?
            ORDER BY MaKhuVuc ASC
            """,
            (f"%{key}%",),
        )
        row = cursor.fetchone()
        if row:
            cache[key] = row[0]
            return row[0]
    except pyodbc.Error as exc:
        logger.debug(f"lay_ma_khu_vuc query lỗi: {exc}")

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT TOP 1 MaKhuVuc FROM KhuVuc ORDER BY MaKhuVuc")
        row = cursor.fetchone()
        if row:
            cache[key] = row[0]
            return row[0]
    except pyodbc.Error:
        pass

    return None


# ── Bulk Insert CoSoLuuTru ───────────────────────────────────

def bulk_insert_co_so(
    conn: pyodbc.Connection,
    records: list[dict],
) -> dict[str, int]:
    if not records:
        return {}

    co_so_map: dict[str, int] = {}

    try:
        cursor = conn.cursor()

        for record in records:
            ten_co_so = record.get("TenCoSo", "").strip()
            if not ten_co_so:
                continue

            nguon = record.get("NguonDuLieu", "")
            cursor.execute(
                """
                MERGE CoSoLuuTru AS target
                USING (
                    SELECT ? AS TenCoSo, ? AS LoaiCoSo,
                           ? AS DiaChiChiTiet, ? AS SoSao,
                           ? AS UrlGoc, ? AS MoTa,
                           ? AS NguonDuLieu, ? AS MaKhuVuc
                ) AS source
                ON (
                    target.TenCoSo = source.TenCoSo
                    AND target.NguonDuLieu = source.NguonDuLieu
                )
                WHEN NOT MATCHED THEN
                    INSERT (TenCoSo, LoaiCoSo, DiaChiChiTiet,
                            SoSao, UrlGoc, MoTa, NguonDuLieu, MaKhuVuc)
                    VALUES (source.TenCoSo, source.LoaiCoSo,
                            source.DiaChiChiTiet, source.SoSao,
                            source.UrlGoc, source.MoTa,
                            source.NguonDuLieu, source.MaKhuVuc)
                WHEN MATCHED THEN
                    UPDATE SET
                        SoSao = source.SoSao,
                        DiaChiChiTiet = COALESCE(source.DiaChiChiTiet, target.DiaChiChiTiet),
                        MaKhuVuc = COALESCE(source.MaKhuVuc, target.MaKhuVuc);
                """,
                (
                    ten_co_so,
                    record.get("LoaiCoSo", "Khách Sạn"),
                    record.get("DiaChiChiTiet", ""),
                    record.get("SoSao", 0.0),
                    record.get("UrlGoc", ""),
                    record.get("MoTa", ""),
                    nguon,
                    record.get("MaKhuVuc"),
                ),
            )
            cursor.execute(
                "SELECT MaCoSo FROM CoSoLuuTru WHERE TenCoSo = ? AND NguonDuLieu = ?",
                (ten_co_so, nguon),
            )
            row = cursor.fetchone()
            if row:
                co_so_map[ten_co_so] = row[0]

        conn.commit()
        logger.debug(
            f"bulk_insert_co_so | "
            f"Input={len(records)} | "
            f"Mapped={len(co_so_map)}"
        )
        return co_so_map

    except pyodbc.Error as exc:
        conn.rollback()
        logger.error(f"bulk_insert_co_so lỗi: {exc}")
        return {}


# ── Bulk Insert DanhGia ──────────────────────────────────────

def bulk_insert_danh_gia(
    conn: pyodbc.Connection,
    records: list[dict],
) -> int:
    """
    Bulk insert DanhGia — bỏ qua duplicate ReviewHash.

    BUG FIX #3:
    -----------
    SQL Server: "IF NOT EXISTS ... BEGIN INSERT END" → cursor.rowcount = -1
    (ODBC không trả rowcount cho control-flow statements).

    Giải pháp: Dùng INSERT ... SELECT WHERE NOT EXISTS + OUTPUT INSERTED.MaDanhGia
    để đếm chính xác số row được insert thật sự.

    Parameters
    ----------
    conn : pyodbc.Connection
    records : list[dict]

    Returns
    -------
    int
        Số rows đã insert thành công.
    """
    if not records:
        return 0

    inserted = 0

    try:
        cursor = conn.cursor()

        for record in records:
            review_hash = record.get("ReviewHash", "")
            noi_dung = record.get("NoiDungBinhLuan", "")

            if not noi_dung or not str(noi_dung).strip():
                continue

            if not review_hash:
                logger.debug("Bỏ qua record: ReviewHash rỗng")
                continue

            try:
                # BUG FIX #3: Dùng INSERT ... OUTPUT thay IF NOT EXISTS
                # OUTPUT INSERTED.MaDanhGia trả về 1 row nếu insert thành công,
                # trả về 0 row nếu WHERE NOT EXISTS block insert.
                cursor.execute(
                    """
                    INSERT INTO DanhGia (
                        MaCoSo, TenKhachHang, QuocTich, NgonNgu,
                        LoaiKhach, SoDiem, NoiDungBinhLuan, TieuDe,
                        NgayDanhGia, LoaiPhongDaO, ReviewHash,
                        NguonDuLieu, NhanCamXuc
                    )
                    OUTPUT INSERTED.MaDanhGia
                    SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    WHERE NOT EXISTS (
                        SELECT 1 FROM DanhGia WHERE ReviewHash = ?
                    )
                    """,
                    (
                        record.get("MaCoSo"),
                        record.get("TenKhachHang", "Ẩn danh"),
                        record.get("QuocTich", ""),
                        record.get("NgonNgu", "vi"),
                        record.get("LoaiKhach", ""),
                        record.get("SoDiem", 0.0),
                        noi_dung,
                        record.get("TieuDe", ""),
                        record.get("NgayDanhGia"),
                        record.get("LoaiPhongDaO", ""),
                        review_hash,
                        record.get("NguonDuLieu", ""),
                        record.get("NhanCamXuc"),
                        review_hash,  # param cho WHERE NOT EXISTS
                    ),
                )
                # Nếu OUTPUT trả về 1 row → insert thành công
                row = cursor.fetchone()
                if row is not None:
                    inserted += 1

            except pyodbc.IntegrityError:
                continue
            except pyodbc.Error as exc:
                logger.debug(f"Insert DanhGia row lỗi: {exc}")
                continue

        conn.commit()
        logger.debug(
            f"bulk_insert_danh_gia | "
            f"Input={len(records)} | "
            f"Inserted={inserted}"
        )
        return inserted

    except pyodbc.Error as exc:
        conn.rollback()
        logger.error(f"bulk_insert_danh_gia lỗi: {exc}")
        return 0


# ── Bulk Insert LoaiPhong ────────────────────────────────────

def bulk_insert_loai_phong(
    conn: pyodbc.Connection,
    records: list[dict],
) -> dict[str, int]:
    if not records:
        return {}

    loai_phong_map: dict[str, int] = {}

    try:
        cursor = conn.cursor()

        for record in records:
            ten_loai = record.get("TenLoai", "").strip()
            ma_co_so = record.get("MaCoSo")

            if not ten_loai or not ma_co_so:
                continue

            cursor.execute(
                """
                MERGE LoaiPhong AS target
                USING (
                    SELECT ? AS TenLoai, ? AS MaCoSo,
                           ? AS GiaCoSo, ? AS SucChua, ? AS MoTa
                ) AS source
                ON (
                    target.TenLoai = source.TenLoai
                    AND target.MaCoSo = source.MaCoSo
                )
                WHEN NOT MATCHED THEN
                    INSERT (TenLoai, MaCoSo, GiaCoSo, SucChua, MoTa)
                    VALUES (source.TenLoai, source.MaCoSo,
                            source.GiaCoSo, source.SucChua, source.MoTa)
                WHEN MATCHED THEN
                    UPDATE SET
                        GiaCoSo = COALESCE(source.GiaCoSo, target.GiaCoSo),
                        SucChua = COALESCE(source.SucChua, target.SucChua);
                """,
                (
                    ten_loai,
                    ma_co_so,
                    record.get("Gia", 0.0),
                    record.get("SucChua", 0),
                    record.get("MoTa", ""),
                ),
            )
            cursor.execute(
                "SELECT MaLoai FROM LoaiPhong WHERE TenLoai = ? AND MaCoSo = ?",
                (ten_loai, ma_co_so),
            )
            row = cursor.fetchone()
            if row:
                key = f"{ma_co_so}_{ten_loai}"
                loai_phong_map[key] = row[0]

        conn.commit()
        logger.debug(
            f"bulk_insert_loai_phong | "
            f"Input={len(records)} | "
            f"Mapped={len(loai_phong_map)}"
        )
        return loai_phong_map

    except pyodbc.Error as exc:
        conn.rollback()
        logger.error(f"bulk_insert_loai_phong lỗi: {exc}")
        return {}


# ── Bulk Insert LichSuGia ────────────────────────────────────

def bulk_insert_lich_su_gia(
    conn: pyodbc.Connection,
    records: list[dict],
) -> int:
    if not records:
        return 0

    inserted = 0

    try:
        cursor = conn.cursor()

        for record in records:
            ma_loai = record.get("MaLoai")
            gia = record.get("Gia", 0.0)

            if not ma_loai or not gia:
                continue

            try:
                cursor.execute(
                    """
                    INSERT INTO LichSuGia (
                        MaLoaiPhong, Gia, DonViTien,
                        NgayBatDau, NgayKetThuc, NguonDuLieu
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ma_loai,
                        float(gia),
                        record.get("DonViTien", "VND"),
                        record.get("NgayBatDau"),
                        record.get("NgayKetThuc"),
                        record.get("NguonDuLieu", ""),
                    ),
                )
                if cursor.rowcount > 0:
                    inserted += 1

            except pyodbc.Error as exc:
                logger.debug(f"Insert LichSuGia row lỗi: {exc}")
                continue

        conn.commit()
        logger.debug(
            f"bulk_insert_lich_su_gia | "
            f"Input={len(records)} | "
            f"Inserted={inserted}"
        )
        return inserted

    except pyodbc.Error as exc:
        conn.rollback()
        logger.error(f"bulk_insert_lich_su_gia lỗi: {exc}")
        return 0


# ── Update NhanCamXuc ────────────────────────────────────────

def update_nhan_cam_xuc(
    conn: pyodbc.Connection,
    updates: list[tuple[str, int]],
) -> None:
    if not updates:
        return

    try:
        cursor = conn.cursor()
        cursor.executemany(
            """
            UPDATE DanhGia
            SET NhanCamXuc = ?
            WHERE MaDanhGia = ?
            """,
            updates,
        )
        conn.commit()
        logger.debug(f"update_nhan_cam_xuc | Updated={len(updates)}")

    except pyodbc.Error as exc:
        conn.rollback()
        logger.error(f"update_nhan_cam_xuc lỗi: {exc}")


# ── Stored Procedure ─────────────────────────────────────────

def chay_sp_cap_nhat_diem(conn: pyodbc.Connection) -> None:
    try:
        cursor = conn.cursor()
        cursor.execute("EXEC sp_CapNhat_DiemTrungBinh")
        conn.commit()
        logger.info("sp_CapNhat_DiemTrungBinh thực thi thành công")

    except pyodbc.Error as exc:
        conn.rollback()
        logger.error(f"sp_CapNhat_DiemTrungBinh lỗi: {exc}")


# ── Báo Cáo Phase ────────────────────────────────────────────

def lay_bao_cao_phase(conn: pyodbc.Connection) -> dict:
    report: dict = {
        "total_co_so":    0,
        "total_danh_gia": 0,
        "vn_count":       0,
        "intl_count":     0,
        "analyzed_count": 0,
        "sources":        {},
        "cam_xuc":        {},
        "top_tinh_thanh": [],
    }

    try:
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM CoSoLuuTru")
        row = cursor.fetchone()
        report["total_co_so"] = row[0] if row else 0

        cursor.execute("SELECT COUNT(*) FROM DanhGia")
        row = cursor.fetchone()
        report["total_danh_gia"] = row[0] if row else 0

        cursor.execute(
            """
            SELECT
                SUM(CASE WHEN NgonNgu = 'vi' THEN 1 ELSE 0 END) AS VN,
                SUM(CASE WHEN NgonNgu != 'vi' THEN 1 ELSE 0 END) AS QT
            FROM DanhGia
            WHERE NoiDungBinhLuan IS NOT NULL
            """
        )
        row = cursor.fetchone()
        if row:
            report["vn_count"] = row[0] or 0
            report["intl_count"] = row[1] or 0

        cursor.execute(
            "SELECT COUNT(*) FROM DanhGia WHERE NhanCamXuc IS NOT NULL"
        )
        row = cursor.fetchone()
        report["analyzed_count"] = row[0] if row else 0

        cursor.execute(
            """
            SELECT NguonDuLieu, COUNT(*) AS SoLuong
            FROM DanhGia
            GROUP BY NguonDuLieu
            ORDER BY SoLuong DESC
            """
        )
        rows = cursor.fetchall()
        for row in rows:
            if row[0]:
                report["sources"][row[0]] = row[1]

        cursor.execute(
            """
            SELECT NhanCamXuc, COUNT(*) AS SoLuong
            FROM DanhGia
            WHERE NhanCamXuc IS NOT NULL
            GROUP BY NhanCamXuc
            ORDER BY SoLuong DESC
            """
        )
        rows = cursor.fetchall()
        for row in rows:
            if row[0]:
                report["cam_xuc"][row[0]] = row[1]

        cursor.execute(
            """
            SELECT TOP 10
                k.TinhThanh,
                k.VungMien,
                COUNT(d.MaDanhGia) AS TongDanhGia,
                AVG(CAST(d.SoDiem AS FLOAT)) AS DiemTB
            FROM KhuVuc k
            LEFT JOIN CoSoLuuTru c ON k.MaKhuVuc = c.MaKhuVuc
            LEFT JOIN DanhGia d ON c.MaCoSo = d.MaCoSo
            GROUP BY k.TinhThanh, k.VungMien
            HAVING COUNT(d.MaDanhGia) > 0
            ORDER BY TongDanhGia DESC
            """
        )
        rows = cursor.fetchall()
        for row in rows:
            report["top_tinh_thanh"].append({
                "tinh_thanh":    row[0],
                "vung_mien":     row[1],
                "tong_danh_gia": row[2],
                "diem_tb":       round(row[3], 2) if row[3] else 0.0,
            })

        logger.info(
            f"lay_bao_cao_phase | "
            f"CoSo={report['total_co_so']:,} | "
            f"DanhGia={report['total_danh_gia']:,} | "
            f"VN={report['vn_count']:,} | "
            f"QT={report['intl_count']:,} | "
            f"Analyzed={report['analyzed_count']:,}"
        )
        return report

    except pyodbc.Error as exc:
        logger.error(f"lay_bao_cao_phase lỗi: {exc}")
        return report


def chay_sp_cap_nhat_diem_co_so(
    conn: pyodbc.Connection,
    ma_co_so: int,
) -> None:
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE CoSoLuuTru
            SET DiemTrungBinh = (
                SELECT AVG(CAST(SoDiem AS FLOAT))
                FROM DanhGia
                WHERE MaCoSo = ?
                    AND SoDiem > 0
            )
            WHERE MaCoSo = ?
            """,
            (ma_co_so, ma_co_so),
        )
        conn.commit()

    except pyodbc.Error as exc:
        conn.rollback()
        logger.debug(
            f"chay_sp_cap_nhat_diem_co_so lỗi | "
            f"MaCoSo={ma_co_so} | Error={exc}"
        )