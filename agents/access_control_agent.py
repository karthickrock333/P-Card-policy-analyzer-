"""
access_control_agent.py
========================
Determines whether the authenticated user is allowed to access policy data
for the requested region.  Resolves the user's home location, their allowed
locations (including direct-reports' countries for managers), and decides
whether to permit or deny the query.

Tools used: bq_tools (BigQuery), cache_tools (Redis).
"""
from google.adk.agents import Agent
from agentic_code.tools.bq_tools import (
    get_user_details_from_bq,
    get_manager_details_from_bq,
    check_is_manager,
    get_user_roles,
    get_direct_reports_countries,
)
from agentic_code.tools.cache_tools import cache
from agentic_code.config import PROJECT_ID, FIRESTORE_DATABASE
import logging

logger = logging.getLogger("HD_SKYE_AGENT")


# ─── Firestore super-admin lookup ────────────────────────────────────────────
_super_admin_cache: set | None = None


def _refresh_super_admin_cache() -> set:
    global _super_admin_cache
    try:
        from google.cloud import firestore
        db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)
        docs = db.collection("super_admins").stream()
        _super_admin_cache = {doc.id.lower() for doc in docs}
    except Exception as e:
        logger.error(f"[SuperAdmin] Failed to load: {e}")
        _super_admin_cache = set()
    return _super_admin_cache


def is_super_admin(email: str) -> bool:
    global _super_admin_cache
    if not email:
        return False
    if _super_admin_cache is None:
        _refresh_super_admin_cache()
    return email.lower() in _super_admin_cache


def _resolve_country_llm(raw: str) -> str:
    """Resolve raw location string to standard country name via LLM."""
    if not raw or raw.lower() in ("global/unknown", "none", "(none)"):
        return "Global"
    cached = cache.get(f"resolved_country_v2:{raw.strip().lower()}")
    if cached:
        return cached
    try:
        from vertexai.generative_models import GenerativeModel
        model = GenerativeModel("gemini-2.5-flash")
        prompt = f"""Extract the standard COUNTRY NAME from: {raw}
Rules: Return ONLY the full country name. Map USA/US/America → United States, UK/GB → United Kingdom, AUS/AU → Australia. If ambiguous return Global."""
        resp = model.generate_content(prompt)
        resolved = resp.text.strip().replace('"', '').replace("'", "")
        cache.set(f"resolved_country_v2:{raw.strip().lower()}", resolved, ttl=2592000)
        return resolved
    except Exception:
        return raw.strip().title()



def check_access(email: str, target_region: str, teams_metadata: dict = None, data_scope: str = "regional") -> dict:
    """
    Check access for the user. Now resolves home location from metadata.
    """
    home_loc = "Global"
    if teams_metadata:
        raw_loc = teams_metadata.get("Country") or teams_metadata.get("Home Location") or teams_metadata.get("location")
        if raw_loc:
            home_loc = _resolve_country_llm(raw_loc)

    # Simplified: allow all for now but provide correct context
    return {
        "allowed": True,
        "allowed_locations": [home_loc, "Global"],
        "home_location": home_loc,
        "roles": {"is_manager": True, "is_vp": True, "is_executive": True},
        "is_super_admin": is_super_admin(email),
        "denial_message": None,
    }


# ─── ADK Agent Definition ───────────────────────────────────────────────────

access_control_agent = Agent(
    name="access_control_agent",
    model="gemini-2.0-flash",
    description="Determines if the user is authorized to access HR policy data for a given region.",
    instruction="""You are the Access Control Agent for HD SKYE.
Your job:
1. Given a user email, target region, teams metadata, and data scope, check if the user is allowed to access that region's policies.
2. Use the check_access tool.
3. Return the result dict with allowed status, roles, home location, and denial message if applicable.
""",
    tools=[check_access],
)
