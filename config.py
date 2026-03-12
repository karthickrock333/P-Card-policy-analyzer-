"""
config.py - Centralized configuration for the HD SKYE Agentic System.
Loads environment variables and provides constants used across all agents.
"""
import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# ─── Google Cloud ────────────────────────────────────────────────────────────
PROJECT_ID = os.getenv("PROJECT_ID")
REGION = os.getenv("REGION", "us-central1")
GCS_BUCKET_NAME = os.getenv("HD_SKYE_GCS_BUCKET_NAME", os.getenv("GCS_BUCKET_NAME"))
INDEX_ID = os.getenv("HD_SKYE_INDEX_ID", os.getenv("INDEX_ID"))
INDEX_ENDPOINT_ID = os.getenv("HD_SKYE_INDEX_ENDPOINT_ID", os.getenv("INDEX_ENDPOINT_ID"))
DEPLOYED_INDEX_ID = os.getenv("HD_SKYE_DEPLOYED_INDEX_ID", os.getenv("DEPLOYED_INDEX_ID", "rag_hr_deployed_index"))
BQ_CREDENTIALS_PATH = os.getenv("BQ_CREDENTIALS_PATH", os.path.join(BASE_DIR, "auth2.json"))
GCS_PREFIX = os.getenv("HD_SKYE_DOCUMENTS_PREFIX", "pdf/")

# ─── Firestore ───────────────────────────────────────────────────────────────
FIRESTORE_COLLECTION = os.getenv("HD_SKYE_FIRESTORE_COLLECTION", os.getenv("FIRESTORE_COLLECTION", "hr_policy_chunks"))
FIRESTORE_DATABASE = os.getenv("HD_SKYE_FIRESTORE_DB", "(default)")

# ─── BigQuery Tables ─────────────────────────────────────────────────────────
BQ_USER_SNAPSHOT_TABLE = os.getenv("BQ_USER_SNAPSHOT_TABLE",
    "hd-onedata-uat.hd1d_consumption_hds_hr.hr_worker_snapshot_ds_hyperion_feed_hds_erp_vw")
BQ_MANAGER_SNAPSHOT_TABLE = os.getenv("BQ_MANAGER_SNAPSHOT_TABLE",
    "hd-onedata-uat.hd1d_consumption_hds_hr.hr_worker_snapshot_manager_okta_hds_erp_vw")
BQ_GBLC_LIFECYCLE_TABLE = os.getenv("BQ_GBLC_LIFECYCLE_TABLE",
    "hd-onedata-uat.hd1d_consumption_gblc_hr.hr_worker_lifecycle_assignment_gblc_erp_vw")
BQ_GBLC_JOB_MAP_TABLE = os.getenv("BQ_GBLC_JOB_MAP_TABLE",
    "hd-onedata-uat.hd1d_mdm.hr_hinext_gblc_job_family_map")

# ─── Document AI ─────────────────────────────────────────────────────────────
DOCUMENT_AI_OCR_ID = os.getenv("DOCUMENT_AI_OCR_ID")
DOCUMENT_AI_FORM_PARSER_ID = os.getenv("DOCUMENT_AI_FORM_PARSER_ID")
DOCUMENT_AI_LOCATION = os.getenv("DOCUMENT_AI_LOCATION", "us")

# ─── Redis ───────────────────────────────────────────────────────────────────
REDIS_HOST = os.getenv("REDIS_HOST", "10.180.68.37")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")

# ─── Application ─────────────────────────────────────────────────────────────
TENANT = os.getenv("TENANT", "hd-skye")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-2.5-flash")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-004")

# ─── Super Admin Collection ──────────────────────────────────────────────────
SUPER_ADMIN_COLLECTION = "super_admins"

if not PROJECT_ID:
    raise ValueError("PROJECT_ID not set in .env")
