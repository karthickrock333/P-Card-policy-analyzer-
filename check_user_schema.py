"""Check user table schema and search for vinay.rao."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.common.bigquery_client import _get_bq_client
from backend.common.config import BQ_USER_SNAPSHOT_TABLE

client = _get_bq_client()

# 1. Show all columns
print("=== USER TABLE COLUMNS ===")
query = f"SELECT * FROM `{BQ_USER_SNAPSHOT_TABLE}` LIMIT 1"
rows = list(client.query(query).result())
if rows:
    rd = dict(rows[0].items())
    for k, v in sorted(rd.items()):
        print(f"  {k:40s} = {v}")

# 2. Search for vinay.rao across all text columns
print("\n=== SEARCHING FOR vinay.rao ===")
query2 = f"""
    SELECT *
    FROM `{BQ_USER_SNAPSHOT_TABLE}`
    WHERE LOWER(TO_JSON_STRING(t)) LIKE '%vinay.rao%'
    LIMIT 1
"""
# Simpler approach: search email-like columns
for col in ["EMAIL_ADDRESS", "email_address", "work_email", "WORK_EMAIL", "HOME_EMAIL", "home_email"]:
    try:
        q = f"SELECT * FROM `{BQ_USER_SNAPSHOT_TABLE}` WHERE LOWER({col}) LIKE '%vinay.rao%' LIMIT 1"
        rows2 = list(client.query(q).result())
        if rows2:
            print(f"  FOUND via column '{col}':")
            rd2 = dict(rows2[0].items())
            for k, v in sorted(rd2.items()):
                print(f"    {k:40s} = {v}")
            break
        else:
            print(f"  Column '{col}': not found")
    except Exception as e:
        print(f"  Column '{col}': error - {e}")
