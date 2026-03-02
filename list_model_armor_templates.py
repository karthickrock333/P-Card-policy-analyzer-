"""List all existing Model Armor templates in the project."""
import json
import httpx
from google.oauth2 import service_account
from google.auth.transport.requests import Request as GAuthRequest

PROJECT_ID = "hd-procurement-poc-gemini"
REGION = "us-central1"

creds = service_account.Credentials.from_service_account_file(
    "auth.json", scopes=["https://www.googleapis.com/auth/cloud-platform"]
)
creds.refresh(GAuthRequest())

url = (
    f"https://modelarmor.{REGION}.rep.googleapis.com/v1/"
    f"projects/{PROJECT_ID}/locations/{REGION}/templates"
)

print(f"Listing Model Armor templates for {PROJECT_ID} / {REGION}...")
print(f"URL: {url}\n")

r = httpx.get(url, headers={"Authorization": f"Bearer {creds.token}"}, timeout=30)

print(f"Status: {r.status_code}")
data = r.json()
print(json.dumps(data, indent=2))

templates = data.get("templates", [])
if templates:
    print(f"\nFound {len(templates)} template(s):")
    for t in templates:
        print(f"  - {t.get('name', 'unknown')}")
else:
    print("\nNo templates found.")
