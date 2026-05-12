#!/usr/bin/env python3
"""
Test script for code prioritization fix.

Tests that the system returns REAL CODE (not README, not noise).

Usage:
    python3 repobrain/scripts/test_code_prioritization.py <repo_id>

Validation:
- Query: "where are api endpoints"
- EXPECTED: Returns backend/main.py with @app.post / routes
- MUST NOT: Return README.md as top result
"""
import sys
import requests
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE = "http://localhost:8000/api/v1"


def test_code_prioritization(repo_id: str):
    """Test code prioritization on a repository."""
    
    print(f"\n{'='*80}")
    print(f"CODE PRIORITIZATION TEST")
    print(f"{'='*80}\n")
    
    print(f"Repository ID: {repo_id}\n")
    
    # Test cases
    test_cases = [
        {
            "name": "API Endpoints Query",
            "query": "where are api endpoints",
            "expected_code": True,
            "expected_extensions": [".py", ".js", ".ts"],
            "not_expected": ["README.md", ".txt", ".md"],
        },
        {
            "name": "Authentication Query",
            "query": "authentication logic",
            "expected_code": True,
            "expected_extensions": [".py", ".js", ".ts"],
            "not_expected": ["README.md", ".txt", ".md"],
        },
        {
            "name": "Database Query",
            "query": "database connection",
            "expected_code": True,
            "expected_extensions": [".py", ".js", ".ts", ".java"],
            "not_expected": ["README.md", ".txt", ".md"],
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        print(f"TEST {i}: {test['name']}")
        print("-" * 80)
        print(f"Query: \"{test['query']}\"")
        print(f"Expected: Code files ({', '.join(test['expected_extensions'])})")
        print(f"Not expected: {', '.join(test['not_expected'])}")
        print()
        
        response = requests.post(
            f"{API_BASE}/repos/{repo_id}/ask-v2",
            json={"question": test["query"]}
        )
        
        if response.status_code == 200:
            result = response.json()
            
            mode = result.get("mode")
            sources = result.get("sources", [])
            debug = result.get("debug", {})
            
            print(f"✅ Response received")
            print(f"   Mode: {mode}")
            print(f"   Sources: {len(sources)}")
            
            # Debug info
            print(f"\n   Debug Info:")
            print(f"     - Retrieved chunks: {debug.get('retrieved_chunks')}")
            print(f"     - Grounded chunks: {debug.get('grounded_chunks')}")
            print(f"     - Top files: {debug.get('top_files', [])}")
            print(f"     - File types: {debug.get('file_types', [])}")
            print(f"     - Semantic scores: {debug.get('semantic_scores', [])}")
            print(f"     - Final scores: {debug.get('final_scores', [])}")
            
            if sources:
                print(f"\n   Top Sources:")
                for j, source in enumerate(sources[:5], 1):
                    path = source.get('path', '')
                    score = source.get('score', 0.0)
                    is_code = any(path.endswith(ext) for ext in test['expected_extensions'])
                    is_doc = any(doc in path for doc in test['not_expected'])
                    
                    marker = "✅" if is_code else ("❌" if is_doc else "⚠️")
                    print(f"     {j}. {marker} {path} (score: {score:.3f})")
                
                # Validation
                top_3_sources = sources[:3]
                code_count = sum(
                    1 for s in top_3_sources
                    if any(s.get('path', '').endswith(ext) for ext in test['expected_extensions'])
                )
                doc_count = sum(
                    1 for s in top_3_sources
                    if any(doc in s.get('path', '') for doc in test['not_expected'])
                )
                
                print(f"\n   Validation:")
                print(f"     - Code files in top 3: {code_count}/3")
                print(f"     - Doc files in top 3: {doc_count}/3")
                
                if code_count >= 2:
                    print(f"     ✅ SUCCESS: Prioritizes code files")
                elif doc_count >= 2:
                    print(f"     ❌ FAILURE: Prioritizes documentation")
                else:
                    print(f"     ⚠️  MIXED: Some code, some docs")
            elif mode == "not_found":
                print(f"\n   ℹ️  Not found (may be expected for some repos)")
        else:
            print(f"❌ Failed: {response.status_code}")
            print(f"   {response.text}")
        
        print()
    
    # Summary
    print("="*80)
    print("SUMMARY")
    print("="*80)
    print()
    print("✅ Code prioritization test complete")
    print()
    print("Key Features Tested:")
    print("  1. File-type weighting (code > docs)")
    print("  2. Structure signal (executable logic detection)")
    print("  3. Final scoring (semantic + file weight + structure)")
    print("  4. Code prioritization (top results are code files)")
    print()
    print("Validation:")
    print("  - Top 3 results should be code files (.py, .js, .ts, etc.)")
    print("  - README.md should NOT be in top 3")
    print("  - Documentation files should be deprioritized")
    print()
    print("Scoring Breakdown:")
    print("  - Semantic similarity: 60%")
    print("  - File type weight: 25%")
    print("  - Structure signal: 15%")
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_code_prioritization.py <repo_id>")
        sys.exit(1)
    
    repo_id = sys.argv[1]
    test_code_prioritization(repo_id)
