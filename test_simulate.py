import sys
import requests

API_URL = "http://localhost:8000/api/v1"

repos = requests.get(f"{API_URL}/repositories").json()
if "detail" in repos or not repos:
    print("No repositories found or DB reset. Can't test simulate properly without repo.")
    sys.exit(0)

repo_id = repos[0]["id"]
target = {"type": "file", "value": "backend/alembic/env.py"}
print(f"Testing simulate for {target['value']} in repo {repo_id}...")

res = requests.post(f"{API_URL}/search/simulate", json={"target": target, "repo_id": repo_id})
print(res.status_code)
if res.status_code == 200:
    data = res.json()
    print("Impact Summary:", data.get("impact_summary"))
    print("Likely Breakages:", data.get("likely_breakages"))
    print("Next Steps:", data.get("next_steps"))
    print("Confidence:", data.get("confidence"))
else:
    print(res.text)
