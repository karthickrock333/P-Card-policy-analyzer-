"""
Local test — BigQuery user lookup + country validation + role-based access.
Tests the full flow without Teams: email → BQ → country/role → scoped retrieval.

Usage:
    python test_bq_local.py                          # uses default test email
    python test_bq_local.py alice@hitachidigital.com  # uses your email
"""
import os
import sys

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.common.config import BQ_PROJECT_ID, BQ_CREDENTIALS_PATH, BQ_USER_SNAPSHOT_TABLE, BQ_MANAGER_SNAPSHOT_TABLE

print("=" * 70)
print("  BQ + COUNTRY VALIDATION — LOCAL TEST")
print("=" * 70)
print(f"  BQ Project:        {BQ_PROJECT_ID}")
print(f"  BQ Credentials:    {BQ_CREDENTIALS_PATH}")
print(f"  User Table:        {BQ_USER_SNAPSHOT_TABLE}")
print(f"  Manager Table:     {BQ_MANAGER_SNAPSHOT_TABLE}")
print(f"  Credentials exist: {os.path.exists(BQ_CREDENTIALS_PATH)}")
print("=" * 70)

# ── Step 1: Test BQ connection ────────────────────────────────────────────────
print("\n[1/4] Testing BigQuery connection...")
from backend.common.bigquery_client import _get_bq_client

client = _get_bq_client()
if client:
    print(f"  ✅ Connected to BigQuery (project: {client.project})")
else:
    print("  ❌ Failed to connect to BigQuery. Check credentials.")
    sys.exit(1)

# ── Step 2: Test user lookup ─────────────────────────────────────────────────
email = sys.argv[1] if len(sys.argv) > 1 else None

if not email:
    # Try to discover a sample email from the table
    print("\n[2/4] No email provided. Discovering sample user from BQ...")
    try:
        query = f"SELECT EMAIL_ADDRESS FROM `{BQ_USER_SNAPSHOT_TABLE}` LIMIT 5"
        rows = list(client.query(query).result())
        if rows:
            for r in rows:
                row_dict = dict(r.items())
                for k, v in row_dict.items():
                    if v and "@" in str(v):
                        email = str(v)
                        break
                if email:
                    break
        if email:
            print(f"  Found sample email: {email}")
        else:
            print("  ⚠️  No emails found. Listing available columns...")
            query = f"SELECT * FROM `{BQ_USER_SNAPSHOT_TABLE}` LIMIT 1"
            rows = list(client.query(query).result())
            if rows:
                print(f"  Columns: {list(dict(rows[0].items()).keys())}")
            print("  Please provide an email: python test_bq_local.py <email>")
            sys.exit(0)
    except Exception as e:
        print(f"  ❌ Error querying table: {e}")
        print("  Please provide an email: python test_bq_local.py <email>")
        sys.exit(1)
else:
    print(f"\n[2/4] Using provided email: {email}")

# ── Step 3: Resolve full user profile ─────────────────────────────────────────
print(f"\n[3/4] Resolving user profile for: {email}")
from backend.common.bigquery_client import resolve_user_profile

profile = resolve_user_profile(email)
print(f"  Name:                {profile.name}")
print(f"  Country:             {profile.country}")
print(f"  Location:            {profile.location}")
print(f"  Job Title:           {profile.job_title}")
print(f"  Department:          {profile.department}")
print(f"  Is Manager:          {profile.is_manager}")
print(f"  Report Countries:    {profile.direct_report_countries}")

# ── Step 4: Show how orchestrator would use this ──────────────────────────────
print(f"\n[4/4] Pipeline behavior:")
if profile.country:
    print(f"  ✅ Retrieval region → {profile.country} (from BQ)")
    print(f"     Query 'What is the leave policy?' → scoped to {profile.country} docs")
else:
    print(f"  ⚠️  No country found → falls back to query-mentioned region or 'Global'")

if profile.is_manager and profile.direct_report_countries:
    print(f"  ✅ Manager scope → {profile.direct_report_countries}")
    print(f"     Can access policies for: {', '.join(profile.direct_report_countries)}")
else:
    print(f"  ℹ️  Regular user → can only access own country's policies")

print("\n" + "=" * 70)
print("  To test via API (start server first with `uvicorn backend.api.main:app`):")
print(f'  curl -X POST http://localhost:8000/chat \\')
print(f'    -H "Content-Type: application/json" \\')
print(f'    -d \'{{"question": "What is the leave policy?", "email": "{email}"}}\'')
print("=" * 70)
