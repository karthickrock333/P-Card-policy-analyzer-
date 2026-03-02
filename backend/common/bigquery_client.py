"""
BigQuery user/manager lookup — country validation & role-based access
──────────────────────────────────────────────────────────────────────
Queries the BQ user/manager snapshots to resolve:
  • User details  (name, country, location, job_title, department)
  • Manager status (is_manager flag)
  • Manager details (name, country, location)
  • Direct-report countries (for scope-aware retrieval)

All results are cached in Redis for 24 hours to minimise BQ load.
"""
import os
import json
import logging
from dataclasses import dataclass

from google.cloud import bigquery
from google.oauth2 import service_account

from backend.common.config import (
    BQ_PROJECT_ID,
    BQ_USER_SNAPSHOT_TABLE,
    BQ_MANAGER_SNAPSHOT_TABLE,
    BQ_CREDENTIALS_PATH,
    BQ_LOCATION,
)
from backend.common.cache import cache

logger = logging.getLogger("BigQueryClient")


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class UserProfile:
    """Resolved user profile from BigQuery."""
    email: str
    name: str | None = None
    country: str | None = None
    location: str | None = None
    job_title: str | None = None
    department: str | None = None
    is_manager: bool = False
    direct_report_countries: list[str] | None = None


# ── BQ client factory ────────────────────────────────────────────────────────

def _get_bq_client() -> bigquery.Client | None:
    """Initialises a BigQuery client with explicit service-account credentials."""
    if not BQ_CREDENTIALS_PATH or not os.path.exists(BQ_CREDENTIALS_PATH):
        logger.error(f"BigQuery credentials file not found at: {BQ_CREDENTIALS_PATH}")
        return None
    try:
        with open(BQ_CREDENTIALS_PATH, "r") as f:
            cred_info = json.load(f)

        # Normalise private-key line endings (Windows fix)
        pk = cred_info.get("private_key", "")
        if "\\n" in pk:
            pk = pk.replace("\\n", "\n")
        cred_info["private_key"] = pk.strip()

        credentials = service_account.Credentials.from_service_account_info(cred_info)
        return bigquery.Client(
            credentials=credentials,
            project=cred_info.get("project_id", BQ_PROJECT_ID),
            location=BQ_LOCATION,
        )
    except Exception as exc:
        logger.error(f"Failed to initialise BigQuery client: {exc}")
        return None


# ── Manager check ─────────────────────────────────────────────────────────────

def check_is_manager(email: str) -> bool:
    """Returns True if the email exists in the manager snapshot table (cached 24 h)."""
    if not email:
        return False

    cache_key = f"is_manager:{email}"
    cached_val = cache.get(cache_key)
    if cached_val is not None:
        return bool(cached_val)

    logger.info(f"Checking manager status in BQ for {email}…")
    try:
        client = _get_bq_client()
        if not client:
            return False

        query = f"""
            SELECT COUNT(1) AS cnt
            FROM `{BQ_MANAGER_SNAPSHOT_TABLE}`
            WHERE LOWER(work_email) = LOWER(@email)
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("email", "STRING", email)
            ]
        )
        row = next(client.query(query, job_config=job_config).result())
        is_manager = row.cnt > 0
        cache.set(cache_key, int(is_manager), ttl=86400)
        return is_manager
    except Exception as exc:
        logger.error(f"Error checking manager status for {email}: {exc}")
        return False


# ── Manager details ──────────────────────────────────────────────────────────

def get_manager_details(email: str) -> dict | None:
    """Returns manager name/country/location from the manager snapshot table."""
    if not email:
        return None

    cache_key = f"manager_details:{email}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    logger.info(f"Querying manager table for {email}…")
    try:
        client = _get_bq_client()
        if not client:
            return None

        query = f"""
            SELECT *
            FROM `{BQ_MANAGER_SNAPSHOT_TABLE}`
            WHERE LOWER(work_email) = LOWER(@email)
            LIMIT 1
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("email", "STRING", email)
            ]
        )
        for row in client.query(query, job_config=job_config).result():
            rd = dict(row.items())
            # Manager table has first_name/last_name (no employee_name)
            # and NO country/location columns
            first = _pick(rd, "first_name") or ""
            last  = _pick(rd, "last_name") or ""
            full_name = f"{first} {last}".strip() or None
            details = {
                "name":     full_name,
                "country":  None,   # manager table has no country column
                "location": None,   # manager table has no location column
                "employee_id": _pick(rd, "employee_id"),
                "direct_reports": _pick(rd, "direct_reports"),
            }
            cache.set(cache_key, details, ttl=86400)
            return details
        return None
    except Exception as exc:
        logger.error(f"Error querying manager table for {email}: {exc}")
        return None


# ── User details ──────────────────────────────────────────────────────────────

def get_user_details(email: str) -> dict | None:
    """Returns user profile fields from the user snapshot table."""
    if not email:
        return None

    cache_key = f"user_details:{email}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    logger.info(f"Querying Worker Table for {email}…")
    try:
        client = _get_bq_client()
        if not client:
            return None

        query = f"""
            SELECT *
            FROM `{BQ_USER_SNAPSHOT_TABLE}`
            WHERE LOWER(EMAIL_ADDRESS) = LOWER(@email)
            LIMIT 1
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("email", "STRING", email)
            ]
        )
        for row in client.query(query, job_config=job_config).result():
            rd = dict(row.items())
            details = {
                "name":       _pick(rd, "EMPLOYEE_NAME", "worker_name", "name", "first_name"),
                "country":    _pick(rd, "EMPLOYING_COUNTRY", "country", "work_country"),
                "location":   _pick(rd, "WORK_LOCATION_NAME", "location", "work_location"),
                "job_title":  _pick(rd, "JOB_TITLE", "title"),
                "department": _pick(rd, "DEPARTMENT", "dept"),
            }
            cache.set(cache_key, details, ttl=86400)
            return details
        return None
    except Exception as exc:
        logger.error(f"Error querying worker table for {email}: {exc}")
        return None


# ── Manager country inference ─────────────────────────────────────────────────

def get_manager_country_from_reports(manager_email: str) -> dict | None:
    """Infer manager's country/location by looking up a reportee row in the user table.
    
    The user table has MANAGER_EMAIL, MANAGER_NAME on each employee row.
    We grab the first reportee row and read the manager's info + the most
    common country among all reportees as a proxy for the manager's country.
    """
    if not manager_email:
        return None

    cache_key = f"mgr_country_inferred:{manager_email}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    logger.info(f"Inferring manager country from reportee rows for {manager_email}…")
    try:
        client = _get_bq_client()
        if not client:
            return None

        # Get manager name + most common reportee country
        query = f"""
            SELECT
                MANAGER_NAME,
                EMPLOYING_COUNTRY,
                COUNT(*) AS cnt
            FROM `{BQ_USER_SNAPSHOT_TABLE}`
            WHERE LOWER(MANAGER_EMAIL) = LOWER(@email)
              AND EMPLOYING_COUNTRY IS NOT NULL
            GROUP BY MANAGER_NAME, EMPLOYING_COUNTRY
            ORDER BY cnt DESC
            LIMIT 1
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("email", "STRING", manager_email)
            ]
        )
        for row in client.query(query, job_config=job_config).result():
            result = {
                "manager_name": row.MANAGER_NAME,
                "country": row.EMPLOYING_COUNTRY,
            }
            cache.set(cache_key, result, ttl=86400)
            return result
        return None
    except Exception as exc:
        logger.error(f"Error inferring manager country for {manager_email}: {exc}")
        return None


# ── Direct-report countries ───────────────────────────────────────────────────

def get_direct_reports_countries(manager_email: str) -> list[str]:
    """Returns the unique employing countries of all employees reporting to this manager."""
    if not manager_email:
        return []

    cache_key = f"reports_countries:{manager_email}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    logger.info(f"Fetching direct-reports countries for {manager_email}…")
    try:
        client = _get_bq_client()
        if not client:
            return []

        query = f"""
            SELECT DISTINCT EMPLOYING_COUNTRY
            FROM `{BQ_USER_SNAPSHOT_TABLE}`
            WHERE LOWER(MANAGER_EMAIL) = LOWER(@email)
              AND EMPLOYING_COUNTRY IS NOT NULL
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("email", "STRING", manager_email)
            ]
        )
        countries = [
            row.EMPLOYING_COUNTRY
            for row in client.query(query, job_config=job_config).result()
        ]
        if countries:
            cache.set(cache_key, countries, ttl=86400)
        return countries
    except Exception as exc:
        logger.error(f"Error querying reports for {manager_email}: {exc}")
        return []


# ── Composite: resolve full user profile ──────────────────────────────────────

def resolve_user_profile(email: str) -> UserProfile:
    """
    One-call resolution: user details + manager check + report countries.
    Searches both user table AND manager table to build the full profile.
    Returns a UserProfile dataclass ready for the orchestrator.
    """
    profile = UserProfile(email=email)

    # Try user table first for personal details
    details = get_user_details(email)
    if details:
        profile.name       = details.get("name")
        profile.country    = details.get("country")
        profile.location   = details.get("location")
        profile.job_title  = details.get("job_title")
        profile.department = details.get("department")

    profile.is_manager = check_is_manager(email)

    # If user table didn't have details, fall back to manager table
    if profile.is_manager:
        if not profile.name or not profile.country:
            mgr_details = get_manager_details(email)
            if mgr_details:
                profile.name     = profile.name     or mgr_details.get("name")
                # manager table has no country — infer from reportee rows
                logger.info(f"Filled name from manager table: {profile.name}")

        # Infer manager's country from their reportee rows in user table
        if not profile.country:
            inferred = get_manager_country_from_reports(email)
            if inferred:
                profile.country = inferred.get("country")
                profile.name    = profile.name or inferred.get("manager_name")
                logger.info(f"Inferred manager country from reportees: {profile.country}")

        report_countries = get_direct_reports_countries(email)
        profile.direct_report_countries = report_countries

    logger.info(
        f"Resolved profile for {email}: country={profile.country}, "
        f"is_manager={profile.is_manager}, report_countries={profile.direct_report_countries}"
    )
    return profile


# ── Helpers ───────────────────────────────────────────────────────────────────

def _pick(row_dict: dict, *keys) -> str | None:
    """Case-insensitive column lookup — tries keys in order."""
    lower_map = {k.lower(): v for k, v in row_dict.items()}
    for key in keys:
        val = lower_map.get(key.lower())
        if val is not None:
            return val
    return None
