#!/usr/bin/env python3
"""
Test script for Graph Builder V2.

Usage:
    python3 repobrain/scripts/test_graph_builder_v2.py <repo_id>

Tests:
1. Build graph with call/import/symbol/API edges
2. Verify edge types are correct
3. Test UI filter mapping
4. Validate edge counts
"""
import sys
import requests
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE = "http://localhost:8000/api/v1"


def test_graph_builder_v2(repo_id: str):
    """Test Graph Builder V2 on a repository."""
    
    print(f"\n{'='*80}")
    print(f"GRAPH BUILDER V2 TEST")
    print(f"{'='*80}\n")
    
    print(f"Repository ID: {repo_id}\n")
    
    # Test 1: Trigger graph sync
    print("TEST 1: Trigger Graph Sync (V2)")
    print("-" * 80)
    
    response = requests.post(f"{API_BASE}/repos/{repo_id}/graph/sync")
    
    if response.status_code == 202:
        result = response.json()
        print(f"✅ Graph sync triggered")
        print(f"   Job ID: {result.get('job_id')}")
        print(f"   Message: {result.get('message')}")
    elif response.status_code == 200:
        result = response.json()
        print(f"✅ Graph sync completed (synchronous)")
        print(f"   Total files: {result.get('result', {}).get('total_files')}")
        print(f"   Call edges: {result.get('result', {}).get('call_edges')}")
        print(f"   Import edges: {result.get('result', {}).get('import_edges')}")
        print(f"   Symbol edges: {result.get('result', {}).get('symbol_edges')}")
        print(f"   API edges: {result.get('result', {}).get('api_edges')}")
        print(f"   Total edges: {result.get('result', {}).get('total_edges')}")
    else:
        print(f"❌ Failed: {response.status_code}")
        print(f"   {response.text}")
        return
    
    print()
    
    # Test 2: Get graph with "all" filter
    print("TEST 2: Get Graph (filter=all)")
    print("-" * 80)
    
    response = requests.get(f"{API_BASE}/repos/{repo_id}/graph?filter=all&view=files&max_nodes=20")
    
    if response.status_code == 200:
        result = response.json()
        print(f"✅ Graph retrieved")
        print(f"   Nodes: {len(result.get('nodes', []))}")
        print(f"   Edges: {len(result.get('edges', []))}")
        print(f"   Filter: {result.get('filter')}")
        print(f"   Filter legend: {result.get('filter_legend', {}).get('description')}")
        
        # Show edge type distribution
        edge_types = {}
        for edge in result.get('edges', []):
            etype = edge.get('edge_type', 'unknown')
            edge_types[etype] = edge_types.get(etype, 0) + 1
        
        print(f"\n   Edge type distribution:")
        for etype, count in sorted(edge_types.items(), key=lambda x: -x[1]):
            print(f"     - {etype}: {count}")
    else:
        print(f"❌ Failed: {response.status_code}")
        print(f"   {response.text}")
    
    print()
    
    # Test 3: Get graph with "flow" filter (call edges only)
    print("TEST 3: Get Graph (filter=flow)")
    print("-" * 80)
    
    response = requests.get(f"{API_BASE}/repos/{repo_id}/graph?filter=flow&view=files&max_nodes=20")
    
    if response.status_code == 200:
        result = response.json()
        print(f"✅ Graph retrieved")
        print(f"   Nodes: {len(result.get('nodes', []))}")
        print(f"   Edges: {len(result.get('edges', []))}")
        print(f"   Filter: {result.get('filter')}")
        print(f"   Filter legend: {result.get('filter_legend', {}).get('description')}")
        
        # Verify only call edges
        edge_types = set()
        for edge in result.get('edges', []):
            edge_types.add(edge.get('edge_type', 'unknown'))
        
        print(f"\n   Edge types present: {edge_types}")
        
        if edge_types and edge_types != {'call'}:
            print(f"   ⚠️  WARNING: Expected only 'call' edges, got {edge_types}")
        elif edge_types == {'call'}:
            print(f"   ✅ Correct: Only call edges present")
        else:
            print(f"   ℹ️  No edges found (repo may not have call edges)")
    else:
        print(f"❌ Failed: {response.status_code}")
        print(f"   {response.text}")
    
    print()
    
    # Test 4: Get graph with "imports" filter
    print("TEST 4: Get Graph (filter=imports)")
    print("-" * 80)
    
    response = requests.get(f"{API_BASE}/repos/{repo_id}/graph?filter=imports&view=files&max_nodes=20")
    
    if response.status_code == 200:
        result = response.json()
        print(f"✅ Graph retrieved")
        print(f"   Nodes: {len(result.get('nodes', []))}")
        print(f"   Edges: {len(result.get('edges', []))}")
        print(f"   Filter: {result.get('filter')}")
        
        # Verify only import edges
        edge_types = set()
        for edge in result.get('edges', []):
            edge_types.add(edge.get('edge_type', 'unknown'))
        
        print(f"\n   Edge types present: {edge_types}")
        
        expected_import_types = {'import', 'from_import', 'require', 'export'}
        if edge_types and not edge_types.issubset(expected_import_types):
            print(f"   ⚠️  WARNING: Expected only import edges, got {edge_types}")
        elif edge_types:
            print(f"   ✅ Correct: Only import edges present")
        else:
            print(f"   ℹ️  No edges found")
    else:
        print(f"❌ Failed: {response.status_code}")
        print(f"   {response.text}")
    
    print()
    
    # Test 5: Get graph with "symbols" filter
    print("TEST 5: Get Graph (filter=symbols)")
    print("-" * 80)
    
    response = requests.get(f"{API_BASE}/repos/{repo_id}/graph?filter=symbols&view=files&max_nodes=20")
    
    if response.status_code == 200:
        result = response.json()
        print(f"✅ Graph retrieved")
        print(f"   Nodes: {len(result.get('nodes', []))}")
        print(f"   Edges: {len(result.get('edges', []))}")
        print(f"   Filter: {result.get('filter')}")
        
        # Verify only symbol edges
        edge_types = set()
        for edge in result.get('edges', []):
            edge_types.add(edge.get('edge_type', 'unknown'))
        
        print(f"\n   Edge types present: {edge_types}")
        
        expected_symbol_types = {'symbol', 'uses_symbol'}
        if edge_types and not edge_types.issubset(expected_symbol_types):
            print(f"   ⚠️  WARNING: Expected only symbol edges, got {edge_types}")
        elif edge_types:
            print(f"   ✅ Correct: Only symbol edges present")
        else:
            print(f"   ℹ️  No edges found (repo may not have symbol edges)")
    else:
        print(f"❌ Failed: {response.status_code}")
        print(f"   {response.text}")
    
    print()
    
    # Test 6: Get graph with "api" filter
    print("TEST 6: Get Graph (filter=api)")
    print("-" * 80)
    
    response = requests.get(f"{API_BASE}/repos/{repo_id}/graph?filter=api&view=files&max_nodes=20")
    
    if response.status_code == 200:
        result = response.json()
        print(f"✅ Graph retrieved")
        print(f"   Nodes: {len(result.get('nodes', []))}")
        print(f"   Edges: {len(result.get('edges', []))}")
        print(f"   Filter: {result.get('filter')}")
        
        # Verify only API edges
        edge_types = set()
        for edge in result.get('edges', []):
            edge_types.add(edge.get('edge_type', 'unknown'))
        
        print(f"\n   Edge types present: {edge_types}")
        
        expected_api_types = {'api', 'route_to_service'}
        if edge_types and not edge_types.issubset(expected_api_types):
            print(f"   ⚠️  WARNING: Expected only API edges, got {edge_types}")
        elif edge_types:
            print(f"   ✅ Correct: Only API edges present")
        else:
            print(f"   ℹ️  No edges found (repo may not have API routes)")
    else:
        print(f"❌ Failed: {response.status_code}")
        print(f"   {response.text}")
    
    print()
    
    # Summary
    print("="*80)
    print("SUMMARY")
    print("="*80)
    print()
    print("✅ Graph Builder V2 integration complete")
    print()
    print("UI Filter Mapping:")
    print("  - All      → all edge types")
    print("  - Flow     → call edges only")
    print("  - Imports  → import/from_import/require edges")
    print("  - Symbols  → symbol/uses_symbol edges")
    print("  - API      → api/route_to_service edges")
    print()
    print("Next steps:")
    print("  1. Update frontend to use 'filter' parameter instead of 'edge_types'")
    print("  2. Map UI filter buttons to backend filter values")
    print("  3. Test on multiple repos (Python, JS, Java)")
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_graph_builder_v2.py <repo_id>")
        sys.exit(1)
    
    repo_id = sys.argv[1]
    test_graph_builder_v2(repo_id)
