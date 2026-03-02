"""Create the Model Armor template via REST API."""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import httpx
from google.oauth2 import service_account

PROJECT_ID = "hd-procurement-poc-gemini"
REGION = "us-central1"
TEMPLATE_ID = "hd-skye-guardrails"

# Use the service account from GOOGLE_APPLICATION_CREDENTIALS in .env
CREDS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "auth.json")
print(f"Using credentials: {CREDS_PATH}")

credentials = service_account.Credentials.from_service_account_file(
    CREDS_PATH,
    scopes=["https://www.googleapis.com/auth/cloud-platform"],
)
from google.auth.transport.requests import Request as GAuthRequest
credentials.refresh(GAuthRequest())

url = (
    f"https://modelarmor.{REGION}.rep.googleapis.com/v1/"
    f"projects/{PROJECT_ID}/locations/{REGION}/templates"
    f"?templateId={TEMPLATE_ID}"
)

payload = {
    "filterConfig": {
        "piAndJailbreakFilterSettings": {
            "filterEnforcement": "ENABLED",
            "confidenceLevel": "LOW_AND_ABOVE"
        },
        "maliciousUriFilterSettings": {
            "filterEnforcement": "ENABLED"
        },
        "sdpSettings": {
            "basicConfig": {
                "filterEnforcement": "ENABLED"
            }
        },
        "raiSettings": {
            "raiFilters": [
                {"filterType": "DANGEROUS", "confidenceLevel": "LOW_AND_ABOVE"},
                {"filterType": "HARASSMENT", "confidenceLevel": "LOW_AND_ABOVE"},
                {"filterType": "HATE_SPEECH", "confidenceLevel": "LOW_AND_ABOVE"},
                {"filterType": "SEXUALLY_EXPLICIT", "confidenceLevel": "LOW_AND_ABOVE"}
            ]
        }
    }
}

headers = {
    "Authorization": f"Bearer {credentials.token}",
    "Content-Type": "application/json",
}

print(f"Creating Model Armor template: {TEMPLATE_ID}")
print(f"URL: {url}")
print(f"Payload: {json.dumps(payload, indent=2)}")
print()

response = httpx.post(url, json=payload, headers=headers, timeout=30.0)

print(f"Status: {response.status_code}")
print(f"Response: {json.dumps(response.json(), indent=2)}")

if response.status_code in (200, 201):
    print(f"\n✅ Template created successfully!")
    print(f"   Full name: projects/{PROJECT_ID}/locations/{REGION}/templates/{TEMPLATE_ID}")
else:
    print(f"\n❌ Failed to create template. Check permissions and try again.")
