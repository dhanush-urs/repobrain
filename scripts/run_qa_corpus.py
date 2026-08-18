import requests
import time
import sys
import json
import os

BASE_URL = "http://localhost:8000/api/v1"

REPOSITORIES = [
    # 1. Python / Flask
    {"url": "https://github.com/pallets/flask", "name": "flask"},
    # 2. Python / FastAPI (small starter)
    {"url": "https://github.com/tiangolo/full-stack-fastapi-template", "name": "fastapi-template"},
    # 3. Go (web framework)
    {"url": "https://github.com/gin-gonic/gin", "name": "gin"},
    # 4. JavaScript / Node.js
    {"url": "https://github.com/expressjs/express", "name": "express"},
    # 5. TypeScript / React
    {"url": "https://github.com/facebook/react", "name": "react"}, # Might be too big, let's use a smaller one
    # Let's replace react with something smaller
    {"url": "https://github.com/remix-run/react-router", "name": "react-router"},
    # 6. Java / Spring
    {"url": "https://github.com/spring-projects/spring-petclinic", "name": "spring-petclinic"},
    # 7. Rust
    {"url": "https://github.com/tokio-rs/axum", "name": "axum"},
    # 8. Ruby
    {"url": "https://github.com/sinatra/sinatra", "name": "sinatra"},
    # 9. PHP
    {"url": "https://github.com/laravel/laravel", "name": "laravel"},
    # 10. C#
    {"url": "https://github.com/dotnet/AspNetCore.Docs", "name": "aspnetcore-docs"},
]

# Let's pick smaller repos to ensure they finish ingesting in a reasonable time.
SMALL_REPOSITORIES = [
    {"url": "https://github.com/tiangolo/fastapi-microservices", "name": "fastapi-micro"},
    {"url": "https://github.com/expressjs/express", "name": "express"},
    {"url": "https://github.com/spring-projects/spring-petclinic", "name": "petclinic"},
    {"url": "https://github.com/gin-gonic/gin", "name": "gin"},
    {"url": "https://github.com/sinatra/sinatra", "name": "sinatra"},
    {"url": "https://github.com/laravel/framework", "name": "laravel"},
    {"url": "https://github.com/pallets/werkzeug", "name": "werkzeug"},
    {"url": "https://github.com/julienschmidt/httprouter", "name": "httprouter"},
    {"url": "https://github.com/sveltejs/svelte", "name": "svelte"},
    {"url": "https://github.com/vuejs/core", "name": "vue-core"},
]

GROUND_TRUTH_QUERIES = [
    "What does this repository do?",
    "What framework is this?",
    "How does the routing work?",
    "Where is the main entry point?",
    "Explain the architecture.",
]

def ingest_repo(url):
    print(f"Ingesting {url}...")
    try:
        r = requests.post(f"{BASE_URL}/repos", json={"repo_url": url})
        r.raise_for_status()
        return r.json()["id"]
    except Exception as e:
        print(f"Failed to ingest {url}: {e}")
        return None

def wait_for_ingestion(repo_id, timeout=600):
    start = time.time()
    while time.time() - start < timeout:
        try:
            r = requests.get(f"{BASE_URL}/repos/{repo_id}")
            r.raise_for_status()
            data = r.json()
            status = data.get("status")
            print(f"  Status: {status} ({data.get('current_stage')})")
            if status == "embedded":
                return True
            if status == "failed":
                print(f"  Failed! Reason: {data.get('failure_reason')}")
                return False
        except Exception as e:
            print(f"  Error checking status: {e}")
        time.sleep(10)
    print("  Timeout waiting for ingestion.")
    return False

def test_queries(repo_id):
    results = {}
    for q in GROUND_TRUTH_QUERIES:
        print(f"  Query: {q}")
        try:
            r = requests.post(f"{BASE_URL}/repos/{repo_id}/ask", json={"question": q, "top_k": 8})
            if r.status_code == 200:
                data = r.json()
                results[q] = {
                    "status": "success",
                    "mode": data.get("mode"),
                    "citations": len(data.get("citations", [])),
                    "answer_preview": data.get("answer", "")[:100] + "..."
                }
            else:
                results[q] = {"status": "error", "code": r.status_code, "text": r.text}
        except Exception as e:
            results[q] = {"status": "exception", "error": str(e)}
    return results

def main():
    qa_results = {}
    for repo in SMALL_REPOSITORIES[:3]: # Testing 3 repos first to save time, then scale up
        repo_id = ingest_repo(repo["url"])
        if not repo_id:
            continue
        
        success = wait_for_ingestion(repo_id)
        if success:
            print(f"Successfully ingested {repo['name']}. Testing queries...")
            res = test_queries(repo_id)
            qa_results[repo["name"]] = {"ingestion": "success", "queries": res}
        else:
            qa_results[repo["name"]] = {"ingestion": "failed"}

    os.makedirs("docs/QA", exist_ok=True)
    with open("docs/QA/qa_results.json", "w") as f:
        json.dump(qa_results, f, indent=2)
    print("QA run complete. Results saved to docs/QA/qa_results.json")

if __name__ == "__main__":
    main()
