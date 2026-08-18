import requests
import time
import sys

BASE_URL = "http://localhost:8000/api/v1"
REPO_ID = "3887cef1-29a8-4bc5-875f-2e078d15ef25"

print("Triggering Re-ingestion for", REPO_ID)
res = requests.post(f"{BASE_URL}/repos/{REPO_ID}/reindex")
print("Sync triggered:", res.status_code)

for _ in range(60):
    time.sleep(5)
    r = requests.get(f"{BASE_URL}/repos/{REPO_ID}")
    status = r.json().get("status")
    print("Status:", status)
    if status in ["ready", "failed"]:
        break
