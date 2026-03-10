"""
bq_tools.py - BigQuery utility functions for user/manager lookup, role checks.
Used by access_control_agent and other agents needing org-hierarchy data.
"""
import os
import json
from google.cloud import bigquery
from google.oauth2 import service_account
from agentic_code.config import (
    PROJECT_ID, BQ_USER_SNAPSHOT_TABLE, BQ_MANAGER_SNAPSHOT_TABLE,
    BQ_GBLC_LIFECYCLE_TABLE, BQ_GBLC_JOB_MAP_TABLE, BQ_CREDENTIALS_PATH,
)
from agentic_code.tools.cache_tools import cache
import logging

logger = logging.getLogger("HD_SKYE_AGENT")


def get_bq_client():
    """Initializes a BigQuery client with robust credential handling."""
    if not os.path.exists(BQ_CREDENTIALS_PATH):
        logger.error(f"BigQuery credentials file not found at: {BQ_CREDENTIALS_PATH}")
        return None
    try:
        with open(BQ_CREDENTIALS_PATH, "r") as f:
            cred_info = json.load(f)
        if "private_key" in cred_info:
            pk = cred_info["private_key"]
            if "\\n" in pk:
                pk = pk.replace("\\n", "\n")
            cred_info["private_key"] = pk.strip()
        credentials = service_account.Credentials.from_service_account_info(cred_info)
        return bigquery.Client(credentials=credentials, project=cred_info.get("project_id"))
    except Exception as e:
        logger.error(f"Failed to initialize BigQuery client: {e}")
        return None


def get_user_roles(email: str) -> dict:
    """Check Manager, VP, and Executive status across multiple BQ tables."""
    if not email:
        return {"is_manager": False, "is_vp": False, "is_executive": False}
    cache_key = f"user_roles_v4:{email}"
    cached_roles = cache.get(cache_key)
    if cached_roles:
        return cached_roles

    ldap_prefix = email.split("@")[0] if "@" in email else email
    try:
        client = get_bq_client()
        if not client:
            return {"is_manager": False, "is_vp": False, "is_executive": False}
        query = f"""
            SELECT
                (SELECT COUNT(1) FROM `{BQ_MANAGER_SNAPSHOT_TABLE}` WHERE LOWER(work_email) = LOWER(@email)) as in_manager_table,
                (SELECT COUNT(1) FROM `{BQ_USER_SNAPSHOT_TABLE}` WHERE LOWER(MANAGER_EMAIL) = LOWER(@email) OR LOWER(MANAGER_EMAIL) LIKE CONCAT(LOWER(@ldap_prefix), '@%')) as has_reports,
                (SELECT COUNT(1) FROM `{BQ_USER_SNAPSHOT_TABLE}` WHERE (LOWER(EMAIL_ADDRESS) = LOWER(@email) OR LOWER(LDAP_ID) = LOWER(@ldap_prefix)) AND (LOWER(JOB_TITLE) LIKE 'vice%' OR LOWER(JOB_TITLE) LIKE 'vp%')) as has_vp_title,
                (SELECT COUNT(1) FROM `{BQ_USER_SNAPSHOT_TABLE}` WHERE (LOWER(EMAIL_ADDRESS) = LOWER(@email) OR LOWER(LDAP_ID) = LOWER(@ldap_prefix)) AND (JOB_LEVEL LIKE 'E2%' OR JOB_LEVEL LIKE 'E3%' OR JOB_LEVEL LIKE 'E4%')) as is_hds_executive,
                (SELECT COUNT(1) FROM `{BQ_GBLC_LIFECYCLE_TABLE}` a JOIN `{BQ_GBLC_JOB_MAP_TABLE}` b ON a.grade = b.grade WHERE (LOWER(a.`LDAP ID`) = LOWER(@email) OR LOWER(a.`LDAP ID`) = LOWER(@ldap_prefix)) AND b.level IN ('E1','E2','E3','E4','E5')) as is_gblc_executive
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("email", "STRING", email),
                bigquery.ScalarQueryParameter("ldap_prefix", "STRING", ldap_prefix),
            ]
        )
        row = next(client.query(query, job_config=job_config).result())
        roles = {
            "is_manager": (row.in_manager_table > 0 or row.has_reports > 0),
            "is_vp": (row.has_vp_title > 0),
            "is_executive": (row.is_hds_executive > 0 or row.is_gblc_executive > 0),
        }
        cache.set(cache_key, roles, ttl=86400)
        return roles
    except Exception as e:
        logger.error(f"Error checking user roles for {email}: {e}")
        return {"is_manager": False, "is_vp": False, "is_executive": False}


def check_is_manager(email: str) -> bool:
    return get_user_roles(email).get("is_manager", False)


def get_user_details_from_bq(email: str) -> dict | None:
    """Queries BigQuery worker snapshot for user details."""
    if not email:
        return None
    cache_key = f"user_details:{email}"
    cached = cache.get(cache_key)
    if cached:
        return cached
    try:
        client = get_bq_client()
        if not client:
            return None
        query = f"SELECT * FROM `{BQ_USER_SNAPSHOT_TABLE}` WHERE LOWER(EMAIL_ADDRESS) = LOWER(@email) LIMIT 1"
        jc = bigquery.QueryJobConfig(query_parameters=[bigquery.ScalarQueryParameter("email", "STRING", email)])
        for row in client.query(query, job_config=jc).result():
            rd = dict(row.items())

            def gv(keys):
                for k in keys:
                    if k in rd:
                        return rd[k]
                    for rk in rd:
                        if rk.lower() == k.lower():
                            return rd[rk]
                return None

            details = {
                "name": gv(["EMPLOYEE_NAME", "worker_name", "name", "first_name"]),
                "country": gv(["EMPLOYING_COUNTRY", "country", "work_country"]),
                "location": gv(["WORK_LOCATION_NAME", "location", "work_location"]),
                "job_title": gv(["JOB_TITLE", "title"]),
                "department": gv(["DEPARTMENT", "dept"]),
            }
            cache.set(cache_key, details, ttl=86400)
            return details
        return None
    except Exception as e:
        logger.error(f"Error querying worker table for {email}: {e}")
        return None


def get_manager_details_from_bq(email: str) -> dict | None:
    if not email:
        return None
    cache_key = f"manager_details:{email}"
    cached = cache.get(cache_key)
    if cached:
        return cached
    try:
        client = get_bq_client()
        if not client:
            return None
        query = f"SELECT * FROM `{BQ_MANAGER_SNAPSHOT_TABLE}` WHERE LOWER(work_email) = LOWER(@email) LIMIT 1"
        jc = bigquery.QueryJobConfig(query_parameters=[bigquery.ScalarQueryParameter("email", "STRING", email)])
        for row in client.query(query, job_config=jc).result():
            rd = dict(row.items())

            def gv(keys):
                for k in keys:
                    if k in rd:
                        return rd[k]
                    for rk in rd:
                        if rk.lower() == k.lower():
                            return rd[rk]
                return None

            details = {
                "name": gv(["employee_name", "worker_name", "first_name"]),
                "country": gv(["employing_country", "country", "work_country"]),
                "location": gv(["work_location_name", "location", "work_location"]),
            }
            cache.set(cache_key, details, ttl=86400)
            return details
        return None
    except Exception as e:
        logger.error(f"Error querying manager table for {email}: {e}")
        return None


def get_direct_reports_countries(manager_email: str) -> list:
    if not manager_email:
        return []
    cache_key = f"reports_countries:{manager_email}"
    cached = cache.get(cache_key)
    if cached:
        return cached
    try:
        client = get_bq_client()
        if not client:
            return []
        query = f"SELECT DISTINCT EMPLOYING_COUNTRY FROM `{BQ_USER_SNAPSHOT_TABLE}` WHERE LOWER(MANAGER_EMAIL) = LOWER(@email) AND EMPLOYING_COUNTRY IS NOT NULL"
        jc = bigquery.QueryJobConfig(query_parameters=[bigquery.ScalarQueryParameter("email", "STRING", manager_email)])
        countries = [row.EMPLOYING_COUNTRY for row in client.query(query, job_config=jc).result()]
        if countries:
            cache.set(cache_key, countries, ttl=86400)
        return countries
    except Exception as e:
        logger.error(f"Error querying reports for {manager_email}: {e}")
        return []


def get_reportees_for_user(email: str, is_vp: bool = False) -> list:
    """Returns flat list of reportees for a manager/VP with 1-2 level traversal."""
    if not email:
        return []
    cache_key = f"reportees_list_v2:{email}:{is_vp}"
    cached = cache.get(cache_key)
    if cached:
        return cached
    try:
        client = get_bq_client()
        if not client:
            return []

        def _fetch(mgr_email):
            q = f"""
                SELECT * FROM `{BQ_USER_SNAPSHOT_TABLE}`
                WHERE LOWER(MANAGER_EMAIL) = LOWER(@mgr_email)
                   OR LOWER(MANAGER_EMAIL) LIKE CONCAT(LOWER(SPLIT(@mgr_email,'@')[OFFSET(0)]), '@%')
            """
            jc = bigquery.QueryJobConfig(query_parameters=[bigquery.ScalarQueryParameter("mgr_email", "STRING", mgr_email)])

            def gv(rd, keys):
                for k in keys:
                    if k in rd:
                        return rd[k]
                    for rk in rd:
                        if rk.lower() == k.lower():
                            return rd[rk]
                return ""

            results = []
            for row in client.query(q, job_config=jc).result():
                rd = dict(row.items())
                results.append({
                    "name": gv(rd, ["EMPLOYEE_NAME", "PREFFERED_NAME", "PREFERRED_NAME", "WORKER_NAME"]) or "",
                    "email": gv(rd, ["EMAIL_ADDRESS", "WORK_EMAIL"]) or "",
                    "country": gv(rd, ["EMPLOYING_COUNTRY", "country"]) or "",
                    "location": gv(rd, ["WORK_LOCATION_NAME", "location"]) or "",
                    "ldap_id": gv(rd, ["LDAP_ID", "ldap_id"]) or "",
                    "manager_email": gv(rd, ["MANAGER_EMAIL"]) or "",
                })
            return results

        reportees = []
        if is_vp:
            mid_managers = _fetch(email)
            seen = set()
            for mgr in mid_managers:
                me = mgr.get("email")
                if me and me not in seen:
                    seen.add(me)
                    reportees.extend(_fetch(me))
            reportees.extend(mid_managers)
        else:
            reportees = _fetch(email)

        seen = set()
        unique = []
        for r in reportees:
            key = r.get("email", "").lower() or r.get("name", "").lower()
            if key and key not in seen:
                seen.add(key)
                unique.append(r)

        if unique:
            cache.set(cache_key, unique, ttl=3600)
        return unique
    except Exception as e:
        logger.error(f"Error fetching reportees for {email}: {e}")
        return []


def find_employee_in_reportees(reportees: list, name_query: str) -> list:
    """Search reportees by name or LDAP ID (partial, case-insensitive)."""
    if not reportees or not name_query:
        return []
    q = name_query.strip().lower()
    if q.startswith("ldap:"):
        ldap_id = q[5:].strip()
        return [r for r in reportees if ldap_id and ldap_id in r.get("ldap_id", "").lower()]
    return [r for r in reportees if q in r.get("name", "").lower()]
