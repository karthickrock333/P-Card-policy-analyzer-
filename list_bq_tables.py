"""Quick script to list all datasets and tables in the BQ project."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.common.bigquery_client import _get_bq_client

client = _get_bq_client()
if not client:
    print("Failed to connect to BigQuery")
    sys.exit(1)

print(f"Project: {client.project}\n")
print("Datasets and tables:")
print("=" * 60)

for dataset in client.list_datasets():
    ds_id = dataset.dataset_id
    print(f"\n📁 {ds_id}")
    tables = list(client.list_tables(f"{client.project}.{ds_id}"))
    if not tables:
        print("   (empty)")
    for table in tables:
        print(f"   📄 {table.table_id}")
