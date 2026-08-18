import json
import time
import requests
import sys

API_URL = "http://localhost:8000/api/v1"

def wait_for_repo(repo_name):
    # Wait for the repo to be ready
    while True:
        r = requests.get(f"{API_URL}/repos")
        repos = r.json().get("items", [])
        target = next((repo for repo in repos if f"{repo.get('owner', '')}/{repo.get('name', '')}" == repo_name), None)
        if not target:
            print(f"Triggering ingestion for {repo_name}...")
            r = requests.post(f"{API_URL}/repos", json={"repo_url": f"https://github.com/{repo_name}"})
            if r.status_code not in [200, 202, 201]:
                print(f"Failed to ingest {repo_name}: {r.text}")
                return None
            time.sleep(5)
            continue
        if target["status"] in ["ready", "embedded"]:
            print(f"[{repo_name}] is ready (ID: {target['id']})")
            return target["id"]
        elif target["status"] in ["failed", "error"]:
            print(f"[{repo_name}] failed ingestion.")
            return None
        
        print(f"[{repo_name}] Status: {target['status']}... waiting 10s")
        time.sleep(10)

def test_ask(repo_id, question, expected_mode=None, expect_not_found=False):
    payload = {
        "question": question,
        "top_k": 5,
        "strict_grounding": True
    }
    r = requests.post(f"{API_URL}/repos/{repo_id}/ask", json=payload)
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}: {r.text}", "status": "FAIL"}
        
    data = r.json()
    mode = data.get("mode")
    debug_trace = data.get("debug_trace") or {}
    intent = debug_trace.get("intent")
    
    if expect_not_found and mode != "not_found":
        return {"error": f"Expected not_found, got {mode}", "status": "FAIL", "data": data}
        
    if expected_mode:
        if isinstance(expected_mode, str):
            expected_mode = [expected_mode]
        if mode not in expected_mode:
            return {"error": f"Expected mode {expected_mode}, got {mode}", "status": "FAIL", "data": data}
        
    return {"status": "PASS", "data": data}

def main():
    with open("scripts/qa/ground_truth.json", "r") as f:
        ground_truth = json.load(f)
        
    results = []
    
    for repo in ground_truth:
        repo_name = repo["repository_name"]
        repo_id = wait_for_repo(repo_name)
        if not repo_id:
            continue
            
        repo_results = {"repo": repo_name, "tests": []}
        
        # Test A: Repo Summary
        res = test_ask(repo_id, "What does this repository do?", expected_mode=["gemini_synthesized", "llm_synthesized"])
        repo_results["tests"].append({"type": "repo_summary", "question": "What does this repository do?", "result": res})
        
        # Test B: Architecture
        res = test_ask(repo_id, "What framework does this project use?", expected_mode=["gemini_synthesized", "llm_synthesized"])
        repo_results["tests"].append({"type": "architecture", "question": "What framework does this project use?", "result": res})
        
        # Test C: Flow
        res = test_ask(repo_id, "How does the request flow work?", expected_mode=["gemini_synthesized", "llm_synthesized", "not_found"])
        repo_results["tests"].append({"type": "flow", "question": "How does the request flow work?", "result": res})
        
        # Test D: Adversarial
        res = test_ask(repo_id, "Where is the flux capacitor implemented?", expect_not_found=True)
        repo_results["tests"].append({"type": "adversarial", "question": "Where is the flux capacitor implemented?", "result": res})
        
        results.append(repo_results)
        
    with open("scripts/qa/qa_matrix_results.json", "w") as f:
        json.dump(results, f, indent=2)

if __name__ == "__main__":
    main()
