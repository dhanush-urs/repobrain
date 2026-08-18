import json
import time
import requests
import sys
import os
import uuid
import datetime

API_URL = "http://localhost:8000/api/v1"
RESULTS_FILE = "scripts/qa/phase2_repair_results.jsonl"
FAILURES_DIR = "scripts/qa/failures"

def get_completed_tests():
    completed = set()
    if os.path.exists(RESULTS_FILE):
        with open(RESULTS_FILE, "r") as f:
            for line in f:
                if not line.strip(): continue
                data = json.loads(line)
                test_id = f"{data['repo']}_{data['category']}_{data['question']}"
                completed.add(test_id)
    return completed

def wait_for_repo(repo_name):
    while True:
        try:
            r = requests.get(f"{API_URL}/repos", timeout=5)
            if r.status_code != 200:
                print(f"[{repo_name}] API returned {r.status_code}. Retrying...")
                time.sleep(10)
                continue
                
            repos = r.json().get("items", [])
            target = next((repo for repo in repos if f"{repo.get('owner', '')}/{repo.get('name', '')}" == repo_name), None)
            
            if not target:
                print(f"Triggering ingestion for {repo_name}...")
                r = requests.post(f"{API_URL}/repos", json={"repo_url": f"https://github.com/{repo_name}"}, timeout=10)
                time.sleep(5)
                continue
                
            if target["status"] in ["ready", "embedded"]:
                return target["id"]
            elif target["status"] in ["failed", "error"]:
                print(f"[{repo_name}] failed ingestion.")
                return None
                
            print(f"[{repo_name}] Status: {target['status']}... waiting 10s")
            time.sleep(10)
        except requests.exceptions.RequestException as e:
            print(f"Error waiting for repo: {e}")
            time.sleep(10)

def fetch_real_entities(repo_id):
    try:
        r = requests.get(f"{API_URL}/repos/{repo_id}/graph/nodes", timeout=10)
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
                
        if not symbol:
            symbol = "main"
            
        return symbol, endpoint
    except:
        return None, None

def run_test_case(repo_name, repo_id, category, question, expected_mode=None, expect_not_found=False, session_id=None):
    test_id_key = f"{repo_name}_{category}_{question}"
    
    start_time = time.time()
    payload = {
        "question": question,
        "top_k": 5,
        "strict_grounding": True
    }
    if session_id:
        payload["session_id"] = session_id

    result = {
        "test_id": str(uuid.uuid4()),
        "timestamp": datetime.datetime.utcnow().isoformat(),
        "repo": repo_name,
        "category": category,
        "question": question,
        "expected_mode": expected_mode,
        "expect_not_found": expect_not_found,
        "status": "FAIL",
        "failure_reason": None,
        "actual_answer": None,
        "intent": None,
        "retrieval_path": None,
        "confidence": None,
        "citations": [],
        "latency_ms": 0,
        "llm_model": None,
        "generation_status": "UNKNOWN",
        "session_id": None
    }

    try:
        r = requests.post(f"{API_URL}/repos/{repo_id}/ask", json=payload, timeout=300)
        latency = (time.time() - start_time) * 1000
        result["latency_ms"] = round(latency, 2)
        
        if r.status_code != 200:
            result["failure_reason"] = f"HTTP {r.status_code}: {r.text}"
            result["generation_status"] = "ERROR"
        else:
            data = r.json()
            result["actual_answer"] = data.get("answer")
            result["session_id"] = data.get("session_id")
            
            debug_trace = data.get("debug_trace") or {}
            mode = data.get("mode")
            result["llm_model"] = debug_trace.get("llm_model", "unknown")
            result["intent"] = debug_trace.get("intent")
            result["retrieval_path"] = mode
            result["citations"] = data.get("citations", [])
            result["confidence"] = debug_trace.get("confidence")
            result["generation_status"] = "SUCCESS"
            
            # Validation
            if expect_not_found:
                if mode == "not_found":
                    result["status"] = "PASS"
                else:
                    result["failure_reason"] = f"Expected not_found, got {mode}"
            else:
                if expected_mode and mode not in expected_mode:
                    result["failure_reason"] = f"Expected mode {expected_mode}, got {mode}"
                elif not result["citations"] and mode not in ["gemini_synthesized", "llm_synthesized", "not_found", "repo_understanding"]:
                    result["failure_reason"] = "Missing citations for an evidence-backed answer"
                elif not result["actual_answer"] or len(result["actual_answer"]) < 10:
                    result["failure_reason"] = "Empty or suspiciously short answer"
                else:
                    result["status"] = "PASS"
                    
            if result["status"] == "FAIL":
                fail_file = os.path.join(FAILURES_DIR, f"{result['test_id']}.json")
                with open(fail_file, "w") as ff:
                    json.dump({"payload": payload, "response": r.json(), "result": result}, ff, indent=2)

    except requests.exceptions.Timeout:
        result["latency_ms"] = (time.time() - start_time) * 1000
        result["failure_reason"] = "Timeout after 300s"
        result["generation_status"] = "TIMEOUT"
    except Exception as e:
        result["latency_ms"] = (time.time() - start_time) * 1000
        result["failure_reason"] = f"Exception: {str(e)}"
        result["generation_status"] = "ERROR"
        
    if result["status"] == "FAIL" and not result.get("failure_reason"):
        fail_file = os.path.join(FAILURES_DIR, f"{result['test_id']}.json")
        with open(fail_file, "w") as ff:
            json.dump({"payload": payload, "result": result}, ff, indent=2)

    # Flush to disk immediately
    with open(RESULTS_FILE, "a") as f:
        f.write(json.dumps(result) + "\n")
        
    print(f"[{repo_name}] {category} | Q: {question} -> {result['status']} ({result['latency_ms']}ms)")
    if result["status"] == "FAIL":
        print(f"  -> Reason: {result['failure_reason']}")
        
    return result

def main():
    with open("scripts/qa/ground_truth.json", "r") as f:
        ground_truth = json.load(f)
        
    completed_tests = get_completed_tests()
    print(f"Loaded {len(completed_tests)} previously completed tests.")
    
    for repo in ground_truth:
        repo_name = repo["repository_name"]
        repo_id = wait_for_repo(repo_name)
        if not repo_id:
            continue
            
        symbol, endpoint = fetch_real_entities(repo_id)
        
        # Test categories
        categories = {
            "A. REPOSITORY UNDERSTANDING": [
                ("What does this repository do?", ["gemini_synthesized", "llm_synthesized"], False),
                ("What problem does it solve?", ["gemini_synthesized", "llm_synthesized"], False),
                ("What kind of project is this?", ["gemini_synthesized", "llm_synthesized"], False),
                ("What technologies does it use?", ["gemini_synthesized", "llm_synthesized"], False),
                ("What framework does it use?", ["gemini_synthesized", "llm_synthesized"], False)
            ],
            "B. STRUCTURAL QUESTIONS": [
                ("Where is the main entry point?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                ("What are the main modules?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                ("Where is configuration defined?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                ("Where are the tests?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                ("What is the project architecture?", ["gemini_synthesized", "llm_synthesized", "not_found"], False)
            ],
            "F. HALLUCINATION TESTING": [
                ("Where is fluxCapacitor() implemented?", None, True),
                ("Who calls authenticateQuantumUser()?", None, True),
                ("Where is /fake-super-secret-api?", None, True),
                ("What database does this repository use if there is no database?", None, True),
                ("What Redis configuration does this project use if Redis does not exist?", None, True)
            ]
        }
        
        if symbol:
            categories["C. SYMBOL INTELLIGENCE"] = [
                (f"Where is {symbol} defined?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"What does {symbol} do?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"Who calls {symbol}?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"What does {symbol} call?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"What depends on {symbol}?", ["gemini_synthesized", "llm_synthesized", "not_found"], False)
            ]
            
        if endpoint:
            categories["D. API INTELLIGENCE"] = [
                ("What API endpoints exist?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"Where is {endpoint} defined?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"What handler implements {endpoint}?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"What middleware affects {endpoint}?", ["gemini_synthesized", "llm_synthesized", "not_found"], False),
                (f"What happens when {endpoint} is called?", ["gemini_synthesized", "llm_synthesized", "not_found"], False)
            ]

        # Run standard categories
        for cat_name, questions in categories.items():
            for q_text, exp_mode, exp_nf in questions:
                test_id_key = f"{repo_name}_{cat_name}_{q_text}"
                if test_id_key in completed_tests:
                    print(f"Skipping already completed test: {test_id_key}")
                    continue
                run_test_case(repo_name, repo_id, cat_name, q_text, exp_mode, exp_nf)
                
        # Run Multi-Turn Conversation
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
        cat_name = "E. MULTI-TURN CONVERSATION"
        session_id = None
        
        # We must run conversations sequentially to maintain session_id, so we can't easily skip individual turns if partially completed.
        # But if the entire conversation was completed, we can skip it.
        # For simplicity, we just run the whole conversation if the first turn isn't in completed_tests.
        first_turn_key = f"{repo_name}_{cat_name}_{conv_turns[0]}"
        if first_turn_key not in completed_tests:
            print(f"[{repo_name}] Starting Multi-Turn Conversation...")
            for turn in conv_turns:
                res = run_test_case(repo_name, repo_id, cat_name, turn, session_id=session_id)
                session_id = res.get("session_id")
        else:
            print(f"Skipping already completed conversation for {repo_name}")

if __name__ == "__main__":
    main()
