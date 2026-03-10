"""
gcs_tools.py - Google Cloud Storage helpers (upload, download, signed URLs).
"""
import datetime
from google.cloud import storage
from agentic_code.config import PROJECT_ID, GCS_BUCKET_NAME


def upload_blob(bucket_name: str, source_file: str, dest_blob: str):
    client = storage.Client(project=PROJECT_ID)
    bucket = client.bucket(bucket_name)
    bucket.blob(dest_blob).upload_from_filename(source_file)


def list_blobs(bucket_name: str, prefix: str = None):
    client = storage.Client(project=PROJECT_ID)
    return list(client.list_blobs(bucket_name, prefix=prefix))


def download_blob(bucket_name: str, source_blob: str, dest_file: str):
    client = storage.Client(project=PROJECT_ID)
    client.bucket(bucket_name).blob(source_blob).download_to_filename(dest_file)


def generate_signed_url(blob_name: str, expiration_minutes: int = 15) -> str:
    """Generate a v4 signed URL for a GCS document."""
    client = storage.Client(project=PROJECT_ID)
    bucket = client.bucket(GCS_BUCKET_NAME)
    blob = bucket.blob(blob_name)
    if not blob.exists():
        blob = bucket.blob(f"pdf/{blob_name}")
        if not blob.exists():
            blob = bucket.blob(f"pdf/japanese/{blob_name}")
    return blob.generate_signed_url(
        version="v4",
        expiration=datetime.timedelta(minutes=expiration_minutes),
        method="GET",
    )
