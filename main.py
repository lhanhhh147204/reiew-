"""
main.py
========
Entry point chính cho Travel Crawler v5.0.

Usage
-----
# Chạy 1 nguồn
python main.py --source traveloka --pages 30

# Chạy tất cả nguồn
python main.py --all --pages 20

# Chỉ phân tích LLM
python main.py --analyze-only

# Báo cáo + Visualization
python main.py --report --viz

# Đầy đủ options
python main.py --source booking --pages 15 \\
    --vn-limit 2000 --intl-limit 3000 \\
    --date-from 2023-01-01 --date-to 2024-12-31 \\
    --llm-provider gemini --batch-size 500 \\
    --concurrency 2 --skip-llm
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger

from config import settings
from utils.logger import setup_logger


# ── Argument Parser ──────────────────────────────────────────

def build_arg_parser() -> argparse.ArgumentParser:
    """
    Xây dựng argument parser cho CLI.

    Returns
    -------
    argparse.ArgumentParser
        Parser đã cấu hình đầy đủ.
    """
    parser = argparse.ArgumentParser(
        prog="travel_crawler",
        description="Travel Crawler v5.0 — Thu thập đánh giá du lịch VN",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py --source traveloka --pages 30
  python main.py --all --pages 20 --skip-llm
  python main.py --analyze-only --llm-provider openai
  python main.py --report --viz
  python main.py --source booking --pages 15 --vn-limit 2000 --intl-limit 3000
        """,
    )

    # ── Nguồn dữ liệu ────────────────────────────────────────
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument(
        "--source",
        type=str,
        metavar="SOURCE_NAME",
        help=(
            "Tên nguồn cần crawl. "
            "VD: traveloka, booking, agoda, foody, ..."
        ),
    )
    source_group.add_argument(
        "--all",
        action="store_true",
        default=False,
        help="Crawl tất cả nguồn theo thứ tự Phase 0→3",
    )
    source_group.add_argument(
        "--phase",
        type=int,
        choices=[0, 1, 2, 3],
        metavar="PHASE",
        help="Crawl tất cả nguồn trong 1 phase cụ thể (0-3)",
    )

    # ── Crawl settings ───────────────────────────────────────
    parser.add_argument(
        "--pages",
        type=int,
        default=20,
        metavar="N",
        help="Số trang crawl mỗi nguồn (default: 20)",
    )
    parser.add_argument(
        "--vn-limit",
        type=int,
        default=settings.VN_REVIEW_LIMIT,
        metavar="N",
        help=f"Giới hạn records tiếng Việt (default: {settings.VN_REVIEW_LIMIT:,})",
    )
    parser.add_argument(
        "--intl-limit",
        type=int,
        default=settings.INTL_REVIEW_LIMIT,
        metavar="N",
        help=f"Giới hạn records quốc tế (default: {settings.INTL_REVIEW_LIMIT:,})",
    )
    parser.add_argument(
        "--date-from",
        type=str,
        default=None,
        metavar="YYYY-MM-DD",
        help="Ngày bắt đầu filter đánh giá",
    )
    parser.add_argument(
        "--date-to",
        type=str,
        default=None,
        metavar="YYYY-MM-DD",
        help="Ngày kết thúc filter đánh giá",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=settings.BATCH_SIZE,
        metavar="N",
        help=f"Batch size insert DB (default: {settings.BATCH_SIZE})",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=2,
        metavar="N",
        help="Số luồng crawl song song (default: 2)",
    )

    # ── LLM settings ─────────────────────────────────────────
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        default=False,
        help="Bỏ qua phân tích LLM (chỉ crawl + insert)",
    )
    parser.add_argument(
        "--analyze-only",
        action="store_true",
        default=False,
        help="Chỉ chạy phân tích LLM (không crawl)",
    )
    parser.add_argument(
        "--llm-provider",
        type=str,
        choices=["gemini", "openai"],
        default="gemini",
        help="LLM provider (default: gemini)",
    )
    parser.add_argument(
        "--llm-batch",
        type=int,
        default=20,
        metavar="N",
        help="Số records mỗi lần gọi LLM (default: 20)",
    )

    # ── Output settings ──────────────────────────────────────
    parser.add_argument(
        "--report",
        action="store_true",
        default=False,
        help="In báo cáo tổng hợp sau khi chạy",
    )
    parser.add_argument(
        "--viz",
        action="store_true",
        default=False,
        help="Tạo biểu đồ visualization",
    )

    # ── Debug settings ───────────────────────────────────────
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Chạy thử không insert DB",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        default=False,
        help="Verbose logging (DEBUG level)",
    )

    return parser


# ── Phase Source Map ─────────────────────────────────────────

PHASE_SOURCES: dict[int, list[str]] = {
    0: ["travel_com_vn"],
    1: ["traveloka", "mytour", "ivivu", "vntrip", "gotadi", "chudu24"],
    2: [
        "vietnambooking", "dulichvietnam", "tourde",
        "foody", "diadiem", "saigontourist", "vietnamtourism",
    ],
    3: [
        "agoda", "booking", "klook",
        "cungcau", "review_ivivu", "tripadvisor",
    ],
}

ALL_SOURCES: list[str] = (
    PHASE_SOURCES[0]
    + PHASE_SOURCES[1]
    + PHASE_SOURCES[2]
    + PHASE_SOURCES[3]
)


# ── Main Runner ──────────────────────────────────────────────

async def chay_mot_nguon(
    source_name: str,
    args: argparse.Namespace,
    conn,
    minio_client,
    bloom_filter,
    language_counter,
    khu_vuc_cache: dict,
    checkpoint_set: set,
    proxy_monitor,
) -> dict:
    """
    Chạy crawl + extract cho 1 nguồn.

    Parameters
    ----------
    source_name : str
        Tên nguồn cần crawl.
    args : argparse.Namespace
        CLI arguments.
    conn : pyodbc.Connection
        SQL Server connection.
    minio_client : Minio
        MinIO client.
    bloom_filter : BloomFilter
        BloomFilter dedup.
    language_counter : LanguageCounter
        Language counter.
    khu_vuc_cache : dict
        KhuVuc cache.
    checkpoint_set : set
        Checkpoint URLs đã crawl.
    proxy_monitor : ProxyMonitor
        Proxy monitor.

    Returns
    -------
    dict
        Stats của nguồn này.
    """
    from adapters.adapter_registry import load_adapter
    from MODULE_1_CRAWL_URL.crawl_url import thu_thap_du_lieu
    from MODULE_2_EXTRACT_DATA.extract_data import xu_ly_batch

    stats = {
        "source":         source_name,
        "total_crawled":  0,
        "total_inserted": 0,
        "start_time":     datetime.now().isoformat(),
        "end_time":       None,
        "error":          None,
    }

    try:
        # Load adapter
        adapter = load_adapter(source_name)
        if not adapter:
            logger.error(f"Không load được adapter: {source_name}")
            stats["error"] = f"Adapter not found: {source_name}"
            return stats

        logger.info(
            f"{'='*60}\n"
            f"Bắt đầu crawl | Source={source_name} | "
            f"Pages={args.pages} | "
            f"VN={args.vn_limit:,} | QT={args.intl_limit:,}"
        )

        # Module 1: Thu thập dữ liệu
        records = await thu_thap_du_lieu(
            adapter=adapter,
            so_trang=args.pages,
            checkpoint_set=checkpoint_set,
            date_from=args.date_from,
            date_to=args.date_to,
            proxy_monitor=proxy_monitor,
        )

        stats["total_crawled"] = len(records)
        logger.info(
            f"Module 1 xong | "
            f"Source={source_name} | "
            f"Records={len(records):,}"
        )

        if not records or args.dry_run:
            if args.dry_run:
                logger.info("Dry-run mode — bỏ qua insert DB")
            return stats

        # Module 2: Xử lý theo batch
        batch_size = args.batch_size
        total_inserted = 0

        for i in range(0, len(records), batch_size):
            batch = records[i: i + batch_size]
            batch_num = i // batch_size + 1
            total_batches = (len(records) + batch_size - 1) // batch_size

            logger.info(
                f"Xử lý batch {batch_num}/{total_batches} | "
                f"Source={source_name} | "
                f"Size={len(batch)}"
            )

            batch_stats = await xu_ly_batch(
                records=batch,
                conn=conn,
                minio_client=minio_client,
                bloom_filter=bloom_filter,
                language_counter=language_counter,
                khu_vuc_cache=khu_vuc_cache,
                date_from=args.date_from,
                date_to=args.date_to,
            )

            if batch_stats:
                total_inserted += batch_stats.get("danh_gia_inserted", 0)

            # Kiểm tra limit
            if language_counter.is_complete():
                logger.info(
                    f"Language counter đạt limit | "
                    f"Dừng crawl {source_name}"
                )
                break

        stats["total_inserted"] = total_inserted
        logger.success(
            f"Source hoàn thành | "
            f"Source={source_name} | "
            f"Crawled={stats['total_crawled']:,} | "
            f"Inserted={total_inserted:,}"
        )

    except Exception as exc:
        logger.error(
            f"chay_mot_nguon lỗi | "
            f"Source={source_name} | "
            f"Error={exc}"
        )
        stats["error"] = str(exc)

    finally:
        stats["end_time"] = datetime.now().isoformat()

    return stats


async def main_async(args: argparse.Namespace) -> None:
    """
    Main async function.

    Parameters
    ----------
    args : argparse.Namespace
        CLI arguments đã parse.
    """
    start_time = time.time()

    # ── Setup ─────────────────────────────────────────────────
    from utils.db import (
        build_khu_vuc_cache,
        chay_sp_cap_nhat_diem,
        khoi_tao_ket_noi_sql,
        lay_bao_cao_phase,
    )
    from utils.dedup import load_bloom_filter, save_bloom_filter
    from utils.minio_client import kiem_tra_bucket, lay_minio_client
    from utils.proxy_manager import ProxyMonitor
    from utils.url_counter import LanguageCounter
    from MODULE_1_CRAWL_URL.crawl_url import doc_checkpoint

    logger.info(
        f"\n{'='*60}\n"
        f"Travel Crawler v5.0 khởi động\n"
        f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"{'='*60}"
    )

    # Kết nối DB
    conn = khoi_tao_ket_noi_sql()

    # MinIO client
    minio_client = lay_minio_client()
    kiem_tra_bucket(minio_client)

    # BloomFilter
    bloom_filter = load_bloom_filter()

    # Language counter
    language_counter = LanguageCounter(
        vn_limit=args.vn_limit,
        intl_limit=args.intl_limit,
    )

    # KhuVuc cache
    khu_vuc_cache = build_khu_vuc_cache(conn)

    # Checkpoint
    checkpoint_set = doc_checkpoint(settings.CHECKPOINT_FILE)

    # Proxy monitor
    # Khởi tạo proxy monitor từ danh sách đã nạp trong settings
    proxy_monitor = None
    if settings.ROTATING_PROXIES:
        proxy_monitor = ProxyMonitor(
            proxies=settings.ROTATING_PROXIES,
            ban_threshold=settings.PROXY_BAN_THRESHOLD if hasattr(settings, 'PROXY_BAN_THRESHOLD') else 5
        )
        logger.info(f"Kích hoạt ProxyMonitor với {len(settings.ROTATING_PROXIES)} proxies")

    # ── Analyze only mode ─────────────────────────────────────
    if args.analyze_only:
        logger.info("Chế độ: Chỉ phân tích LLM")
        from MODULE_3_ANALYSIS.analysis import chay_phan_tich
        await chay_phan_tich(
            conn=conn,
            batch_size=args.llm_batch,
            llm_provider=args.llm_provider,
        )
        _in_bao_cao(conn, args, time.time() - start_time)
        conn.close()
        return

    # ── Xác định nguồn cần crawl ──────────────────────────────
    sources_to_crawl: list[str] = []

    if args.source:
        sources_to_crawl = [args.source]
    elif args.phase is not None:
        sources_to_crawl = PHASE_SOURCES.get(args.phase, [])
        logger.info(
            f"Phase {args.phase} | "
            f"Sources={sources_to_crawl}"
        )
    elif args.all:
        sources_to_crawl = ALL_SOURCES
        logger.info(
            f"Crawl tất cả | "
            f"Total={len(sources_to_crawl)} nguồn"
        )
    else:
        logger.error(
            "Phải chỉ định --source, --phase, --all, "
            "hoặc --analyze-only"
        )
        return

    if not sources_to_crawl:
        logger.error("Không có nguồn nào để crawl")
        return

    # ── Crawl từng nguồn ─────────────────────────────────────
    all_stats: list[dict] = []

    for idx, source_name in enumerate(sources_to_crawl, 1):
        logger.info(
            f"\n{'─'*60}\n"
            f"[{idx}/{len(sources_to_crawl)}] "
            f"Crawling: {source_name}\n"
            f"{'─'*60}"
        )

        # Kiểm tra limit trước khi crawl
        if language_counter.is_complete():
            logger.info(
                "Language counter đã đạt limit — "
                "dừng crawl tất cả nguồn"
            )
            break

        source_stats = await chay_mot_nguon(
            source_name=source_name,
            args=args,
            conn=conn,
            minio_client=minio_client,
            bloom_filter=bloom_filter,
            language_counter=language_counter,
            khu_vuc_cache=khu_vuc_cache,
            checkpoint_set=checkpoint_set,
            proxy_monitor=proxy_monitor,
        )
        all_stats.append(source_stats)

        # Log tiến độ language counter
        language_counter.log_progress()

        # Lưu BloomFilter sau mỗi nguồn
        save_bloom_filter(bloom_filter)

        # Delay giữa các nguồn
        if idx < len(sources_to_crawl):
            delay = 10.0
            logger.info(f"Nghỉ {delay}s trước nguồn tiếp theo...")
            await asyncio.sleep(delay)

    # ── Cập nhật điểm trung bình ─────────────────────────────
    logger.info("Cập nhật DiemTrungBinh...")
    chay_sp_cap_nhat_diem(conn)

    # ── Module 3: Phân tích LLM ──────────────────────────────
    if not args.skip_llm:
        logger.info(
            f"\n{'='*60}\n"
            f"Module 3: Phân tích cảm xúc LLM\n"
            f"Provider={args.llm_provider}\n"
            f"{'='*60}"
        )
        from MODULE_3_ANALYSIS.analysis import chay_phan_tich
        llm_stats = await chay_phan_tich(
            conn=conn,
            batch_size=args.llm_batch,
            llm_provider=args.llm_provider,
        )
        logger.info(
            f"LLM hoàn thành | "
            f"Analyzed={llm_stats['total_analyzed']:,} | "
            f"Tích cực={llm_stats['tich_cuc']:,} | "
            f"Tiêu cực={llm_stats['tieu_cuc']:,} | "
            f"Trung lập={llm_stats['trung_lap']:,}"
        )
    else:
        logger.info("Bỏ qua phân tích LLM (--skip-llm)")

    # ── Lưu BloomFilter lần cuối ─────────────────────────────
    save_bloom_filter(bloom_filter)

    # ── Báo cáo + Visualization ───────────────────────────────
    elapsed = time.time() - start_time
    _in_bao_cao(conn, args, elapsed, all_stats)

    if args.viz:
        logger.info("Tạo biểu đồ visualization...")
        from visualization.quick_viz import tao_tat_ca_bieu_do
        viz_paths = tao_tat_ca_bieu_do(conn)
        logger.success(
            f"Biểu đồ đã tạo | "
            f"Count={len(viz_paths)} | "
            f"Paths={viz_paths}"
        )

    # ── Đóng kết nối ─────────────────────────────────────────
    conn.close()
    logger.success(
        f"\n{'='*60}\n"
        f"Travel Crawler v5.0 hoàn thành!\n"
        f"Thời gian: {elapsed/60:.1f} phút\n"
        f"{'='*60}"
    )


# ── Báo cáo ──────────────────────────────────────────────────

def _in_bao_cao(
    conn,
    args: argparse.Namespace,
    elapsed: float,
    all_stats: Optional[list[dict]] = None,
) -> None:
    """
    In báo cáo tổng hợp.

    Parameters
    ----------
    conn : pyodbc.Connection
        SQL Server connection.
    args : argparse.Namespace
        CLI arguments.
    elapsed : float
        Thời gian chạy (giây).
    all_stats : list[dict], optional
        Stats từng nguồn.
    """
    from utils.db import lay_bao_cao_phase

    if not args.report and not args.analyze_only:
        return

    report = lay_bao_cao_phase(conn)

    print(f"\n{'='*70}")
    print(f"  TRAVEL CRAWLER v5.0 — BÁO CÁO TỔNG HỢP")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*70}")

    print(f"\n📊 TỔNG QUAN:")
    print(f"  • Tổng cơ sở lưu trú : {report['total_co_so']:>10,}")
    print(f"  • Tổng đánh giá       : {report['total_danh_gia']:>10,}")
    print(f"  • Đánh giá VN         : {report['vn_count']:>10,}")
    print(f"  • Đánh giá Quốc tế    : {report['intl_count']:>10,}")
    print(f"  • Đã phân tích LLM    : {report['analyzed_count']:>10,}")
    print(f"  • Thời gian chạy      : {elapsed/60:>9.1f} phút")

    if report["sources"]:
        print(f"\n📡 THEO NGUỒN DỮ LIỆU:")
        for source, count in sorted(
            report["sources"].items(),
            key=lambda x: x[1],
            reverse=True,
        ):
            bar_len = int(count / max(report["sources"].values()) * 30)
            bar = "█" * bar_len
            print(f"  {source:<20} {count:>8,}  {bar}")

    if report["cam_xuc"]:
        print(f"\n💭 PHÂN TÍCH CẢM XÚC:")
        total_cx = sum(report["cam_xuc"].values())
        for label, count in report["cam_xuc"].items():
            pct = count / total_cx * 100 if total_cx > 0 else 0
            emoji = {
                "Tích cực": "😊",
                "Tiêu cực": "😞",
                "Trung lập": "😐",
            }.get(label, "❓")
            print(
                f"  {emoji} {label:<12} "
                f"{count:>8,}  ({pct:.1f}%)"
            )

    if report["top_tinh_thanh"]:
        print(f"\n🗺️  TOP TỈNH/THÀNH:")
        for i, item in enumerate(report["top_tinh_thanh"][:10], 1):
            print(
                f"  {i:>2}. {item['tinh_thanh']:<20} "
                f"{item['tong_danh_gia']:>8,} đánh giá  "
                f"⭐ {item['diem_tb']:.2f}"
            )

    if all_stats:
        print(f"\n📋 THEO NGUỒN (PHIÊN NÀY):")
        for stat in all_stats:
            status = "✅" if not stat.get("error") else "❌"
            print(
                f"  {status} {stat['source']:<25} "
                f"Crawled={stat['total_crawled']:>6,} | "
                f"Inserted={stat['total_inserted']:>6,}"
            )

    print(f"\n{'='*70}\n")


# ── Entry Point ──────────────────────────────────────────────

def main() -> None:
    """Entry point chính."""
    # Setup logger
    setup_logger()

    # Parse arguments
    parser = build_arg_parser()
    args = parser.parse_args()

    # Verbose mode
    if args.verbose:
        logger.remove()
        logger.add(sys.stdout, level="DEBUG", colorize=True)

    # Validate arguments
    if not any([
        args.source,
        args.all,
        args.phase is not None,
        args.analyze_only,
        args.report,
        args.viz,
    ]):
        parser.print_help()
        sys.exit(1)

    # Report/Viz only mode
    if (args.report or args.viz) and not any([
        args.source, args.all,
        args.phase is not None,
        args.analyze_only,
    ]):
        logger.info("Chế độ: Chỉ báo cáo/visualization")
        from utils.db import khoi_tao_ket_noi_sql
        conn = khoi_tao_ket_noi_sql()
        import time
        _in_bao_cao(conn, args, 0.0)
        if args.viz:
            from visualization.quick_viz import tao_tat_ca_bieu_do
            tao_tat_ca_bieu_do(conn)
        conn.close()
        return

    # Chạy main async
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        logger.warning("\nDừng bởi người dùng (Ctrl+C)")
        sys.exit(0)
    except Exception as exc:
        logger.critical(f"Lỗi nghiêm trọng: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()