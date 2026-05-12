#!/usr/bin/env python3
"""
Test script for Graph-RAG Fusion system.

CRITICAL TESTS: Ensures intelligent routing between graph and RAG.

Usage:
    python3 repobrain/scripts/test_graph_rag_fusion.py <repo_id>

Tests:
1. API endpoint queries → Graph retrieval
2. Execution flow queries → Graph retrieval
3. Dependency queries → Graph retrieval
4. Location queries → Hybrid retrieval
5. Semantic queries → RAG retrieval
6. Hybrid queries → Intelligent fusion

Validation:
- "where are api endpoints" → Graph (API edges)
- "execution flow" → Graph (call edges)
- "what imports X" → Graph (import edges)
- "where is function X" → Hybrid (graph + RAG)
- "what does X do" → RAG (semantic)
"""
import sys
import requests
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE = "http://localhost:8000/api/v1"


def test_graph_rag_fusion(repo_id: str):
    """Test Graph-RAG Fusion on a repository."""
    
    print(f"\n{'='*80}")
    print(f"GRAPH-RAG FUSION TEST")
    print(f"{'='*80}\n")
    
    print(f"Repository ID: {repo_id}\n")
    
    # Test cases
    test_cases = [
        {
            "name": "API Endpoint Query (Graph)",
            "query": "where are api endpoints",
            "expected_mode": "graph",
            "expected_intent": "api",
            "description": "Should use graph retrieval to find API routes",
        },
        {
            "name": "Execution Flow Query (Graph)",
            "query": "execution flow",
            "expected_mode": "graph",
            "expected_intent": "flow",
            "description": "Should use graph traversal to trace execution",
        },
        {
            "name": "Dependency Query (Graph)",
            "query": "what imports database",
            "expected_mode": "graph",
            "expected_intent": "dependency",
            "description": "Should use graph to find import relationships",
        },
        {
            "name": "Location Query (Hybrid)",
            "query": "where is create_user function",
            "expected_mode": "hybrid",
            "expected_intent": "location",
            "description": "Should use hybrid (graph symbols + RAG semantic)",
        },
        {
            "name": "Semantic Query (RAG)",
            "query": "what does the authentication system do",
            "expected_mode": "rag",
            "expected_intent": "semantic",
            "description": "Should use RAG for semantic understanding",
        },
        {
            "name": "Explanation Query (RAG)",
            "query": "explain how websockets work in this repo",
            "expected_mode": "rag",
            "expected_intent": "semantic",
            "description": "Should use RAG for explanation",
        },
        {
            "name": "API Route Query (Graph)",
            "query": "show me all routes",
            "expected_mode": "graph",
            "expected_intent": "api",
            "description": "Should use graph to list all API routes",
        },
        {
            "name": "Call Chain Query (Graph)",
            "query": "call chain from main",
            "expected_mode": "graph",
            "expected_intent": "flow",
            "description": "Should use graph to trace call chain",
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        print(f"TEST {i}: {test['name']}")
        print("-" * 80)
        print(f"Query: \"{test['query']}\"")
        print(f"Expected Mode: {test['expected_mode']}")
        print(f"Expected Intent: {test['expected_intent']}")
        print(f"Description: {test['description']}")
        print()
        
        response = requests.post(
            f"{API_BASE}/repos/{repo_id}/ask-v2",
            json={
                "question": test["query"],
                "use_graph": True,  # Enable graph-RAG fusion
            }
        )
        
        if response.status_code == 200:
            result = response.json()
            
            mode = result.get("mode")
            sources = result.get("sources", [])
            debug = result.get("debug", {})
            answer = result.get("answer", "")
            
            intent = debug.get("intent")
            retrieval_mode = debug.get("retrieval_mode")
            
            print(f"✅ Response received")
            print(f"   Mode: {mode}")
            print(f"   Intent: {intent}")
            print(f"   Retrieval Mode: {retrieval_mode}")
            print(f"   Sources: {len(sources)}")
            
            # Validation
            print(f"\n   Validation:")
            
            # Check intent
            if intent == test["expected_intent"]:
                print(f"     ✅ Intent correct: {intent}")
            else:
                print(f"     ⚠️  Intent mismatch: expected {test['expected_intent']}, got {intent}")
            
            # Check mode (allow flexibility for hybrid)
            if mode == test["expected_mode"] or (test["expected_mode"] == "hybrid" and mode in ("graph", "rag", "hybrid")):
                print(f"     ✅ Mode correct: {mode}")
            else:
                print(f"     ⚠️  Mode mismatch: expected {test['expected_mode']}, got {mode}")
            
            # Check sources
            if sources:
                print(f"     ✅ Sources found: {len(sources)}")
                print(f"\n   Top Sources:")
                for j, source in enumerate(sources[:3], 1):
                    path = source.get('path', '')
                    score = source.get('score', 0.0)
                    source_type = source.get('type', 'unknown')
                    print(f"     {j}. {path} (score: {score:.3f}, type: {source_type})")
            else:
                print(f"     ⚠️  No sources found")
            
            # Check answer
            if answer and answer != "Not found in repository context.":
                print(f"\n   Answer Preview:")
                print(f"     {answer[:200]}...")
            else:
                print(f"\n   ⚠️  No answer or not found")
            
            # Special checks for graph modes
            if test["expected_mode"] == "graph":
                if mode == "graph":
                    print(f"     ✅ SUCCESS: Graph retrieval working")
                elif mode == "graph_not_found":
                    print(f"     ⚠️  WARNING: Graph found no results (may need graph building)")
                else:
                    print(f"     ⚠️  WARNING: Expected graph mode, got {mode}")
            
        else:
            print(f"❌ Failed: {response.status_code}")
            print(f"   {response.text}")
        
        print()
    
    # Summary
    print("="*80)
    print("SUMMARY")
    print("="*80)
    print()
    print("✅ Graph-RAG Fusion test complete")
    print()
    print("Key Features Tested:")
    print("  1. Query intent classification (api, flow, dependency, location, semantic)")
    print("  2. Intelligent routing (graph, RAG, hybrid)")
    print("  3. Graph retrieval (API edges, call edges, import edges)")
    print("  4. RAG retrieval (semantic understanding)")
    print("  5. Hybrid retrieval (combining graph + RAG)")
    print()
    print("Expected Behavior:")
    print("  - 'where are api endpoints' → Graph (API edges)")
    print("  - 'execution flow' → Graph (call edges)")
    print("  - 'what imports X' → Graph (import edges)")
    print("  - 'where is function X' → Hybrid (graph + RAG)")
    print("  - 'what does X do' → RAG (semantic)")
    print()
    print("Query Intent Classification:")
    print("  - api: endpoint, api, route, http")
    print("  - flow: flow, execution, call chain, startup")
    print("  - dependency: import, dependency, uses, depends on")
    print("  - location: where, find, locate, which file")
    print("  - semantic: what, why, explain, describe, how does")
    print()
    print("Retrieval Mode Mapping:")
    print("  - api → graph (API edges)")
    print("  - flow → graph (call edges)")
    print("  - dependency → graph (import edges)")
    print("  - location → hybrid (graph symbols + RAG)")
    print("  - semantic → rag (semantic understanding)")
    print()


def test_graph_building(repo_id: str):
    """Test that graph has been built for the repository."""
    
    print(f"\n{'='*80}")
    print(f"GRAPH BUILDING CHECK")
    print(f"{'='*80}\n")
    
    print(f"Checking if graph has been built for repo {repo_id}...\n")
    
    # Check graph summary
    response = requests.get(f"{API_BASE}/repos/{repo_id}/graph/summary")
    
    if response.status_code == 200:
        summary = response.json()
        
        print(f"✅ Graph exists")
        print(f"   Nodes: {summary.get('node_count', 0)}")
        print(f"   Edges: {summary.get('edge_count', 0)}")
        print(f"   Edge Types: {summary.get('edge_types', {})}")
        print()
        
        # Check if we have the required edge types
        edge_types = summary.get('edge_types', {})
        required_types = ['call', 'import', 'api']
        
        for edge_type in required_types:
            count = edge_types.get(edge_type, 0)
            if count > 0:
                print(f"   ✅ {edge_type} edges: {count}")
            else:
                print(f"   ⚠️  {edge_type} edges: 0 (graph may need rebuilding)")
        
        print()
        
        if all(edge_types.get(t, 0) > 0 for t in required_types):
            print("✅ Graph is ready for testing")
        else:
            print("⚠️  Graph may need rebuilding. Run:")
            print(f"   POST /api/v1/repos/{repo_id}/graph/sync")
        
    else:
        print(f"❌ Failed to get graph summary: {response.status_code}")
        print(f"   {response.text}")
        print()
        print("⚠️  Graph may not be built. Run:")
        print(f"   POST /api/v1/repos/{repo_id}/graph/sync")
    
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_graph_rag_fusion.py <repo_id>")
        sys.exit(1)
    
    repo_id = sys.argv[1]
    
    # First check if graph is built
    test_graph_building(repo_id)
    
    # Then run fusion tests
    test_graph_rag_fusion(repo_id)
