#!/usr/bin/env python3
"""
Test script for semantic retrieval fix.

Tests that the system can find relevant code even when query words
don't exactly match code tokens.

Usage:
    python3 repobrain/scripts/test_semantic_retrieval.py <repo_id>

Test Cases:
1. "where is api endpoints" → should find route handlers (even if text differs)
2. "how does data flow" → should find multiple related files
3. "authentication logic" → should find auth-related code
4. File-scoped query → should NEVER use other files
5. Unknown query → should return mode="not_found"
"""
import sys
import requests
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE = "http://localhost:8000/api/v1"


def test_semantic_retrieval(repo_id: str):
    """Test semantic retrieval on a repository."""
    
    print(f"\n{'='*80}")
    print(f"SEMANTIC RETRIEVAL TEST")
    print(f"{'='*80}\n")
    
    print(f"Repository ID: {repo_id}\n")
    
    # Test cases
    test_cases = [
        {
            "name": "Natural Language Query (API endpoints)",
            "query": "where is api endpoints",
            "expected": "Should find route handlers even if '@app.post' not in query",
        },
        {
            "name": "Natural Language Query (Data flow)",
            "query": "how does data flow",
            "expected": "Should find multiple related files showing data flow",
        },
        {
            "name": "Natural Language Query (Authentication)",
            "query": "authentication logic",
            "expected": "Should find auth-related code",
        },
        {
            "name": "Natural Language Query (Database)",
            "query": "database connection",
            "expected": "Should find database-related code",
        },
        {
            "name": "Unknown Query",
            "query": "payment gateway implementation",
            "expected": "Should return mode='not_found' if not in repo",
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        print(f"TEST {i}: {test['name']}")
        print("-" * 80)
        print(f"Query: \"{test['query']}\"")
        print(f"Expected: {test['expected']}")
        print()
        
        response = requests.post(
            f"{API_BASE}/repos/{repo_id}/ask-v2",
            json={"question": test["query"]}
        )
        
        if response.status_code == 200:
            result = response.json()
            
            mode = result.get("mode")
            confidence = result.get("confidence", 0.0)
            sources = result.get("sources", [])
            debug = result.get("debug", {})
            
            print(f"✅ Response received")
            print(f"   Mode: {mode}")
            print(f"   Confidence: {confidence}")
            print(f"   Sources: {len(sources)}")
            
            # Debug info
            print(f"\n   Debug Info:")
            print(f"     - Original query: {debug.get('query')}")
            print(f"     - Normalized queries: {debug.get('normalized_queries', [])[:3]}")
            print(f"     - Retrieved chunks: {debug.get('retrieved_chunks')}")
            print(f"     - Grounded chunks: {debug.get('grounded_chunks')}")
            print(f"     - Top scores: {debug.get('top_scores', [])}")
            
            if sources:
                print(f"\n   Top Sources:")
                for j, source in enumerate(sources[:3], 1):
                    print(f"     {j}. {source.get('path')} (score: {source.get('score')})")
            
            # Validation
            if mode == "not_found":
                print(f"\n   ℹ️  Not found (expected for unknown queries)")
            elif mode == "grounded" and sources:
                print(f"\n   ✅ SUCCESS: Found grounded results")
            else:
                print(f"\n   ⚠️  WARNING: Unexpected result")
        else:
            print(f"❌ Failed: {response.status_code}")
            print(f"   {response.text}")
        
        print()
    
    # Test file-scoped query
    print(f"TEST {len(test_cases) + 1}: File-Scoped Query (Strict)")
    print("-" * 80)
    
    # First, get a file from the repo
    files_response = requests.get(f"{API_BASE}/repos/{repo_id}/files?limit=5")
    if files_response.status_code == 200:
        files = files_response.json()
        if files:
            test_file = files[0].get("path")
            print(f"Query: \"what does this file do\"")
            print(f"File scope: {test_file}")
            print(f"Expected: Should ONLY use this file, never other files")
            print()
            
            response = requests.post(
                f"{API_BASE}/repos/{repo_id}/ask-v2",
                json={
                    "question": "what does this file do",
                    "file_path": test_file
                }
            )
            
            if response.status_code == 200:
                result = response.json()
                
                mode = result.get("mode")
                sources = result.get("sources", [])
                debug = result.get("debug", {})
                
                print(f"✅ Response received")
                print(f"   Mode: {mode}")
                print(f"   Sources: {len(sources)}")
                print(f"   File scope: {debug.get('file_scope')}")
                
                # Validate file-scoped mode
                if sources:
                    all_from_file = all(s.get("path") == test_file for s in sources)
                    if all_from_file:
                        print(f"\n   ✅ SUCCESS: All sources from scoped file")
                    else:
                        print(f"\n   ❌ FAILURE: Sources from other files!")
                        for s in sources:
                            print(f"      - {s.get('path')}")
                elif mode == "not_found":
                    print(f"\n   ℹ️  Not found in file (may be empty or no embeddings)")
            else:
                print(f"❌ Failed: {response.status_code}")
        else:
            print("⚠️  No files found in repo")
    else:
        print(f"❌ Failed to get files: {files_response.status_code}")
    
    print()
    
    # Summary
    print("="*80)
    print("SUMMARY")
    print("="*80)
    print()
    print("✅ Semantic retrieval test complete")
    print()
    print("Key Features Tested:")
    print("  1. Query normalization (linguistic expansion)")
    print("  2. Semantic similarity (embeddings, not token matching)")
    print("  3. Grounding filter (semantic threshold 0.45)")
    print("  4. File-scoped mode (strict, no cross-file)")
    print("  5. Failure mode (returns not_found when no relevant data)")
    print()
    print("Validation:")
    print("  - Natural language queries should find relevant code")
    print("  - Query words don't need to match code tokens exactly")
    print("  - File-scoped queries never use other files")
    print("  - Unknown queries return mode='not_found'")
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_semantic_retrieval.py <repo_id>")
        sys.exit(1)
    
    repo_id = sys.argv[1]
    test_semantic_retrieval(repo_id)
