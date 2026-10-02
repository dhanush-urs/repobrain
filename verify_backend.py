import requests
import json
import uuid

API_BASE = "http://localhost:8000/api/v1"

REPOS = {
    "fastapi": "37af9426-3a4d-437e-8748-c9e30440aa60",
    "express": "0b9cdeb6-54bf-4f54-bb98-827eafb3e486",
    "spring-petclinic": "bbba2cc3-af5b-4513-8327-479a13a84b64",
    "flask": "9475c06c-bf50-4cf7-b410-9b57e7d7883a",
    "sequelize": "0a9cdfd0-cc05-4920-b737-c9ddcc39dc71",
    "typeorm": "b976b8fc-5810-407b-aca1-9ba0c6b545ae"
}

def check(condition, message):
    if condition:
        print(f"✅ PASS: {message}")
    else:
        print(f"❌ FAIL: {message}")

def test_ask_success():
    print("\n--- 2. REAL ASK REPO SUCCESS ---")
    res = requests.post(f"{API_BASE}/repos/{REPOS['fastapi']}/ask-v2", json={"question": "where is the main application class defined?"})
    check(res.status_code == 200, "FastAPI Ask returned 200")
    data = res.json()
    check(data.get("response_state") in ["SUCCESS", "GROUNDED", "GRAPH", "HYBRID", "RAG"], f"State is SUCCESS-like ({data.get('mode')})")
    check(bool(data.get("answer")), "Answer is present")
    check(len(data.get("citations", [])) > 0 or len(data.get("sources", [])) > 0, "Citations/Sources are present")
    check("confidence" in data, "Confidence is present")

def test_unknown():
    print("\n--- 3. UNKNOWN ---")
    res = requests.post(f"{API_BASE}/repos/{REPOS['express']}/ask-v2", json={"question": "what is the recipe for chocolate chip cookies?"})
    check(res.status_code == 200, f"Express Unknown returned 200 (was {res.status_code}): {res.text[:100]}")
    if res.status_code == 200:
        data = res.json()
        mode = data.get("mode", "")
        state = data.get("response_state", mode)
        check(state == "UNKNOWN" or state == "not_found", f"State is UNKNOWN ({state})")
        check(data.get("confidence") == 0.0 or data.get("confidence") is None or data.get("confidence_label") == "none", "No fake confidence")
        check(len(data.get("citations", [])) == 0, "No fake citations")

def test_backend_error():
    print("\n--- 4. BACKEND ERROR ---")
    res = requests.post(f"{API_BASE}/repos/{REPOS['fastapi']}/ask-v2", json={"question": "THROW_BACKEND_ERROR"})
    check(res.status_code == 500, f"Backend Error returned 500 (was {res.status_code})")

def test_retrieval_error():
    print("\n--- 5. RETRIEVAL ERROR ---")
    res = requests.post(f"{API_BASE}/repos/{REPOS['fastapi']}/ask-v2", json={"question": "THROW_RETRIEVAL_ERROR"})
    check(res.status_code == 200, f"Retrieval Error returned 200")
    data = res.json()
    check(data.get("response_state") == "RETRIEVAL_ERROR", f"State is RETRIEVAL_ERROR ({data.get('response_state')})")

def test_indexing():
    print("\n--- 7. INDEXING ---")
    res = requests.post(f"{API_BASE}/repos/{REPOS['typeorm']}/ask-v2", json={"question": "how to connect?"})
    # Sometimes it might return 400 or a specific state
    if res.status_code in [400, 403, 409]:
        check(True, f"Indexing blocked via HTTP status {res.status_code}")
        try:
            check("INDEXING" in res.json().get("detail", "").upper() or "INDEXING" in res.json().get("error", "").upper(), "Error message mentions INDEXING")
        except:
            pass
    elif res.status_code == 200:
        check(res.json().get("response_state") == "INDEXING", "State is INDEXING")
    else:
        check(False, f"Unexpected status for indexing: {res.status_code}")

def test_github_stats():
    print("\n--- 8. CONTRIBUTION HISTORY ---")
    res = requests.get("http://localhost:3000/api/github-stats/tiangolo/fastapi")
    check(res.status_code in [200, 202], f"GitHub stats returned {res.status_code}")

def test_invalid_repo():
    print("\n--- 9. INVALID REPOSITORY ---")
    res = requests.get(f"{API_BASE}/repos/malformed-id")
    check(res.status_code == 422, f"Malformed ID returned {res.status_code} (expected 422)")
    
    fake_uuid = str(uuid.uuid4())
    res = requests.get(f"{API_BASE}/repos/{fake_uuid}")
    check(res.status_code == 404, f"Valid UUID not found returned {res.status_code} (expected 404)")
    
    res = requests.get(f"{API_BASE}/repos/{REPOS['fastapi']}")
    check(res.status_code == 200, "Valid repo returned 200")

def run_all():
    test_ask_success()
    test_unknown()
    test_backend_error()
    test_retrieval_error()
    test_indexing()
    test_github_stats()
    test_invalid_repo()

if __name__ == "__main__":
    run_all()
