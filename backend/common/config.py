"""
Shared configuration — loaded once at startup from .env
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from repo root
_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_ROOT / ".env", override=True)

# ── GCP ───────────────────────────────────────────────────────────────────────
PROJECT_ID: str = os.environ["PROJECT_ID"]
REGION: str = os.getenv("REGION", "us-central1")
TENANT: str = os.getenv("TENANT", "default").lower()
GOOGLE_APPLICATION_CREDENTIALS: str = os.getenv(
    "GOOGLE_APPLICATION_CREDENTIALS", str(_ROOT / "auth.json")
)

# ── Vertex AI Index ───────────────────────────────────────────────────────────
if TENANT == "hd-skye":
    INDEX_ID              = os.getenv("HD_SKYE_INDEX_ID")
    INDEX_ENDPOINT_ID     = os.getenv("HD_SKYE_INDEX_ENDPOINT_ID")
    DEPLOYED_INDEX_ID     = os.getenv("HD_SKYE_DEPLOYED_INDEX_ID", "hd_skye_deployed")
    FIRESTORE_DATABASE    = os.getenv("HD_SKYE_FIRESTORE_DB", "hd-skye-db")
    FIRESTORE_COLLECTION  = os.getenv("HD_SKYE_FIRESTORE_COLLECTION", "hd-skye-chunks")
    GCS_BUCKET_NAME       = os.getenv("HD_SKYE_GCS_BUCKET_NAME", "hd-skye-rag-us-central1")
    HD_SKYE_DOCUMENTS_PREFIX = os.getenv("HD_SKYE_DOCUMENTS_PREFIX", "hd-skye-2.0/Documents/")
else:
    INDEX_ID              = os.getenv("INDEX_ID")
    INDEX_ENDPOINT_ID     = os.getenv("INDEX_ENDPOINT_ID")
    DEPLOYED_INDEX_ID     = os.getenv("DEPLOYED_INDEX_ID", "rag_hr_deployed_index")
    FIRESTORE_DATABASE    = "(default)"
    FIRESTORE_COLLECTION  = os.getenv("FIRESTORE_COLLECTION", "hr_policy_chunks")
    GCS_BUCKET_NAME       = os.getenv("GCS_BUCKET_NAME", "")
    HD_SKYE_DOCUMENTS_PREFIX = "pdf/"

# ── Document AI ───────────────────────────────────────────────────────────────
DOCUMENT_AI_OCR_ID       = os.getenv("DOCUMENT_AI_OCR_ID")
DOCUMENT_AI_FORM_PARSER_ID = os.getenv("DOCUMENT_AI_FORM_PARSER_ID")
DOCUMENT_AI_LOCATION     = os.getenv("DOCUMENT_AI_LOCATION", "us")

# ── Redis ─────────────────────────────────────────────────────────────────────
REDIS_HOST     = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT     = int(os.getenv("REDIS_PORT", 6379))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")
# ── BigQuery (User / Manager snapshots) ───────────────────────────────────
BQ_PROJECT_ID             = os.getenv("BIGQUERY_PROJECT_ID", PROJECT_ID).strip('"')
BQ_CREDENTIALS_PATH       = os.getenv("BIGQUERY_APPLICATION_CREDENTIALS", str(_ROOT / "auth.json"))
BQ_LOCATION               = os.getenv("BQ_LOCATION", "us-central1")
BQ_USER_SNAPSHOT_TABLE    = os.getenv("BQ_USER_SNAPSHOT_TABLE", f"{BQ_PROJECT_ID}.hd1d_consumption_hds_hr.hr_worker_snapshot_ds_hyperion_feed_hds_erp_vw").strip('"')
BQ_MANAGER_SNAPSHOT_TABLE = os.getenv("BQ_MANAGER_SNAPSHOT_TABLE", f"{BQ_PROJECT_ID}.hd1d_consumption_hds_hr.hr_worker_snapshot_manager_okta_hds_erp_vw").strip('"')
# ── Model Armor ───────────────────────────────────────────────────────────────
MODEL_ARMOR_TEMPLATE = os.getenv(
    "MODEL_ARMOR_TEMPLATE",
    f"projects/{PROJECT_ID}/locations/{REGION}/templates/intake-armor"
)
MODEL_ARMOR_ENABLED = os.getenv("MODEL_ARMOR_ENABLED", "true").lower() == "true"

# ── Gemini ────────────────────────────────────────────────────────────────────
GEMINI_MODEL = "gemini-2.0-flash"
EMBEDDING_MODEL = "text-embedding-004"
