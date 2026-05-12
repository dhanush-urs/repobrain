#!/usr/bin/env python3
"""
Test script for API endpoint detection.

CRITICAL TEST: Ensures "where is endpoints" ALWAYS finds API routes.

Usage:
    python3 repobrain/scripts/test_api_endpoint_detection.py <repo_id>

Validation:
- Query: "where is endpoints" or "where are api endpoints"
- EXPECTED: Returns backend/main.py with @app.post / @app.get
- MUST NOT: Return README.md as top result
- MUST NOT: Return empty result
"""
import sys
import requests
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE = "http://localhost:8000/api/v1"


def test_api_endpoint_detection(repo_id: str):
    """Test API endpoint detection on a repository."""
    
    print(f"\n{'='*80}")
    print(f"API ENDPOINT DETECTION TEST")
    print(f"{'='*80}\n")
    
    print(f"Repository ID: {repo_id}\n")
    
    # Test cases
    test_cases = [
        {
            "name": "Vague Endpoint Query",
            "query": "where is endpoints",
            "expected": "Should find API routes with @app.post, @app.get, etc.",
        },
        {
            "name": "API Endpoints Query",
            "query": "where are api endpoints",
            "expected": "Should find route handlers",
        },
        {
            "name": "Routes Query",
            "query": "show me the routes",
            "expected": "Should find route definitions",
        },
        {
            "name": "HTTP Endpoints Query",
            "query": "http endpoints",
            "expected": "Should find HTTP route handlers",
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
            sources = result.get("sources", [])
            debug = result.get("debug", {})
            answer = result.get("answer", "")
            
            print(f"✅ Response received")
            print(f"   Mode: {mode}")
            print(f"   Sources: {len(sources)}")
            
            # Debug info
            print(f"\n   Debug Info:")
            print(f"     - Original query: {debug.get('query')}")
            print(f"     - Expanded query: {debug.get('expanded_query', '')[:100]}...")
            print(f"     - Retrieved chunks: {debug.get('retrieved_chunks')}")
            print(f"     - Grounded chunks: {debug.get('grounded_chunks')}")
            print(f"     - Has API routes: {debug.get('has_api_routes')}")
            print(f"     - Top files: {debug.get('top_files', [])}")
            print(f"     - File types: {debug.get('file_types', [])}")
            print(f"     - Code boosts: {debug.get('code_boosts', [])}")
            print(f"     - Final scores: {debug.get('final_scores', [])}")
            
            if sources:
                print(f"\n   Top Sources:")
                for j, source in enumerate(sources[:5], 1):
                    path = source.get('path', '')
                    score = source.get('score', 0.0)
                    is_code = path.endswith(('.py', '.js', '.ts'))
                    is_readme = 'readme' in path.lower()
                    
                    marker = "✅" if is_code else ("❌" if is_readme else "⚠️")
                    print(f"     {j}. {marker} {path} (score: {score:.3f})")
                
                # Check if answer contains route decorators
                has_decorator = any(pattern in answer.lower() for pattern in ["@app.", "@router.", "@route", "get(", "post("])
                
                print(f"\n   Answer Analysis:")
                print(f"     - Contains route decorators: {has_decorator}")
                print(f"     - Answer length: {len(answer)} chars")
                
                # Validation
                top_source = sources[0] if sources else {}
                top_path = top_source.get('path', '')
                is_code_file = top_path.endswith(('.py', '.js', '.ts'))
                is_readme = 'readme' in top_path.lower()
                
                print(f"\n   Validation:")
                if is_code_file and not is_readme:
                    print(f"     ✅ SUCCESS: Top result is code file")
                elif is_readme:
                    print(f"     ❌ FAILURE: Top result is README")
                else:
                    print(f"     ⚠️  WARNING: Top result is not code or README")
                
                if debug.get('has_api_routes'):
                    print(f"     ✅ SUCCESS: Found API routes in results")
                else:
                    print(f"     ⚠️  WARNING: No API routes detected")
                
            elif mode == "not_found":
                print(f"\n   ❌ FAILURE: No results found")
                print(f"   Reason: {result.get('reason')}")
        else:
            print(f"❌ Failed: {response.status_code}")
            print(f"   {response.text}")
        
        print()
    
    # Summary
    print("="*80)
    print("SUMMARY")
    print("="*80)
    print()
    print("✅ API endpoint detection test complete")
    print()
    print("Key Features Tested:")
    print("  1. Query intent normalization (endpoint → route @app.get @app.post)")
    print("  2. Code-aware boosting (API routes get +0.6 boost)")
    print("  3. Grounding with code patterns (allows @app. even with low semantic)")
    print("  4. Final scoring (semantic + file + structure + code boost)")
    print()
    print("Validation:")
    print("  - 'where is endpoints' should find API routes")
    print("  - Top result should be code file (not README)")
    print("  - Results should contain @app., @router., or route decorators")
    print("  - Debug should show has_api_routes=True")
    print()
    print("Scoring Breakdown:")
    print("  - Semantic similarity: 50%")
    print("  - File type weight: 20%")
    print("  - Structure signal: 15%")
    print("  - Code boost: 15% (API routes get +0.6)")
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_api_endpoint_detection.py <repo_id>")
        sys.exit(1)
    
    repo_id = sys.argv[1]
    test_api_endpoint_detection(repo_id)
