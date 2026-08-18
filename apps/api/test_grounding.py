import os
import time
import requests
import sys
from typing import List, Dict

API_URL = "http://localhost:8000/api/v1"

QUESTIONS = [
    {
        "query": "Where is the main FastAPI application class defined?",
        "expected_file": "fastapi/applications.py"
    },
    {
        "query": "Which file implements the FastAPI BackgroundTasks class?",
        "expected_file": "fastapi/background.py"
    },
    {
        "query": "Where is the CLI (command line interface) entrypoint for FastAPI?",
        "expected_file": "fastapi/cli.py"
    },
    {
        "query": "Where are the default exception handlers for FastAPI defined?",
        "expected_file": "fastapi/exception_handlers.py"
    },
    {
        "query": "Where is the custom HTTPException class defined?",
        "expected_file": "fastapi/exceptions.py"
    },
    {
        "query": "Which file handles JSON encoders for Pydantic models?",
        "expected_file": "fastapi/encoders.py"
    },
    {
        "query": "Where are the dependency injection utilities (e.g., solve_dependencies) located?",
        "expected_file": "fastapi/dependencies/utils.py"
    },
    {
        "query": "Where is the run_in_threadpool concurrency utility defined?",
        "expected_file": "fastapi/concurrency.py"
    },
    {
        "query": "What file provides the State class for storing arbitrary application state?",
        "expected_file": "fastapi/datastructures.py"
    },
    {
        "query": "Where is the Dependable model class defined?",
        "expected_file": "fastapi/dependencies/models.py"
    }
]

def get_fastapi_repo_id() -> str:
    res = requests.get(f"{API_URL}/repos")
    res.raise_for_status()
    data = res.json()
    repos = data.get("items", [])
    for r in repos:
        if r["name"].lower() == "fastapi":
            return r["id"]
    return None

def test_grounding():
    print("========================================")
    print("REPOBRAIN - FUNCTIONAL GROUNDING TEST")
    print("========================================")
    
    repo_id = get_fastapi_repo_id()
    if not repo_id:
        print("[ERROR] FastAPI repository not found in database. Make sure to index it first.")
        sys.exit(1)
        
    print(f"Target Repo ID: {repo_id}")
    
    success_count = 0
    total = len(QUESTIONS)
    
    for i, q in enumerate(QUESTIONS):
        print(f"\n[{i+1}/{total}] Question: {q['query']}")
        try:
            res = requests.post(f"{API_URL}/repos/{repo_id}/ask", json={"question": q["query"]})
            res.raise_for_status()
            data = res.json()
            
            citations = data.get("citations", [])
            expected = q["expected_file"]
            
            found = False
            for citation in citations:
                # the citation can be just a path string if it's from the verified list
                if isinstance(citation, str) and expected in citation:
                    found = True
                    break
                # or a dict if it's from the raw list
                elif isinstance(citation, dict) and expected in citation.get("file_path", ""):
                    found = True
                    break
            
            if found:
                print(f"  [PASS] Found '{expected}' in citations.")
                success_count += 1
            else:
                print(f"  [FAIL] Expected '{expected}', but got citations:")
                print(f"         {citations}")
                print(f"         Answer: {data.get('answer')}")
        except Exception as e:
            print(f"  [ERROR] Request failed: {e}")
            
    print("\n========================================")
    print(f"RESULT: {success_count} / {total} Passed")
    print("========================================")
    
    if success_count < total:
        sys.exit(1)

if __name__ == "__main__":
    test_grounding()
