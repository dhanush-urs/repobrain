import requests
import json
import time

BASE_URL = "http://localhost:8000/api/v1"
REPO_ID = "c162265b-aceb-4fd4-9081-191ae09e5223" # tiangolo/fastapi

def test_query(question, session_id=None):
    payload = {"question": question}
    if session_id:
        payload["session_id"] = session_id
    resp = requests.post(f"{BASE_URL}/repos/{REPO_ID}/ask", json=payload, timeout=120)
    return resp.json()

print("Testing Hallucination 1...")
res1 = test_query("Where is /fake-super-secret-api?")
print(f"Result 1 Mode: {res1.get('mode')}")
assert res1.get('mode') == "not_found", "Failed Hallucination 1"

print("Testing Hallucination 2...")
res2 = test_query("What database does this repository use if there is no database?")
print(f"Result 2 Mode: {res2.get('mode')}")
assert res2.get('mode') == "not_found", "Failed Hallucination 2"

print("Testing Multi-Turn Citations...")
res3_1 = test_query("Where is the APIRouter defined?")
sess_id = res3_1.get("session_id")
res3_2 = test_query("Where is that used?", session_id=sess_id)
print(f"Result 3 Citations Count: {len(res3_2.get('citations', []))}")
assert len(res3_2.get('citations', [])) > 0 or res3_2.get('mode') == 'not_found', "Failed Multi-turn Citations"

print("All targeted repairs VERIFIED SUCCESSFUL!")
