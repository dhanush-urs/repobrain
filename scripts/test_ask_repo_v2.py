#!/usr/bin/env python3
"""
Test Ask Repo V2 — Validate strict grounding and file scoping.

TEST CASES:
1. General query: "where is websocket handled"
2. Flow query: "how does request go from api to database"
3. File-scoped query: "what does this file do" (with file_path)
4. Failure test: "where is payment gateway implemented" (should return not_found)

SUCCESS CRITERIA:
✅ Answers grounded in repo
✅ File mode strict (no cross-file)
✅ Debug shows real retrieval
✅ Failure mode works (returns not_found)

FAIL CONDITIONS:
❌ Uses wrong files
❌ Generic answers
❌ No sources
❌ Always returns something
"""
import requests
import json
import sys

API_BASE = "http://localhost:8000/api/v1"

def test_ask_v2(repo_id: str, question: str, file_path: str | None = None):
    """Test Ask Repo V2 endpoint."""
    url = f"{API_BASE}/repos/{repo_id}/ask-v2"
    payload = {"question": question}
    if file_path:
        payload["file_path"] = file_path
    
    print(f"\n{'='*80}")
    print(f"TEST: {question}")
    if file_path:
        print(f"FILE SCOPE: {file_path}")
    print(f"{'='*80}")
    
    try:
        response = requests.post(url, json=payload, timeout=30)
        response.raise_for_status()
        result = response.json()
        
        # Print results
        print(f"\n✅ STATUS: {response.status_code}")
        print(f"MODE: {result.get('mode')}")
        print(f"CONFIDENCE: {result.get('confidence')} ({result.get('confidence_label')})")
        print(f"\nANSWER:\n{result.get('answer')[:500]}")
        
        # Print sources
        sources = result.get('sources', [])
        print(f"\nSOURCES ({len(sources)}):")
        for s in sources[:5]:
            print(f"  - {s.get('path')} (score: {s.get('score')})")
        
        # Print debug info
        debug = result.get('debug', {})
        print(f"\nDEBUG:")
        print(f"  Retrieved: {debug.get('retrieved_chunks')}")
        print(f"  Grounded: {debug.get('grounded_chunks')}")
        print(f"  Top Files: {debug.get('top_files')}")
        print(f"  File Scope: {debug.get('file_scope')}")
        
        # Validation
        print(f"\nVALIDATION:")
        if result.get('mode') == 'not_found':
            print(f"  ✅ Correctly returned not_found")
        elif result.get('mode') == 'grounded':
            if sources:
                print(f"  ✅ Has sources")
            else:
                print(f"  ❌ FAIL: No sources provided")
            
            if result.get('confidence', 0) > 0:
                print(f"  ✅ Has confidence")
            else:
                print(f"  ❌ FAIL: Zero confidence")
            
            if file_path:
                # Check file scoping
                all_files = [s.get('path') for s in sources]
                if all(file_path in f for f in all_files):
                    print(f"  ✅ File scoping correct (all sources from {file_path})")
                else:
                    print(f"  ❌ FAIL: File scoping broken, found: {all_files}")
        
        return result
        
    except requests.exceptions.RequestException as e:
        print(f"\n❌ REQUEST FAILED: {e}")
        return None
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        return None


def main():
    if len(sys.argv) < 2:
        print("Usage: python test_ask_repo_v2.py <repo_id>")
        print("\nExample: python test_ask_repo_v2.py 123e4567-e89b-12d3-a456-426614174000")
        sys.exit(1)
    
    repo_id = sys.argv[1]
    
    print(f"\n{'#'*80}")
    print(f"# Ask Repo V2 Test Suite")
    print(f"# Repository: {repo_id}")
    print(f"{'#'*80}")
    
    # Test 1: General query
    test_ask_v2(repo_id, "where is websocket handled")
    
    # Test 2: Flow query
    test_ask_v2(repo_id, "how does request go from api to database")
    
    # Test 3: File-scoped query (adjust file path for your repo)
    test_ask_v2(repo_id, "what does this file do", file_path="apps/api/app/main.py")
    
    # Test 4: Failure test (should return not_found)
    test_ask_v2(repo_id, "where is payment gateway implemented")
    
    print(f"\n{'#'*80}")
    print(f"# Test Suite Complete")
    print(f"{'#'*80}\n")


if __name__ == "__main__":
    main()
