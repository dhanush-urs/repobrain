import requests
import json
import sys

API_URL = "http://localhost:8000/api/v1"

def test_agent(repo_id, endpoint, expected_fields):
    r = requests.get(f"{API_URL}/repos/{repo_id}/{endpoint}")
    if r.status_code != 200:
        return {"status": "FAIL", "error": f"HTTP {r.status_code}"}
        
    data = r.json()
    for field in expected_fields:
        if field not in data:
            return {"status": "FAIL", "error": f"Missing field {field}"}
            
    return {"status": "PASS", "data": data}

def main():
    with open("scripts/qa/ground_truth.json", "r") as f:
        ground_truth = json.load(f)
        
    results = []
    
    for repo in ground_truth:
        repo_name = repo["repository_name"]
        
        # Get repo id
        r = requests.get(f"{API_URL}/repos")
        repos = r.json().get("items", [])
        target = next((r for r in repos if f"{r.get('owner', '')}/{r.get('name', '')}" == repo_name), None)
        
        if not target or target["status"] not in ["ready", "embedded"]:
            continue
            
        repo_id = target["id"]
        
        print(f"Testing agents for {repo_name}...")
        
        # Test Architecture Agent
        arch = test_agent(repo_id, "agents/architecture", ["framework", "language", "patterns"])
        
        # Test Domain Agent
        domain = test_agent(repo_id, "agents/domain", ["domain", "purpose", "keywords"])
        
        # Test Health Agent
        health = test_agent(repo_id, "agents/health", ["status", "issues"])
        
        # Test Impact Agent
        # First we need a symbol
        r = requests.get(f"{API_URL}/repos/{repo_id}/graph/nodes")
        nodes = r.json().get("nodes", [])
        symbol = None
        for n in nodes:
            if n.get("type") in ["Class", "Function"]:
                symbol = n.get("name")
                break
                
        if symbol:
            impact = test_agent(repo_id, f"agents/impact?symbol={symbol}", ["impact_score", "affected_files"])
        else:
            impact = {"status": "SKIP", "error": "No symbols found"}
            
        results.append({
            "repo": repo_name,
            "architecture": arch["status"],
            "domain": domain["status"],
            "health": health["status"],
            "impact": impact["status"]
        })
        
    with open("scripts/qa/qa_agents_results.json", "w") as f:
        json.dump(results, f, indent=2)
        
    print("Agent testing complete!")

if __name__ == "__main__":
    main()
