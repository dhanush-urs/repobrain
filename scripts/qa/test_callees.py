import requests
import json

API_URL = "http://localhost:8000/api/v1"

def test_callees():
    data = requests.get(f"{API_URL}/repos").json()
    repo_id = next((x["id"] for x in data.get("items", []) if "airline_reservation" in x.get("repo_url", "")), None)
    
    if not repo_id:
        return {"status": "FAIL", "reason": "Repo not found"}
        
    # Question: "What calls are made from Login.java?" -> SYMBOL_CALLEES
    t1 = requests.post(f"{API_URL}/repos/{repo_id}/ask", json={"question": "What calls are made from Login?"}).json()
    return t1

if __name__ == "__main__":
    res = test_callees()
    print(json.dumps(res, indent=2))
