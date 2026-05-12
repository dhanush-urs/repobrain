#!/usr/bin/env python3
"""
Test script for Graph Priority Fix.

CRITICAL TESTS: Ensures graph results are ALWAYS preferred over "not_found".

Usage:
    python3 repobrain/scripts/test_graph_priority.py <repo_id>

Validation:
- Graph results MUST be returned if ANY edges exist
- Human-readable answers MUST be generated
- "not_found" ONLY if BOTH graph AND RAG are empty
- Debug output MUST show graph_hits, rag_hits, used
"""
import sys
import requests
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE = "http://localhost:8000/api/v1"


def test_graph_priority(repo_id: str):
    """Test that graph results are always preferred."""
    
    print(f"\n{'='*80}")
    print(f"GRAPH PRIORITY FIX TEST")
    print(f"{'='*80}\n")
    
    print(f"Repository ID: {repo_id}\n")
    
    # Test cases
    test_cases = [
        {
            "name": "API Endpoints (CRITICAL)",
            "query": "where are api endpoints",
            "expected_mode": "graph",
            "must_have": ["endpoint", "route", "function"],
            "must_not_have": ["not found", "no api routes"],
        },
        {
            "name": "Execution Flow (CRITICAL)",
            "query": "execution flow",
            "expected_mode": "graph",
            "must_have": ["→", "function", "()"],
            "must_not_have": ["not found", "no execution"],
        },
        {
            "name": "Dependencies (CRITICAL)",
            "query": "what imports database",
            "expected_mode": "graph",
            "must_have": ["import", "file"],
            "must_not_have": ["not found", "no import"],
        },
        {
            "name": "Show Routes",
            "query": "show me all routes",
            "expected_mode": "graph",
            "must_have": ["endpoint", "route"],
            "must_not_have": ["not found"],
        },
        {
            "name": "Call Chain",
            "query": "call chain from main",
            "expected_mode": "graph",
            "must_have": ["→", "function"],
            "must_not_have": ["not found"],
        },
    ]
    
    passed = 0
    failed = 0
    
    for i, test in enumerate(test_cases, 1):
        print(f"TEST {i}: {test['name']}")
        print("-" * 80)
        print(f"Query: \"{test['query']}\"")
        print(f"Expected Mode: {test['expected_mode']}")
        print()
        
        response = requests.post(
            f"{API_BASE}/repos/{repo_id}/ask-v2",
            json={
                "question": test["query"],
                "use_graph": True,
            }
        )
        
        if response.status_code == 200:
            result = response.json()
            
            mode = result.get("mode")
            answer = result.get("answer", "")
            sources = result.get("sources", [])
            debug = result.get("debug", {})
            
            graph_hits = debug.get("graph_hits", 0)
            rag_hits = debug.get("rag_hits", 0)
            used = debug.get("used", "unknown")
            
            print(f"✅ Response received")
            print(f"   Mode: {mode}")
            print(f"   Used: {used}")
            print(f"   Graph Hits: {graph_hits}")
            print(f"   RAG Hits: {rag_hits}")
            print(f"   Sources: {len(sources)}")
            print()
            
            # Validation checks
            checks_passed = 0
            checks_total = 0
            
            # Check 1: Mode should be graph or hybrid (NOT not_found)
            checks_total += 1
            if mode in ("graph", "hybrid"):
                print(f"     ✅ Mode is {mode} (not 'not_found')")
                checks_passed += 1
            else:
                print(f"     ❌ Mode is {mode} (expected graph or hybrid)")
            
            # Check 2: Answer should not be empty or "not found"
            checks_total += 1
            answer_lower = answer.lower()
            if answer and "not found" not in answer_lower:
                print(f"     ✅ Answer is not 'not found'")
                checks_passed += 1
            else:
                print(f"     ❌ Answer is empty or 'not found'")
            
            # Check 3: Must have required keywords
            checks_total += 1
            has_required = any(keyword in answer_lower for keyword in test["must_have"])
            if has_required:
                print(f"     ✅ Answer contains required keywords")
                checks_passed += 1
            else:
                print(f"     ❌ Answer missing required keywords: {test['must_have']}")
            
            # Check 4: Must NOT have forbidden keywords
            checks_total += 1
            has_forbidden = any(keyword in answer_lower for keyword in test["must_not_have"])
            if not has_forbidden:
                print(f"     ✅ Answer does not contain forbidden keywords")
                checks_passed += 1
            else:
                print(f"     ❌ Answer contains forbidden keywords: {test['must_not_have']}")
            
            # Check 5: Debug info present
            checks_total += 1
            if graph_hits >= 0 and rag_hits >= 0 and used != "unknown":
                print(f"     ✅ Debug info complete")
                checks_passed += 1
            else:
                print(f"     ❌ Debug info incomplete")
            
            # Check 6: Sources present (if graph mode)
            if mode == "graph":
                checks_total += 1
                if sources:
                    print(f"     ✅ Sources present ({len(sources)} sources)")
                    checks_passed += 1
                else:
                    print(f"     ⚠️  No sources (may be OK if graph is empty)")
            
            # Show answer preview
            print(f"\n   Answer Preview:")
            print(f"     {answer[:300]}...")
            
            # Test result
            if checks_passed == checks_total:
                print(f"\n   ✅ TEST PASSED ({checks_passed}/{checks_total} checks)")
                passed += 1
            else:
                print(f"\n   ❌ TEST FAILED ({checks_passed}/{checks_total} checks)")
                failed += 1
            
        else:
            print(f"❌ Request failed: {response.status_code}")
            print(f"   {response.text}")
            failed += 1
        
        print()
    
    # Summary
    print("="*80)
    print("SUMMARY")
    print("="*80)
    print()
    print(f"Tests Passed: {passed}/{len(test_cases)}")
    print(f"Tests Failed: {failed}/{len(test_cases)}")
    print()
    
    if passed == len(test_cases):
        print("✅ ALL TESTS PASSED")
        print()
        print("Graph Priority Fix is working correctly:")
        print("  ✅ Graph results are returned when available")
        print("  ✅ Human-readable answers are generated")
        print("  ✅ 'not_found' only when both graph and RAG are empty")
        print("  ✅ Debug output shows graph_hits, rag_hits, used")
    else:
        print("❌ SOME TESTS FAILED")
        print()
        print("Issues detected:")
        if failed > 0:
            print(f"  ❌ {failed} test(s) failed")
        print()
        print("Possible causes:")
        print("  - Graph not built (run: POST /api/v1/repos/{repo_id}/graph/sync)")
        print("  - No API routes in repository")
        print("  - No call edges extracted")
        print("  - Graph-RAG fusion not working correctly")
    
    print()


def check_graph_status(repo_id: str):
    """Check if graph is built and has edges."""
    
    print(f"\n{'='*80}")
    print(f"GRAPH STATUS CHECK")
    print(f"{'='*80}\n")
    
    response = requests.get(f"{API_BASE}/repos/{repo_id}/graph/summary")
    
    if response.status_code == 200:
        summary = response.json()
        
        node_count = summary.get('node_count', 0)
        edge_count = summary.get('edge_count', 0)
        edge_types = summary.get('edge_types', {})
        
        print(f"✅ Graph exists")
        print(f"   Nodes: {node_count}")
        print(f"   Edges: {edge_count}")
        print()
        print(f"   Edge Types:")
        for edge_type, count in edge_types.items():
            status = "✅" if count > 0 else "❌"
            print(f"     {status} {edge_type}: {count}")
        print()
        
        # Check if we have required edge types
        required = ['call', 'import', 'api']
        missing = [t for t in required if edge_types.get(t, 0) == 0]
        
        if not missing:
            print("✅ All required edge types present")
        else:
            print(f"⚠️  Missing edge types: {missing}")
            print(f"   Graph may need rebuilding")
        
        return edge_count > 0
    else:
        print(f"❌ Failed to get graph summary: {response.status_code}")
        print(f"   Graph may not be built")
        print()
        print(f"   Run: POST /api/v1/repos/{repo_id}/graph/sync")
        return False


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_graph_priority.py <repo_id>")
        sys.exit(1)
    
    repo_id = sys.argv[1]
    
    # Check graph status first
    has_graph = check_graph_status(repo_id)
    
    if not has_graph:
        print("\n⚠️  WARNING: Graph may not be built or is empty")
        print("   Tests may fail if graph has no edges")
        print()
        response = input("Continue anyway? (y/n): ")
        if response.lower() != 'y':
            sys.exit(0)
    
    # Run priority tests
    test_graph_priority(repo_id)
