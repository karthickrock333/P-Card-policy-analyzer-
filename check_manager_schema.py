"""Quick script to inspect manager table columns."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.common.bigquery_client import _get_bq_client
from backend.common.config import BQ_MANAGER_SNAPSHOT_TABLE

client = _get_bq_client()
query = f"SELECT * FROM `{BQ_MANAGER_SNAPSHOT_TABLE}` LIMIT 1"
rows = list(client.query(query).result())
if rows:
    rd = dict(rows[0].items())
    for k, v in sorted(rd.items()):
        print(f"  {k:40s} = {v}")
else:
    print("No rows")
