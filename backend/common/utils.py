"""
Shared utilities: logging, timing decorator, GCS helpers.
"""
import os
import time
import datetime
import functools
import logging

from google.cloud import storage
from backend.common.config import PROJECT_ID, GCS_BUCKET_NAME, TENANT, HD_SKYE_DOCUMENTS_PREFIX

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("SKYE-Agent")


# ── Timing decorator ──────────────────────────────────────────────────────────
def time_logger(func):
    """Logs the wall-clock execution time of any decorated callable."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        t0 = time.time()
        result = func(*args, **kwargs)
        logger.info(f"{func.__name__} completed in {time.time() - t0:.4f}s")
        return result
    return wrapper


# ── GCS helpers ───────────────────────────────────────────────────────────────
def upload_blob(bucket_name: str, source_file_name: str, destination_blob_name: str) -> None:
    client = storage.Client(project=PROJECT_ID)
    bucket = client.bucket(bucket_name)
    bucket.blob(destination_blob_name).upload_from_filename(source_file_name)
    logger.info(f"Uploaded {source_file_name} → gs://{bucket_name}/{destination_blob_name}")


def list_blobs(bucket_name: str, prefix: str | None = None):
    client = storage.Client(project=PROJECT_ID)
    return list(client.list_blobs(bucket_name, prefix=prefix))


def download_blob(bucket_name: str, source_blob_name: str, destination_file_name: str) -> None:
    client = storage.Client(project=PROJECT_ID)
    bucket = client.bucket(bucket_name)
    bucket.blob(source_blob_name).download_to_filename(destination_file_name)
    logger.info(f"Downloaded gs://{bucket_name}/{source_blob_name} → {destination_file_name}")


def generate_signed_url(blob_name: str, expiration_minutes: int = 15) -> str:
    """Generates a v4 signed URL for a document in GCS (tenant-aware)."""
    client = storage.Client(project=PROJECT_ID)

    if TENANT == "hd-skye":
        from backend.common.config import GCS_BUCKET_NAME as bucket_name
        document_prefix = HD_SKYE_DOCUMENTS_PREFIX
    else:
        bucket_name = GCS_BUCKET_NAME
        document_prefix = "pdf/"

    bucket = client.bucket(bucket_name)
    potential_paths = [blob_name, f"{document_prefix}{blob_name}"]
    if TENANT != "hd-skye":
        potential_paths.append(f"pdf/japanese/{blob_name}")

    blob = None
    for path in potential_paths:
        test_blob = bucket.blob(path)
        if test_blob.exists():
            blob = test_blob
            break
    if not blob:
        blob = bucket.blob(potential_paths[0])

    return blob.generate_signed_url(
        version="v4",
        expiration=datetime.timedelta(minutes=expiration_minutes),
        method="GET",
    )
