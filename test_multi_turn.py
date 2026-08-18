import requests
BASE_URL = "http://localhost:8000/api/v1"
REPO_ID = "c162265b-aceb-4fd4-9081-191ae09e5223"
res1 = requests.post(f"{BASE_URL}/repos/{REPO_ID}/ask", json={"question": "Where is the APIRouter defined?"}).json()
print("Res1:", res1.get("mode"), len(res1.get("citations", [])))
print(res1)
sess_id = res1.get("session_id") # Note: AskRepoResponse doesn't actually have a session_id field?
print("Sess ID:", sess_id)
res2 = requests.post(f"{BASE_URL}/repos/{REPO_ID}/ask", json={"question": "Where is that used?", "session_id": sess_id}).json()
print("Res2:", res2.get("mode"), len(res2.get("citations", [])))
print(res2)
