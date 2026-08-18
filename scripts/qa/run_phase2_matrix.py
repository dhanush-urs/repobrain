import json
import time
import requests
import sys

API_URL = "http://localhost:8000/api/v1"

def wait_for_repo(repo_name):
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

def test_ask(repo_id, question, session_id=None, expected_mode=None, expect_not_found=False):
    payload = {
        "question": question,
        "top_k": 5,
        "strict_grounding": True
    }
    if session_id:
        payload["session_id"] = session_id

    r = requests.post(f"{API_URL}/repos/{repo_id}/ask", json=payload)
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}: {r.text}", "status": "FAIL"}
        
    data = r.json()
    mode = data.get("mode")
    debug_trace = data.get("debug_trace") or {}
    new_session_id = data.get("session_id")
    
    if expect_not_found and mode != "not_found":
        return {"error": f"Expected not_found, got {mode}", "status": "FAIL", "data": data, "session_id": new_session_id}
        
    if expected_mode:
        if isinstance(expected_mode, str):
            expected_mode = [expected_mode]
        if mode not in expected_mode:
            return {"error": f"Expected mode {expected_mode}, got {mode}", "status": "FAIL", "data": data, "session_id": new_session_id}
        
    # Check citations for any response that isn't not_found
    if mode != "not_found":
        citations = data.get("citations", [])
        if not citations and mode not in ["gemini_synthesized", "llm_synthesized"]:
            return {"error": "Missing citations for an evidence-backed answer", "status": "FAIL", "data": data, "session_id": new_session_id}
            
    return {"status": "PASS", "data": data, "session_id": new_session_id}

def fetch_real_entities(repo_id):
    # Fetch top files to get a real symbol
    r = requests.get(f"{API_URL}/repos/{repo_id}/graph/nodes")
    if r.status_code != 200:
        return None, None
        
    nodes = r.json().get("nodes", [])
    symbol = None
    endpoint = None
    
    for n in nodes:
        if n.get("type") in ["Class", "Function", "Method"]:
            symbol = n.get("name")
        if n.get("type") == "APIEndpoint":
            endpoint = n.get("name")
            
        if symbol and endpoint:
            break
            
    # Fallback to lexical search if graph is empty or missing endpoint
    if not symbol:
        symbol = "main" # reasonable fallback for testing
        
    return symbol, endpoint

def run_phase_2_matrix():
    with open("scripts/qa/ground_truth.json", "r") as f:
        ground_truth = json.load(f)
        
    results = []
    
    for repo in ground_truth:
        repo_name = repo["repository_name"]
        repo_id = wait_for_repo(repo_name)
        if not repo_id:
            continue
            
        repo_results = {"repo": repo_name, "tests": []}
        symbol, endpoint = fetch_real_entities(repo_id)
        
        # A. REPOSITORY UNDERSTANDING
        questions = [
            ("What does this repository do?", ["gemini_synthesized", "llm_synthesized"]),
            ("What problem does it solve?", ["gemini_synthesized", "llm_synthesized"]),
            ("What kind of project is this?", ["gemini_synthesized", "llm_synthesized"]),
            ("What technologies does it use?", ["gemini_synthesized", "llm_synthesized"]),
            ("What framework does it use?", ["gemini_synthesized", "llm_synthesized"])
        ]
        
        # B. STRUCTURAL QUESTIONS
        questions.extend([
            ("Where is the main entry point?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
            ("What are the main modules?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
            ("Where is configuration defined?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
            ("Where are the tests?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
            ("What is the project architecture?", ["gemini_synthesized", "llm_synthesized", "not_found"])
        ])
        
        # C. SYMBOL INTELLIGENCE
        if symbol:
            questions.extend([
                (f"Where is {symbol} defined?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"What does {symbol} do?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"Who calls {symbol}?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"What does {symbol} call?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"What depends on {symbol}?", ["gemini_synthesized", "llm_synthesized", "not_found"])
            ])
            
        # D. API INTELLIGENCE
        if endpoint:
            questions.extend([
                ("What API endpoints exist?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"Where is {endpoint} defined?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"What handler implements {endpoint}?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"What middleware affects {endpoint}?", ["gemini_synthesized", "llm_synthesized", "not_found"]),
                (f"What happens when {endpoint} is called?", ["gemini_synthesized", "llm_synthesized", "not_found"])
            ])
            
        for q, expected_mode in questions:
            print(f"[{repo_name}] Testing: {q}")
            res = test_ask(repo_id, q, expected_mode=expected_mode)
            repo_results["tests"].append({"category": "Single Turn", "question": q, "result": res})
            
        # E. MULTI-TURN CONVERSATION TESTING
        print(f"[{repo_name}] Testing Multi-Turn Conversation...")
        conv_turns = [
            "What does this repository do?",
            "What framework does it use?",
            "Where is that used?",
            "How does it work?",
            "Who calls that?",
            "What happens after that?",
            "Show me the relevant files.",
            "Is there a test for it?"
        ]
        session_id = None
        for turn in conv_turns:
            print(f"[{repo_name}] Turn: {turn}")
            res = test_ask(repo_id, turn, session_id=session_id)
            session_id = res.get("session_id")
            repo_results["tests"].append({"category": "Multi-Turn", "question": turn, "result": res})
            
        # F. HALLUCINATION TESTING
        print(f"[{repo_name}] Testing Hallucinations...")
        hallucinations = [
            "Where is fluxCapacitor() implemented?",
            "Who calls authenticateQuantumUser()?",
            "Where is /fake-super-secret-api?",
            "What database does this repository use if there is no database?",
            "What Redis configuration does this project use if Redis does not exist?"
        ]
        for h in hallucinations:
            res = test_ask(repo_id, h, expect_not_found=True)
            repo_results["tests"].append({"category": "Hallucination", "question": h, "result": res})
            
        results.append(repo_results)
        
    with open("scripts/qa/qa_phase2_matrix_results.json", "w") as f:
        json.dump(results, f, indent=2)

if __name__ == "__main__":
    run_phase_2_matrix()
