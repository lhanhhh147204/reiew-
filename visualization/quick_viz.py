"""
visualization/quick_viz.py
===========================
Tạo biểu đồ nhanh từ dữ liệu DB cho báo cáo.

Functions
---------
ve_bieu_do_cam_xuc(conn) -> str
    Vẽ biểu đồ phân bố cảm xúc theo nguồn.
ve_bieu_do_xu_huong(conn) -> str
    Vẽ biểu đồ xu hướng đánh giá theo tháng.
ve_bieu_do_khu_vuc(conn) -> str
    Vẽ biểu đồ top khu vực theo số đánh giá.
ve_bieu_do_ngon_ngu(conn) -> str
    Vẽ biểu đồ phân bố ngôn ngữ.
tao_tat_ca_bieu_do(conn) -> list[str]
    Tạo tất cả biểu đồ, trả về list đường dẫn.

Notes
-----
- Dùng matplotlib + seaborn
- Output: visualization/output/*.png
- DPI: 150, figsize tùy biểu đồ
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pyodbc
from loguru import logger

# Lazy import matplotlib để tránh lỗi khi không có display
try:
    import matplotlib
    matplotlib.use("Agg")  # Non-interactive backend
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
    import seaborn as sns
    import pandas as pd
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False
    logger.warning(
        "matplotlib/seaborn chưa cài — bỏ qua visualization. "
        "Cài: pip install matplotlib seaborn pandas"
    )

# Output directory
OUTPUT_DIR = Path("visualization/output")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Style
if MATPLOTLIB_AVAILABLE:
    sns.set_theme(style="whitegrid", palette="husl")
    plt.rcParams.update({
        "font.family":      "DejaVu Sans",
        "font.size":        11,
        "axes.titlesize":   14,
        "axes.titleweight": "bold",
        "figure.dpi":       150,
    })


# ── Biểu đồ 1: Cảm xúc theo nguồn ──────────────────────────

def ve_bieu_do_cam_xuc(conn: pyodbc.Connection) -> Optional[str]:
    """
    Vẽ biểu đồ phân bố cảm xúc theo nguồn dữ liệu.

    Parameters
    ----------
    conn : pyodbc.Connection
        SQL Server connection.

    Returns
    -------
    str or None
        Đường dẫn file PNG, None nếu thất bại.
    """
    if not MATPLOTLIB_AVAILABLE:
        return None

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                NguonDuLieu,
                NhanCamXuc,
                COUNT(*) AS SoLuong
            FROM DanhGia
            WHERE NhanCamXuc IS NOT NULL
                AND NguonDuLieu IS NOT NULL
            GROUP BY NguonDuLieu, NhanCamXuc
            ORDER BY NguonDuLieu, NhanCamXuc
            """
        )
        rows = cursor.fetchall()

        if not rows:
            logger.warning("ve_bieu_do_cam_xuc: Không có dữ liệu")
            return None

        df = pd.DataFrame(
            rows,
            columns=["NguonDuLieu", "NhanCamXuc", "SoLuong"]
        )

        # Pivot table
        pivot = df.pivot_table(
            index="NguonDuLieu",
            columns="NhanCamXuc",
            values="SoLuong",
            fill_value=0,
        )

        # Vẽ biểu đồ
        fig, ax = plt.subplots(figsize=(14, 7))

        colors = {
            "Tích cực": "#2ecc71",
            "Tiêu cực": "#e74c3c",
            "Trung lập": "#95a5a6",
        }

        bar_colors = [
            colors.get(col, "#3498db")
            for col in pivot.columns
        ]

        pivot.plot(
            kind="bar",
            ax=ax,
            color=bar_colors,
            edgecolor="white",
            linewidth=0.5,
            width=0.75,
        )

        ax.set_title(
            "Phân Bố Cảm Xúc Đánh Giá Theo Nguồn Dữ Liệu",
            pad=20,
        )
        ax.set_xlabel("Nguồn Dữ Liệu", labelpad=10)
        ax.set_ylabel("Số Lượng Đánh Giá", labelpad=10)
        ax.legend(
            title="Cảm Xúc",
            bbox_to_anchor=(1.01, 1),
            loc="upper left",
        )
        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"{int(x):,}")
        )
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()

        output_path = OUTPUT_DIR / "bieu_do_cam_xuc.png"
        plt.savefig(output_path, dpi=150, bbox_inches="tight")
        plt.close(fig)

        logger.info(f"Biểu đồ cảm xúc đã lưu | Path={output_path}")
        return str(output_path)

    except Exception as exc:
        logger.error(f"ve_bieu_do_cam_xuc lỗi: {exc}")
        return None


# ── Biểu đồ 2: Xu hướng theo tháng ─────────────────────────

def ve_bieu_do_xu_huong(conn: pyodbc.Connection) -> Optional[str]:
    """
    Vẽ biểu đồ xu hướng đánh giá theo tháng.

    Parameters
    ----------
    conn : pyodbc.Connection
        SQL Server connection.

    Returns
    -------
    str or None
        Đường dẫn file PNG.
    """
    if not MATPLOTLIB_AVAILABLE:
        return None

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                FORMAT(NgayDanhGia, 'yyyy-MM')  AS NamThang,
                COUNT(*)                         AS TongDanhGia,
                AVG(CAST(SoDiem AS FLOAT))       AS DiemTB,
                SUM(CASE WHEN NgonNgu = 'vi'
                    THEN 1 ELSE 0 END)           AS SoVN,
                SUM(CASE WHEN NgonNgu != 'vi'
                    THEN 1 ELSE 0 END)           AS SoQT
            FROM DanhGia
            WHERE NgayDanhGia IS NOT NULL
                AND NgayDanhGia >= DATEADD(YEAR, -2, GETDATE())
            GROUP BY FORMAT(NgayDanhGia, 'yyyy-MM')
            ORDER BY NamThang ASC
            """
        )
        rows = cursor.fetchall()

        if not rows:
            logger.warning("ve_bieu_do_xu_huong: Không có dữ liệu")
            return None

        df = pd.DataFrame(
            rows,
            columns=["NamThang", "TongDanhGia", "DiemTB", "SoVN", "SoQT"]
        )

        fig, axes = plt.subplots(2, 1, figsize=(16, 10))

        # ── Subplot 1: Số lượng đánh giá ─────────────────────
        ax1 = axes[0]
        ax1.fill_between(
            df["NamThang"],
            df["SoVN"],
            alpha=0.6,
            color="#3498db",
            label="Khách Việt Nam",
        )
        ax1.fill_between(
            df["NamThang"],
            df["SoQT"],
            alpha=0.6,
            color="#e67e22",
            label="Khách Quốc tế",
        )
        ax1.plot(
            df["NamThang"],
            df["TongDanhGia"],
            color="#2c3e50",
            linewidth=2,
            marker="o",
            markersize=4,
            label="Tổng",
        )
        ax1.set_title("Xu Hướng Số Lượng Đánh Giá Theo Tháng")
        ax1.set_ylabel("Số Lượng Đánh Giá")
        ax1.legend(loc="upper left")
        ax1.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"{int(x):,}")
        )

        # Chỉ hiển thị mỗi 3 tháng trên trục x
        tick_positions = range(0, len(df), 3)
        ax1.set_xticks(
            [df["NamThang"].iloc[i] for i in tick_positions
             if i < len(df)]
        )
        ax1.tick_params(axis="x", rotation=45)

        # ── Subplot 2: Điểm trung bình ────────────────────────
        ax2 = axes[1]
        ax2.plot(
            df["NamThang"],
            df["DiemTB"],
            color="#9b59b6",
            linewidth=2.5,
            marker="s",
            markersize=5,
        )
        ax2.fill_between(
            df["NamThang"],
            df["DiemTB"],
            alpha=0.2,
            color="#9b59b6",
        )
        ax2.axhline(
            y=df["DiemTB"].mean(),
            color="#e74c3c",
            linestyle="--",
            linewidth=1.5,
            label=f"TB = {df['DiemTB'].mean():.2f}",
        )
        ax2.set_title("Xu Hướng Điểm Trung Bình Theo Tháng")
        ax2.set_xlabel("Tháng")
        ax2.set_ylabel("Điểm Trung Bình (0-10)")
        ax2.set_ylim(0, 10)
        ax2.legend(loc="upper left")
        ax2.set_xticks(
            [df["NamThang"].iloc[i] for i in tick_positions
             if i < len(df)]
        )
        ax2.tick_params(axis="x", rotation=45)

        plt.suptitle(
            "Xu Hướng Đánh Giá Du Lịch Việt Nam",
            fontsize=16,
            fontweight="bold",
            y=1.02,
        )
        plt.tight_layout()

        output_path = OUTPUT_DIR / "bieu_do_xu_huong.png"
        plt.savefig(output_path, dpi=150, bbox_inches="tight")
        plt.close(fig)

        logger.info(f"Biểu đồ xu hướng đã lưu | Path={output_path}")
        return str(output_path)

    except Exception as exc:
        logger.error(f"ve_bieu_do_xu_huong lỗi: {exc}")
        return None


# ── Biểu đồ 3: Top khu vực ──────────────────────────────────

def ve_bieu_do_khu_vuc(conn: pyodbc.Connection) -> Optional[str]:
    """
    Vẽ biểu đồ top khu vực theo số đánh giá.

    Parameters
    ----------
    conn : pyodbc.Connection
        SQL Server connection.

    Returns
    -------
    str or None
        Đường dẫn file PNG.
    """
    if not MATPLOTLIB_AVAILABLE:
        return None

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 15
                k.TinhThanh,
                k.VungMien,
                COUNT(d.MaDanhGia)              AS TongDanhGia,
                AVG(CAST(d.SoDiem AS FLOAT))    AS DiemTB,
                SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                    THEN 1.0 ELSE 0 END)
                / NULLIF(COUNT(d.MaDanhGia), 0) * 100
                                                AS TiLeTichCuc
            FROM KhuVuc k
            LEFT JOIN CoSoLuuTru c  ON k.MaKhuVuc = c.MaKhuVuc
            LEFT JOIN DanhGia d     ON c.MaCoSo   = d.MaCoSo
            WHERE d.MaDanhGia IS NOT NULL
            GROUP BY k.TinhThanh, k.VungMien
            ORDER BY TongDanhGia DESC
            """
        )
        rows = cursor.fetchall()

        if not rows:
            logger.warning("ve_bieu_do_khu_vuc: Không có dữ liệu")
            return None

        df = pd.DataFrame(
            rows,
            columns=["TinhThanh", "VungMien", "TongDanhGia",
                     "DiemTB", "TiLeTichCuc"]
        )

        # Màu theo vùng miền
        vung_colors = {
            "Miền Bắc":  "#3498db",
            "Miền Trung": "#e67e22",
            "Miền Nam":  "#2ecc71",
        }
        bar_colors = [
            vung_colors.get(v, "#95a5a6")
            for v in df["VungMien"]
        ]

        fig, axes = plt.subplots(1, 2, figsize=(18, 8))

        # ── Subplot 1: Số lượng đánh giá ─────────────────────
        # ── Subplot 1: Số lượng đánh giá ─────────────────────
        ax1 = axes[0]
        bars = ax1.barh(
            df["TinhThanh"],
            df["TongDanhGia"],
            color=bar_colors,
            edgecolor="white",
            linewidth=0.5,
            height=0.7,
        )

        # Thêm value labels
        for bar, val in zip(bars, df["TongDanhGia"]):
            ax1.text(
                bar.get_width() + bar.get_width() * 0.01,
                bar.get_y() + bar.get_height() / 2,
                f"{int(val):,}",
                va="center",
                ha="left",
                fontsize=9,
            )

        ax1.set_title("Top 15 Tỉnh/Thành Theo Số Đánh Giá")
        ax1.set_xlabel("Số Lượng Đánh Giá")
        ax1.xaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"{int(x):,}")
        )
        ax1.invert_yaxis()

        # Legend vùng miền
        from matplotlib.patches import Patch
        legend_elements = [
            Patch(facecolor=color, label=vung)
            for vung, color in vung_colors.items()
        ]
        ax1.legend(
            handles=legend_elements,
            title="Vùng Miền",
            loc="lower right",
        )

        # ── Subplot 2: Điểm TB + Tỉ lệ tích cực ─────────────
        ax2 = axes[1]
        x = range(len(df))
        width = 0.35

        bars1 = ax2.bar(
            [i - width / 2 for i in x],
            df["DiemTB"],
            width=width,
            color="#9b59b6",
            alpha=0.85,
            label="Điểm TB (0-10)",
            edgecolor="white",
        )
        bars2 = ax2.bar(
            [i + width / 2 for i in x],
            df["TiLeTichCuc"],
            width=width,
            color="#2ecc71",
            alpha=0.85,
            label="Tỉ lệ Tích cực (%)",
            edgecolor="white",
        )

        # Value labels
        for bar in bars1:
            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.1,
                f"{bar.get_height():.1f}",
                ha="center",
                va="bottom",
                fontsize=8,
            )
        for bar in bars2:
            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.5,
                f"{bar.get_height():.0f}%",
                ha="center",
                va="bottom",
                fontsize=8,
            )

        ax2.set_title("Điểm TB và Tỉ Lệ Tích Cực Theo Tỉnh/Thành")
        ax2.set_xlabel("Tỉnh/Thành")
        ax2.set_ylabel("Giá Trị")
        ax2.set_xticks(list(x))
        ax2.set_xticklabels(
            df["TinhThanh"],
            rotation=45,
            ha="right",
            fontsize=9,
        )
        ax2.legend(loc="upper right")
        ax2.set_ylim(0, 110)

        plt.suptitle(
            "Phân Tích Đánh Giá Du Lịch Theo Khu Vực",
            fontsize=16,
            fontweight="bold",
            y=1.02,
        )
        plt.tight_layout()

        output_path = OUTPUT_DIR / "bieu_do_khu_vuc.png"
        plt.savefig(output_path, dpi=150, bbox_inches="tight")
        plt.close(fig)

        logger.info(f"Biểu đồ khu vực đã lưu | Path={output_path}")
        return str(output_path)

    except Exception as exc:
        logger.error(f"ve_bieu_do_khu_vuc lỗi: {exc}")
        return None


# ── Biểu đồ 4: Phân bố ngôn ngữ ────────────────────────────

def ve_bieu_do_ngon_ngu(conn: pyodbc.Connection) -> Optional[str]:
    """
    Vẽ biểu đồ phân bố ngôn ngữ đánh giá.

    Parameters
    ----------
    conn : pyodbc.Connection
        SQL Server connection.

    Returns
    -------
    str or None
        Đường dẫn file PNG.
    """
    if not MATPLOTLIB_AVAILABLE:
        return None

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                NgonNgu,
                COUNT(*)                        AS SoLuong,
                AVG(CAST(SoDiem AS FLOAT))      AS DiemTB
            FROM DanhGia
            WHERE NgonNgu IS NOT NULL
                AND NoiDungBinhLuan IS NOT NULL
            GROUP BY NgonNgu
            ORDER BY SoLuong DESC
            """
        )
        rows = cursor.fetchall()

        if not rows:
            logger.warning("ve_bieu_do_ngon_ngu: Không có dữ liệu")
            return None

        df = pd.DataFrame(
            rows,
            columns=["NgonNgu", "SoLuong", "DiemTB"]
        )

        # Map mã ngôn ngữ → tên đầy đủ
        lang_names = {
            "vi": "Tiếng Việt",
            "en": "Tiếng Anh",
            "zh": "Tiếng Trung",
            "ko": "Tiếng Hàn",
            "ja": "Tiếng Nhật",
            "fr": "Tiếng Pháp",
            "de": "Tiếng Đức",
            "ru": "Tiếng Nga",
        }
        df["TenNgonNgu"] = df["NgonNgu"].map(
            lambda x: lang_names.get(x, x.upper())
        )

        # Gộp ngôn ngữ ít (<1%) vào "Khác"
        total = df["SoLuong"].sum()
        df["PhanTram"] = df["SoLuong"] / total * 100
        main_df = df[df["PhanTram"] >= 1.0].copy()
        other_sum = df[df["PhanTram"] < 1.0]["SoLuong"].sum()

        if other_sum > 0:
            other_row = pd.DataFrame([{
                "NgonNgu":    "other",
                "SoLuong":    other_sum,
                "DiemTB":     df[df["PhanTram"] < 1.0]["DiemTB"].mean(),
                "TenNgonNgu": "Khác",
                "PhanTram":   other_sum / total * 100,
            }])
            main_df = pd.concat(
                [main_df, other_row],
                ignore_index=True,
            )

        fig, axes = plt.subplots(1, 2, figsize=(16, 7))

        # ── Subplot 1: Pie chart ──────────────────────────────
        ax1 = axes[0]
        colors_pie = sns.color_palette("husl", len(main_df))

        wedges, texts, autotexts = ax1.pie(
            main_df["SoLuong"],
            labels=main_df["TenNgonNgu"],
            autopct=lambda pct: f"{pct:.1f}%\n({int(pct/100*total):,})",
            colors=colors_pie,
            startangle=90,
            pctdistance=0.75,
            wedgeprops={"edgecolor": "white", "linewidth": 1.5},
        )

        for text in autotexts:
            text.set_fontsize(8)

        ax1.set_title(
            "Phân Bố Ngôn Ngữ Đánh Giá",
            pad=20,
        )

        # ── Subplot 2: Bar chart điểm TB theo ngôn ngữ ───────
        ax2 = axes[1]
        bar_colors_lang = sns.color_palette("husl", len(main_df))

        bars = ax2.bar(
            main_df["TenNgonNgu"],
            main_df["DiemTB"],
            color=bar_colors_lang,
            edgecolor="white",
            linewidth=0.5,
            width=0.6,
        )

        # Value labels
        for bar in bars:
            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.05,
                f"{bar.get_height():.2f}",
                ha="center",
                va="bottom",
                fontsize=9,
                fontweight="bold",
            )

        ax2.set_title("Điểm Trung Bình Theo Ngôn Ngữ")
        ax2.set_xlabel("Ngôn Ngữ")
        ax2.set_ylabel("Điểm Trung Bình (0-10)")
        ax2.set_ylim(0, 11)
        ax2.axhline(
            y=df["DiemTB"].mean(),
            color="#e74c3c",
            linestyle="--",
            linewidth=1.5,
            label=f"TB chung = {df['DiemTB'].mean():.2f}",
        )
        ax2.legend()
        plt.xticks(rotation=30, ha="right")

        plt.suptitle(
            "Phân Tích Ngôn Ngữ Đánh Giá Du Lịch",
            fontsize=16,
            fontweight="bold",
            y=1.02,
        )
        plt.tight_layout()

        output_path = OUTPUT_DIR / "bieu_do_ngon_ngu.png"
        plt.savefig(output_path, dpi=150, bbox_inches="tight")
        plt.close(fig)

        logger.info(f"Biểu đồ ngôn ngữ đã lưu | Path={output_path}")
        return str(output_path)

    except Exception as exc:
        logger.error(f"ve_bieu_do_ngon_ngu lỗi: {exc}")
        return None


# ── Tạo tất cả biểu đồ ──────────────────────────────────────

def tao_tat_ca_bieu_do(conn: pyodbc.Connection) -> list[str]:
    """
    Tạo tất cả biểu đồ và trả về list đường dẫn.

    Parameters
    ----------
    conn : pyodbc.Connection
        SQL Server connection.

    Returns
    -------
    list[str]
        Danh sách đường dẫn file PNG đã tạo.
    """
    if not MATPLOTLIB_AVAILABLE:
        logger.warning(
            "matplotlib không có sẵn — bỏ qua tạo biểu đồ"
        )
        return []

    logger.info("Bắt đầu tạo tất cả biểu đồ...")

    output_paths: list[str] = []

    # Biểu đồ 1: Cảm xúc
    path = ve_bieu_do_cam_xuc(conn)
    if path:
        output_paths.append(path)

    # Biểu đồ 2: Xu hướng
    path = ve_bieu_do_xu_huong(conn)
    if path:
        output_paths.append(path)

    # Biểu đồ 3: Khu vực
    path = ve_bieu_do_khu_vuc(conn)
    if path:
        output_paths.append(path)

    # Biểu đồ 4: Ngôn ngữ
    path = ve_bieu_do_ngon_ngu(conn)
    if path:
        output_paths.append(path)

    logger.success(
        f"Tạo biểu đồ hoàn thành | "
        f"Total={len(output_paths)} | "
        f"OutputDir={OUTPUT_DIR.absolute()}"
    )
    return output_paths