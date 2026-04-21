"""
utils/minio_client.py
======================
MinIO client utilities cho Travel Crawler v5.0.

Functions
---------
lay_minio_client() -> Minio
    Tạo MinIO client từ config.
upload_json_len_minio(client, data, object_name) -> str
    Upload JSON data lên MinIO, trả về object URL.
kiem_tra_bucket(client, bucket_name) -> None
    Kiểm tra và tạo bucket nếu chưa tồn tại.
tai_json_tu_minio(client, object_name) -> dict
    Tải JSON từ MinIO về.

Notes
-----
- Bucket: settings.MINIO_BUCKET
- Tất cả objects lưu dạng JSON UTF-8
- Retry 3 lần khi upload thất bại
"""

from __future__ import annotations

import io
import json
import time
from typing import Any, Optional

from loguru import logger
from minio import Minio
from minio.error import S3Error

from config import settings


# ── Client Factory ───────────────────────────────────────────

def lay_minio_client() -> Minio:
    """
    Tạo MinIO client từ config settings.

    Returns
    -------
    Minio
        MinIO client đã sẵn sàng.

    Raises
    ------
    Exception
        Nếu không kết nối được MinIO.
    """
    try:
        client = Minio(
            endpoint=settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_SECURE,
        )

        # Kiểm tra kết nối bằng cách list buckets
        client.list_buckets()

        logger.info(
            f"MinIO kết nối thành công | "
            f"Endpoint={settings.MINIO_ENDPOINT} | "
            f"Secure={settings.MINIO_SECURE}"
        )
        return client

    except Exception as exc:
        logger.error(f"MinIO kết nối thất bại: {exc}")
        raise


# ── Bucket Management ────────────────────────────────────────

def kiem_tra_bucket(
    client: Minio,
    bucket_name: Optional[str] = None,
) -> None:
    """
    Kiểm tra và tạo bucket nếu chưa tồn tại.

    Parameters
    ----------
    client : Minio
        MinIO client.
    bucket_name : str, optional
        Tên bucket. Dùng settings.MINIO_BUCKET nếu None.

    Returns
    -------
    None
    """
    bucket = bucket_name or settings.MINIO_BUCKET

    try:
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
            logger.info(f"Bucket tạo mới | Bucket={bucket}")
        else:
            logger.debug(f"Bucket đã tồn tại | Bucket={bucket}")

    except S3Error as exc:
        logger.error(f"kiem_tra_bucket lỗi | Bucket={bucket} | Error={exc}")
        raise


# ── Upload ───────────────────────────────────────────────────

def upload_json_len_minio(
    client: Minio,
    data: Any,
    object_name: str,
    bucket_name: Optional[str] = None,
) -> str:
    """
    Upload JSON data lên MinIO.

    Parameters
    ----------
    client : Minio
        MinIO client.
    data : Any
        Data cần upload (sẽ serialize thành JSON).
    object_name : str
        Tên object trong MinIO (path).
    bucket_name : str, optional
        Tên bucket. Dùng settings.MINIO_BUCKET nếu None.

    Returns
    -------
    str
        Object URL dạng 'minio://{bucket}/{object_name}'.

    Raises
    ------
    S3Error
        Nếu upload thất bại sau 3 lần retry.
    """
    bucket = bucket_name or settings.MINIO_BUCKET

    # Đảm bảo bucket tồn tại
    kiem_tra_bucket(client, bucket)

    # Serialize JSON
    try:
        json_bytes = json.dumps(
            data,
            ensure_ascii=False,
            indent=None,
            default=str,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        logger.error(f"JSON serialize lỗi: {exc}")
        raise

    json_stream = io.BytesIO(json_bytes)
    content_length = len(json_bytes)

    # Upload với retry
    max_retries = 3
    for attempt in range(max_retries):
        try:
            json_stream.seek(0)
            client.put_object(
                bucket_name=bucket,
                object_name=object_name,
                data=json_stream,
                length=content_length,
                content_type="application/json; charset=utf-8",
            )

            object_url = f"minio://{bucket}/{object_name}"
            logger.debug(
                f"MinIO upload thành công | "
                f"Object={object_name} | "
                f"Size={content_length / 1024:.1f}KB"
            )
            return object_url

        except S3Error as exc:
            logger.warning(
                f"MinIO upload thất bại | "
                f"Attempt={attempt + 1}/{max_retries} | "
                f"Object={object_name} | "
                f"Error={exc}"
            )
            if attempt < max_retries - 1:
                time.sleep(1.0 * (attempt + 1))
            else:
                raise


# ── Download ─────────────────────────────────────────────────

def tai_json_tu_minio(
    client: Minio,
    object_name: str,
    bucket_name: Optional[str] = None,
) -> Optional[dict]:
    """
    Tải JSON từ MinIO về.

    Parameters
    ----------
    client : Minio
        MinIO client.
    object_name : str
        Tên object trong MinIO.
    bucket_name : str, optional
        Tên bucket. Dùng settings.MINIO_BUCKET nếu None.

    Returns
    -------
    dict or None
        JSON data đã parse, None nếu không tìm thấy.
    """
    bucket = bucket_name or settings.MINIO_BUCKET

    try:
        response = client.get_object(
            bucket_name=bucket,
            object_name=object_name,
        )
        raw_data = response.read()
        response.close()
        response.release_conn()

        data = json.loads(raw_data.decode("utf-8"))
        logger.debug(
            f"MinIO download thành công | "
            f"Object={object_name} | "
            f"Size={len(raw_data) / 1024:.1f}KB"
        )
        return data

    except S3Error as exc:
        if exc.code == "NoSuchKey":
            logger.debug(f"MinIO object không tồn tại | Object={object_name}")
        else:
            logger.error(f"MinIO download lỗi | Object={object_name} | Error={exc}")
        return None

    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.error(f"JSON parse lỗi | Object={object_name} | Error={exc}")
        return None


# ── List Objects ─────────────────────────────────────────────

def liet_ke_objects(
    client: Minio,
    prefix: str = "",
    bucket_name: Optional[str] = None,
) -> list[str]:
    """
    Liệt kê tất cả objects trong bucket theo prefix.

    Parameters
    ----------
    client : Minio
        MinIO client.
    prefix : str
        Prefix để filter objects.
    bucket_name : str, optional
        Tên bucket.

    Returns
    -------
    list[str]
        Danh sách object names.
    """
    bucket = bucket_name or settings.MINIO_BUCKET

    try:
        objects = client.list_objects(
            bucket_name=bucket,
            prefix=prefix,
            recursive=True,
        )
        names = [obj.object_name for obj in objects]
        logger.debug(
            f"MinIO list objects | "
            f"Bucket={bucket} | "
            f"Prefix={prefix} | "
            f"Count={len(names)}"
        )
        return names

    except S3Error as exc:
        logger.error(f"MinIO list objects lỗi: {exc}")
        return []


# ── Delete Object ────────────────────────────────────────────

def xoa_object(
    client: Minio,
    object_name: str,
    bucket_name: Optional[str] = None,
) -> bool:
    """
    Xóa 1 object khỏi MinIO.

    Parameters
    ----------
    client : Minio
        MinIO client.
    object_name : str
        Tên object cần xóa.
    bucket_name : str, optional
        Tên bucket.

    Returns
    -------
    bool
        True nếu xóa thành công, False nếu thất bại.
    """
    bucket = bucket_name or settings.MINIO_BUCKET

    try:
        client.remove_object(
            bucket_name=bucket,
            object_name=object_name,
        )
        logger.debug(f"MinIO xóa object | Object={object_name}")
        return True

    except S3Error as exc:
        logger.error(f"MinIO xóa object lỗi | Object={object_name} | Error={exc}")
        return False