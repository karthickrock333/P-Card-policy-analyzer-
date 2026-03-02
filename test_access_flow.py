"""
Access Control Flow Test — Country Eligibility Enforcement
──────────────────────────────────────────────────────────
Simulates real scenarios to verify the access control agent
correctly enforces location-based and role-based access.

Scenarios tested:
  1. Employee queries own country         → ALLOWED
  2. Employee queries other country       → DENIED, restricted to own
  3. Manager queries reportee country     → ALLOWED
  4. Manager queries unauthorized country → DENIED, restricted to own
  5. No query country mentioned           → uses resolved country (no enforcement)
  6. Anonymous user (no email)            → DENIED for specific country
  7. Employee with country alias (UK→GB)  → ALLOWED
  8. BQ fails, Teams country fallback     → uses Teams country
  9. Timezone fallback                    → works
 10. Timezone user queries wrong country  → DENIED
 11. No country data at all (employee)   → DENIED (restricted to Global)
 12. No country data at all (manager)    → DENIED (restricted to Global)

Usage:
    python test_access_flow.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("PROJECT_ID", "test-project")
os.environ.setdefault("REGION", "us-central1")
os.environ.setdefault("TENANT", "hd-skye")
os.environ.setdefault("MODEL_ARMOR_ENABLED", "false")

from unittest.mock import patch, MagicMock

# Mock GCP modules before importing our code
for mod in ["google.cloud.aiplatform", "google.cloud.firestore", "google.cloud.storage",
            "google.cloud.translate_v2", "google.cloud.discoveryengine_v1",
            "google.cloud.documentai", "google.cloud.logging",
            "google.cloud.bigquery", "google.oauth2.service_account",
            "vertexai", "vertexai.generative_models", "vertexai.language_models"]:
    if mod not in sys.modules:
        sys.modules[mod] = MagicMock()

from backend.common.bigquery_client import UserProfile
from backend.agents.access_control_agent import AccessControlAgent


agent = AccessControlAgent()

# ── Test scenarios ────────────────────────────────────────────────────────────

SCENARIOS = [
    # --- Employees ---
    {
        "name": "Employee queries own country (India)",
        "email": "priya@hitachidigital.com",
        "profile": UserProfile(email="priya@hitachidigital.com", country="IN", is_manager=False),
        "query_region": "India",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "India",
    },
    {
        "name": "Employee queries OTHER country (India user → Japan) → DENIED",
        "email": "priya@hitachidigital.com",
        "profile": UserProfile(email="priya@hitachidigital.com", country="IN", is_manager=False),
        "query_region": "Japan",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": False,
        "expect_region": "IN",
    },
    {
        "name": "Employee queries own country by ISO code (IN)",
        "email": "priya@hitachidigital.com",
        "profile": UserProfile(email="priya@hitachidigital.com", country="IN", is_manager=False),
        "query_region": "IN",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "IN",
    },
    {
        "name": "Employee GB queries 'UK' (alias) → ALLOWED",
        "email": "james@hitachidigital.com",
        "profile": UserProfile(email="james@hitachidigital.com", country="GB", is_manager=False),
        "query_region": "UK",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "UK",
    },
    {
        "name": "Employee US queries 'United States' (full name) → ALLOWED",
        "email": "john@hitachidigital.com",
        "profile": UserProfile(email="john@hitachidigital.com", country="US", is_manager=False),
        "query_region": "United States",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "United States",
    },

    # --- Managers ---
    {
        "name": "Manager queries reportee country (IN manager → UK) → ALLOWED",
        "email": "sharon@hitachidigital.com",
        "profile": UserProfile(
            email="sharon@hitachidigital.com", country="IN", is_manager=True,
            direct_report_countries=["IN", "GB", "US"],
        ),
        "query_region": "UK",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "UK",
    },
    {
        "name": "Manager queries UNAUTHORIZED country (IN → Japan) → DENIED",
        "email": "sharon@hitachidigital.com",
        "profile": UserProfile(
            email="sharon@hitachidigital.com", country="IN", is_manager=True,
            direct_report_countries=["IN", "GB", "US"],
        ),
        "query_region": "Japan",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": False,
        "expect_region": "IN",
    },
    {
        "name": "Manager queries own country → ALLOWED",
        "email": "mgr@hitachidigital.com",
        "profile": UserProfile(
            email="mgr@hitachidigital.com", country="DE", is_manager=True,
            direct_report_countries=["DE", "FR", "NL"],
        ),
        "query_region": "Germany",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "Germany",
    },

    # --- No country in query ---
    {
        "name": "No country in query → uses BQ country, no enforcement",
        "email": "priya@hitachidigital.com",
        "profile": UserProfile(email="priya@hitachidigital.com", country="IN", is_manager=False),
        "query_region": None,
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "IN",
    },
    {
        "name": "Query says 'Global' → no enforcement, falls to BQ country",
        "email": "priya@hitachidigital.com",
        "profile": UserProfile(email="priya@hitachidigital.com", country="IN", is_manager=False),
        "query_region": "Global",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "IN",
    },

    # --- Anonymous ---
    {
        "name": "Anonymous user → specific country → DENIED",
        "email": None,
        "profile": None,
        "query_region": "Japan",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": False,
        "expect_region": "Global",
    },

    # --- Fallback: Teams country / timezone ---
    {
        "name": "BQ has no country, Teams country=IN, queries India → ALLOWED",
        "email": "new@hitachidigital.com",
        "profile": UserProfile(email="new@hitachidigital.com", country=None, is_manager=False),
        "query_region": "India",
        "teams_country": "IN",
        "teams_timezone": None,
        "expect_eligible": True,
        "expect_region": "India",
    },
    {
        "name": "BQ+Teams empty, timezone=Asia/Tokyo, queries Japan → ALLOWED",
        "email": "new@hitachidigital.com",
        "profile": UserProfile(email="new@hitachidigital.com", country=None, is_manager=False),
        "query_region": "Japan",
        "teams_country": None,
        "teams_timezone": "Asia/Tokyo",
        "expect_eligible": True,
        "expect_region": "Japan",
    },
    {
        "name": "Timezone=Tokyo but queries India → DENIED",
        "email": "new@hitachidigital.com",
        "profile": UserProfile(email="new@hitachidigital.com", country=None, is_manager=False),
        "query_region": "India",
        "teams_country": None,
        "teams_timezone": "Asia/Tokyo",
        "expect_eligible": False,
        "expect_region": "JP",
    },

    # --- No country data at all (gap fix) ---
    {
        "name": "BQ no country, no Teams, no TZ, queries Japan → DENIED (Global)",
        "email": "ghost@hitachidigital.com",
        "profile": UserProfile(email="ghost@hitachidigital.com", country=None, is_manager=False),
        "query_region": "Japan",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": False,
        "expect_region": "Global",
    },
    {
        "name": "Manager no country, no TZ, queries India → DENIED (Global)",
        "email": "mgr-nocountry@hitachidigital.com",
        "profile": UserProfile(email="mgr-nocountry@hitachidigital.com", country=None, is_manager=True),
        "query_region": "India",
        "teams_country": None,
        "teams_timezone": None,
        "expect_eligible": False,
        "expect_region": "Global",
    },
]


def main():
    total = len(SCENARIOS)
    passed = 0
    failed = 0

    print("=" * 90)
    print("  ACCESS CONTROL — COUNTRY ELIGIBILITY FLOW TEST")
    print(f"  {total} scenarios")
    print("=" * 90)

    for i, s in enumerate(SCENARIOS, 1):
        profile = s["profile"]

        if profile is not None:
            mock_resolve = patch(
                "backend.agents.access_control_agent.resolve_user_profile",
                return_value=profile,
            )
        else:
            mock_resolve = patch(
                "backend.agents.access_control_agent.resolve_user_profile",
                side_effect=Exception("No profile"),
            )

        with mock_resolve:
            decision = agent.resolve(
                email=s["email"],
                teams_country=s["teams_country"],
                teams_timezone=s["teams_timezone"],
                query_region=s["query_region"],
                session_id=f"test-{i}",
            )

        eligible_ok = decision.eligible == s["expect_eligible"]
        region_ok = decision.effective_region == s["expect_region"]
        ok = eligible_ok and region_ok

        if ok:
            passed += 1
            icon = "✅"
        else:
            failed += 1
            icon = "❌"

        print(f"\n[{i:02d}/{total}] {icon} {s['name']}")
        print(f"     Email:       {s['email'] or '(anonymous)'}")
        print(f"     Query:       country={s['query_region'] or '(none)'}")
        print(f"     Role:        {'Manager' if (profile and profile.is_manager) else 'Employee'}")
        if profile and profile.is_manager and profile.direct_report_countries:
            print(f"     Reportees:   {profile.direct_report_countries}")
        print(f"     Eligible:    {decision.eligible}  (expected: {s['expect_eligible']}){'  ✓' if eligible_ok else '  ✗ MISMATCH'}")
        print(f"     Region:      {decision.effective_region}  (expected: {s['expect_region']}){'  ✓' if region_ok else '  ✗ MISMATCH'}")
        print(f"     Source:      {decision.country_source}")
        if decision.denial_message:
            print(f"     Denial:      {decision.denial_message}")

    print("\n" + "=" * 90)
    print(f"  RESULTS: {passed} passed, {failed} failed  (out of {total} scenarios)")
    print("=" * 90)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    exit(main())
