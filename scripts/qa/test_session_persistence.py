import requests
import time
import json
import uuid

API_URL = "http://localhost:8000/api/v1"

def test_session_persistence():
    print("Testing session persistence...")
    # Find airline reservation repo
    data = requests.get(f"{API_URL}/repos").json()
    repo_id = next((x["id"] for x in data.get("items", []) if "airline_reservation" in x.get("repo_url", "")), None)
    
    if not repo_id:
        return {"status": "FAIL", "reason": "Repo not found"}
        
    session_id = str(uuid.uuid4())
    # Turn 1
    t1 = requests.post(f"{API_URL}/repos/{repo_id}/ask", json={"question": "What is the main database used?", "session_id": session_id}).json()
    returned_session = t1.get("session_id")
    print(f"Turn 1 returned session: {returned_session} (expected: {session_id})")
    
    # Turn 2
    t2 = requests.post(f"{API_URL}/repos/{repo_id}/ask", json={"question": "Where is it configured?", "session_id": session_id}).json()
    print(f"Turn 2 context aware? Answer: {t2.get('answer', '')}")
    
    # Turn 3
    t3 = requests.post(f"{API_URL}/repos/{repo_id}/ask", json={"question": "Which class uses it?", "session_id": session_id}).json()
    
    if returned_session != session_id:
        return {"status": "FAIL", "reason": f"session_id not returned or mismatched: {returned_session}"}
        
    return {"status": "PASS", "details": t3.get('answer', '')}

if __name__ == "__main__":
    res = test_session_persistence()
    print(json.dumps(res, indent=2))
