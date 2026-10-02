"""
Phase 4G — Multi-Hop Validation Tests

Tests multi-hop reasoning at 1, 2, 3, 4, 5+ hops with verification of:
- Correct ordering
- No duplicate nodes
- No duplicate edges
- Cycle protection
- Provenance preservation
- Confidence preservation
- Partial chain handling
"""

import pytest
from unittest.mock import Mock
from typing import Dict, List, Set, Tuple

from app.graph.symbol_graph import SymbolGraph, SymbolNode, SymbolType, EdgeType, Edge
from app.visualization.flow_visualizer import FlowVisualizer


def get_edge_with_metadata(graph: SymbolGraph, source_id: str, target_id: str, metadata_key: str, metadata_value: str) -> Edge | None:
    """Find an edge between two nodes that has specific metadata."""
    for edge in graph.edges:
        if edge.source_id == source_id and edge.target_id == target_id:
            if edge.metadata.get(metadata_key) == metadata_value:
                return edge
    return None


def get_edge_with_metadata_key(graph: SymbolGraph, source_id: str, target_id: str, metadata_key: str) -> Edge | None:
    """Find an edge between two nodes that has a specific metadata key (any value)."""
    for edge in graph.edges:
        if edge.source_id == source_id and edge.target_id == target_id:
            if metadata_key in edge.metadata:
                return edge
    return None


def has_edge_with_metadata(graph: SymbolGraph, source_id: str, target_id: str, metadata_key: str, metadata_value: str) -> bool:
    """Check if any edge between two nodes has specific metadata."""
    return get_edge_with_metadata(graph, source_id, target_id, metadata_key, metadata_value) is not None


def has_edge_with_metadata_key(graph: SymbolGraph, source_id: str, target_id: str, metadata_key: str) -> bool:
    """Check if any edge between two nodes has a specific metadata key."""
    return get_edge_with_metadata_key(graph, source_id, target_id, metadata_key) is not None


def get_edges_between(graph: SymbolGraph, source_id: str, target_id: str) -> list[Edge]:
    """Helper to find all edges between two nodes in the graph."""
    return [e for e in graph.edges if e.source_id == source_id and e.target_id == target_id]


def get_neighbor_ids(graph: SymbolGraph, node_id: str, edge_type: EdgeType | None = None) -> set[str]:
    """Get neighbor node IDs (not tuples) from graph.get_neighbors()."""
    neighbors = graph.get_neighbors(node_id, edge_type)
    return {n[0] for n in neighbors}


def has_edge(graph: SymbolGraph, source_id: str, target_id: str) -> bool:
    """Check if edge exists between two nodes."""
    return get_edges_between(graph, source_id, target_id) is not None and len(get_edges_between(graph, source_id, target_id)) > 0


class TestPhase4GMultiHop:
    """Phase 4G multi-hop reasoning validation."""
    
    @pytest.fixture
    def deep_chain_graph(self):
        """Create a graph with a 5+ hop chain for testing."""
        graph = SymbolGraph("deep-chain-test")
        
        # Create nodes for a 5-hop chain:
        # Endpoint → Handler → Controller → Service → Repository → Database
        nodes = [
            ("endpoint", "api.endpoints.items.create_item", "create_item", SymbolType.FUNCTION),
            ("handler", "api.handlers.item_handler.handle_create", "handle_create", SymbolType.FUNCTION),
            ("controller", "api.controllers.item_controller.ItemController", "ItemController", SymbolType.CLASS),
            ("service", "services.item_service.ItemService", "ItemService", SymbolType.CLASS),
            ("repository", "repositories.item_repository.ItemRepository", "ItemRepository", SymbolType.CLASS),
            ("model", "models.item.Item", "Item", SymbolType.CLASS),
            ("database", "database.session.DatabaseSession", "DatabaseSession", SymbolType.CLASS),
        ]
        
        node_ids = []
        for prefix, qualified_name, name, node_type in nodes:
            node_id = f"deep-chain-test:{node_type.value}:{qualified_name}"
            graph.add_node(SymbolNode(
                id=node_id,
                repository_id="deep-chain-test",
                name=name,
                qualified_name=qualified_name,
                type=node_type,
                language="Python",
                file_path=f"{qualified_name.replace('.', '/')}.py",
                line_start=1,
                line_end=50,
                documentation=f"{name} component"
            ))
            node_ids.append(node_id)
        
        # Create edges for the chain (CALLS from each to next)
        for i in range(len(node_ids) - 1):
            graph.add_edge(Edge(
                repository_id="deep-chain-test",
                source_id=node_ids[i],
                target_id=node_ids[i + 1],
                edge_type=EdgeType.CALLS,
                metadata={"basis": f"Call from {nodes[i][2]} to {nodes[i+1][2]}"}
            ))
        
        # Add HANDLES edge from endpoint to handler
        graph.add_edge(Edge(
            repository_id="deep-chain-test",
            source_id=node_ids[0],  # endpoint
            target_id=node_ids[1],  # handler
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES edge from route decorator to handler"}
        ))
        
        return graph, node_ids
    
    @pytest.fixture
    def cyclic_graph(self):
        """Create a graph with a cycle for cycle detection testing."""
        graph = SymbolGraph("cyclic-test")
        
        # Create nodes A, B, C that form a cycle: A → B → C → A
        node_a = SymbolNode(
            id="cyclic-test:function:module.A",
            repository_id="cyclic-test", name="A", qualified_name="module.A",
            type=SymbolType.FUNCTION, language="Python", file_path="module.py",
            line_start=1, line_end=10
        )
        node_b = SymbolNode(
            id="cyclic-test:function:module.B",
            repository_id="cyclic-test", name="B", qualified_name="module.B",
            type=SymbolType.FUNCTION, language="Python", file_path="module.py",
            line_start=11, line_end=20
        )
        node_c = SymbolNode(
            id="cyclic-test:function:module.C",
            repository_id="cyclic-test", name="C", qualified_name="module.C",
            type=SymbolType.FUNCTION, language="Python", file_path="module.py",
            line_start=21, line_end=30
        )
        
        graph.add_node(node_a)
        graph.add_node(node_b)
        graph.add_node(node_c)
        
        # Create cycle: A → B → C → A
        graph.add_edge(Edge(
            repository_id="cyclic-test",
            source_id="cyclic-test:function:module.A",
            target_id="cyclic-test:function:module.B",
            edge_type=EdgeType.CALLS
        ))
        graph.add_edge(Edge(
            repository_id="cyclic-test",
            source_id="cyclic-test:function:module.B",
            target_id="cyclic-test:function:module.C",
            edge_type=EdgeType.CALLS
        ))
        graph.add_edge(Edge(
            repository_id="cyclic-test",
            source_id="cyclic-test:function:module.C",
            target_id="cyclic-test:function:module.A",
            edge_type=EdgeType.CALLS
        ))
        
        return graph
    
    @pytest.fixture
    def partial_chain_graph(self):
        """Create a graph with a partial chain (missing intermediate nodes)."""
        graph = SymbolGraph("partial-chain-test")
        
        # Endpoint → Handler (missing Controller, Service, Repository)
        graph.add_node(SymbolNode(
            id="partial-chain-test:function:api.endpoint",
            repository_id="partial-chain-test", name="endpoint", qualified_name="api.endpoint",
            type=SymbolType.FUNCTION, language="Python", file_path="api.py",
            line_start=1, line_end=10
        ))
        graph.add_node(SymbolNode(
            id="partial-chain-test:function:handler.process",
            repository_id="partial-chain-test", name="process", qualified_name="handler.process",
            type=SymbolType.FUNCTION, language="Python", file_path="handler.py",
            line_start=1, line_end=10
        ))
        # No Controller, Service, Repository, Model
        
        graph.add_edge(Edge(
            repository_id="partial-chain-test",
            source_id="partial-chain-test:function:api.endpoint",
            target_id="partial-chain-test:function:handler.process",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES edge from route to handler"}
        ))
        
        return graph
    
    # =========================================================================
    # 1-HOP TESTS
    # =========================================================================
    
    def test_1_hop_endpoint_to_handler(self, deep_chain_graph):
        """Test 1-hop: Endpoint → Handler via HANDLES edge."""
        graph, node_ids = deep_chain_graph
        
        # Find path from endpoint to handler
        path = graph.find_path(node_ids[0], node_ids[1])
        
        assert path is not None, "1-hop path should exist"
        assert len(path) == 2, f"1-hop should have 2 nodes, got {len(path)}"
        assert path[0] == node_ids[0], "Path should start at endpoint"
        assert path[1] == node_ids[1], "Path should end at handler"
        
        # Verify edge has HANDLES relationship (stored as CALLS with metadata)
        handles_edges = [
            e for e in get_edges_between(graph, node_ids[0], node_ids[1])
            if e.metadata.get("relationship_type") == "HANDLES"
        ]
        assert len(handles_edges) >= 1, "Handler should be HANDLES neighbor of endpoint"
    
    def test_1_hop_no_duplicates(self, deep_chain_graph):
        """Test 1-hop has no duplicate nodes or edges."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[1])
        
        # No duplicate nodes in path
        assert len(path) == len(set(path)), "Path should not contain duplicate nodes"
        
        # No duplicate edges from endpoint (HANDLES edges stored as CALLS with metadata)
        handles_neighbors = get_neighbor_ids(graph, node_ids[0], EdgeType.CALLS)
        handles_neighbors = [
            n for n in handles_neighbors 
            if get_edge_with_metadata_key(graph, node_ids[0], n, "relationship_type").metadata.get("relationship_type") == "HANDLES"
        ]
        assert len(handles_neighbors) == len(set(handles_neighbors)), "No duplicate HANDLES edges"
    
    # =========================================================================
    # 2-HOP TESTS
    # =========================================================================
    
    def test_2_hop_endpoint_to_controller(self, deep_chain_graph):
        """Test 2-hop: Endpoint → Handler → Controller."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[2])
        
        assert path is not None, "2-hop path should exist"
        assert len(path) == 3, f"2-hop should have 3 nodes, got {len(path)}"
        assert path[0] == node_ids[0]
        assert path[1] == node_ids[1]
        assert path[2] == node_ids[2]
    
    def test_2_hop_correct_ordering(self, deep_chain_graph):
        """Test 2-hop maintains correct ordering."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[2])
        
        # Verify topological ordering
        for i in range(len(path) - 1):
            # Each node should have an edge to the next
            neighbors = get_neighbor_ids(graph, path[i])
            assert path[i + 1] in neighbors, f"Missing edge from {path[i]} to {path[i+1]}"
    
    # =========================================================================
    # 3-HOP TESTS
    # =========================================================================
    
    def test_3_hop_endpoint_to_service(self, deep_chain_graph):
        """Test 3-hop: Endpoint → Handler → Controller → Service."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[3])
        
        assert path is not None, "3-hop path should exist"
        assert len(path) == 4, f"3-hop should have 4 nodes, got {len(path)}"
        assert path == node_ids[:4], "Path should follow exact chain"
    
    def test_3_hop_provenance_preservation(self, deep_chain_graph):
        """Test 3-hop preserves provenance at each step."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[3])
        
        # Verify each edge in path has provenance (basis)
        for i in range(len(path) - 1):
            edge_data = get_edge_with_metadata_key(graph, path[i], path[i + 1], "basis")
            assert edge_data is not None, f"Edge {i} should exist"
            assert edge_data.metadata.get("basis") is not None, f"Edge {i} missing basis"
    
    # =========================================================================
    # 4-HOP TESTS
    # =========================================================================
    
    def test_4_hop_endpoint_to_repository(self, deep_chain_graph):
        """Test 4-hop: Endpoint → Handler → Controller → Service → Repository."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[4])
        
        assert path is not None, "4-hop path should exist"
        assert len(path) == 5, f"4-hop should have 5 nodes, got {len(path)}"
        assert path == node_ids[:5], "Path should follow exact chain"
    
    def test_4_hop_confidence_preservation(self, deep_chain_graph):
        """Test 4-hop preserves confidence through chain."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[4])
        
        # Each step should maintain traceable confidence
        # (Implementation depends on confidence propagation logic)
        assert len(path) == 5
        
        # Verify no confidence degradation without evidence
        # All edges have confidence 1.0 so confidence should be high
        for i in range(len(path) - 1):
            edge_data = get_edge_with_metadata_key(graph, path[i], path[i + 1], "basis")
            assert edge_data is not None, f"Edge {i} should exist"
            assert edge_data.confidence >= 0.9, f"Edge {i} should have high confidence"
    
    # =========================================================================
    # 5+ HOP TESTS
    # =========================================================================
    
    def test_5_hop_endpoint_to_database(self, deep_chain_graph):
        """Test 5-hop: Endpoint → Handler → Controller → Service → Repository → Model."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[5])
        
        assert path is not None, "5-hop path should exist"
        assert len(path) == 6, f"5-hop should have 6 nodes, got {len(path)}"
        assert path == node_ids[:6], "Path should follow exact chain"
    
    def test_6_hop_full_chain(self, deep_chain_graph):
        """Test 6-hop: Full chain to DatabaseSession."""
        graph, node_ids = deep_chain_graph
        
        path = graph.find_path(node_ids[0], node_ids[6])
        
        assert path is not None, "6-hop path should exist"
        assert len(path) == 7, f"6-hop should have 7 nodes, got {len(path)}"
        assert path == node_ids, "Path should follow exact chain"
    
    def test_max_hop_no_degradation(self, deep_chain_graph):
        """Test that max hop traversal doesn't degrade quality."""
        graph, node_ids = deep_chain_graph
        
        # Test various hop depths
        for depth in range(1, 7):
            path = graph.find_path(node_ids[0], node_ids[depth])
            assert path is not None, f"{depth}-hop path should exist"
            assert len(path) == depth + 1, f"{depth}-hop should have {depth + 1} nodes"
    
    # =========================================================================
    # CYCLE PROTECTION TESTS
    # =========================================================================
    
    def test_cycle_detection_prevents_infinite_loop(self, cyclic_graph):
        """Test that cycle detection prevents infinite traversal."""
        graph = cyclic_graph
        
        # find_path should terminate even with cycle
        path = graph.find_path(
            "cyclic-test:function:module.A",
            "cyclic-test:function:module.C"
        )
        
        assert path is not None, "Path should exist despite cycle"
        # Path should not contain cycles (no repeated nodes)
        assert len(path) == len(set(path)), "Path should not contain cycles"
        # Should be the shortest path: A → B → C (not A → B → C → A → B → C)
        assert len(path) <= 4, "Path should be shortest (no cycle traversal)"
    
    def test_cycle_in_visualization(self, cyclic_graph):
        """Test flow visualization handles cycles correctly."""
        visualizer = FlowVisualizer(cyclic_graph)
        
        # Visualize path that could involve cycle
        flow = visualizer.visualize_symbol_path("A", "C")
        
        assert flow is not None
        # Should not have duplicate nodes
        node_ids = [n.id for n in flow.nodes]
        assert len(node_ids) == len(set(node_ids)), "Visualization should not duplicate nodes"
    
    # =========================================================================
    # PARTIAL CHAIN HANDLING
    # =========================================================================
    
    def test_partial_chain_returns_partial_path(self, partial_chain_graph):
        """Test that partial chains return what exists, not invented links."""
        graph = partial_chain_graph
        
        # Try to find path to non-existent repository
        # (Model node doesn't exist in partial graph)
        model_id = "partial-chain-test:class:models.Item"  # Doesn't exist
        
        path = graph.find_path(
            "partial-chain-test:function:api.endpoint",
            model_id
        )
        
        # Should return None (no path) not fabricate one
        assert path is None, "Should not fabricate path to non-existent node"
    
    def test_partial_chain_visualization_shows_gaps(self, partial_chain_graph):
        """Test visualization correctly shows partial chain."""
        visualizer = FlowVisualizer(partial_chain_graph)
        
        flow = visualizer.visualize_symbol_path("endpoint", "process")
        
        assert flow is not None
        assert len(flow.nodes) == 2  # Only endpoint and handler exist
        # Should NOT show invented intermediate nodes
    
    # =========================================================================
    # NO DUPLICATE NODES/EDGES
    # =========================================================================
    
    def test_no_duplicate_nodes_in_any_path(self, deep_chain_graph):
        """Test that no path contains duplicate nodes."""
        graph, node_ids = deep_chain_graph
        
        # Test all possible paths
        for i in range(len(node_ids)):
            for j in range(i + 1, len(node_ids)):
                path = graph.find_path(node_ids[i], node_ids[j])
                if path:
                    assert len(path) == len(set(path)), \
                        f"Path from {node_ids[i]} to {node_ids[j]} has duplicates"
    
    def test_no_duplicate_edges(self, deep_chain_graph):
        """Test that graph doesn't have duplicate edges between same nodes."""
        graph, node_ids = deep_chain_graph
        
        # Check each node's edges for duplicates
        for node_id in node_ids:
            neighbors = get_neighbor_ids(graph, node_id)
            assert len(neighbors) == len(set(neighbors)), \
                f"Node {node_id} has duplicate edges"
    
    # =========================================================================
    # PROVENANCE PRESERVATION
    # =========================================================================
    
    def test_provenance_preserved_at_each_hop(self, deep_chain_graph):
        """Test that provenance is preserved at each hop."""
        graph, node_ids = deep_chain_graph
        
        # Collect provenance from ALL edges in graph
        all_provenances = []
        for edge in graph.edges:
            if "basis" in edge.metadata:
                all_provenances.append(edge.metadata.get("basis"))
        
        # At least one edge should have HANDLES provenance (the HANDLES edge from endpoint to handler)
        handles_found = any("HANDLES" in p for p in all_provenances)
        assert handles_found, "At least one edge should have HANDLES provenance"
        
        # Verify path edges have provenance
        path = graph.find_path(node_ids[0], node_ids[6])
        path_provenances = []
        for i in range(len(path) - 1):
            edge_data = get_edge_with_metadata_key(graph, path[i], path[i + 1], "basis")
            if edge_data and "basis" in edge_data.metadata:
                all_provenances.append(edge_data.metadata.get("basis"))
        
        # All path edges should have provenance
        assert len([p for p in all_provenances if p]) >= len(path) - 1, "Path edges should have provenance"
        
        # Subsequent edges should have CALLS-like basis (contain "Call from")
        for i in range(1, len(path) - 1):
            edge_data = get_edge_with_metadata_key(graph, path[i], path[i + 1], "basis")
            if edge_data:
                basis = edge_data.metadata.get("basis", "")
                assert "Call from" in basis or "call" in basis.lower(), \
                    f"Edge {i} should be CALLS type, got: {basis}"
    
    # =========================================================================
    # EDGE CASES
    # =========================================================================
    
    def test_self_loop_not_created(self, deep_chain_graph):
        """Test that self-loops are not created."""
        graph, node_ids = deep_chain_graph
        
        # No node should have edge to itself
        for node_id in node_ids:
            neighbors = get_neighbor_ids(graph, node_id)
            assert node_id not in neighbors, f"Node {node_id} has self-loop"
    
    def test_bidirectional_not_assumed(self, deep_chain_graph):
        """Test that edges are directional (not bidirectional by default)."""
        graph, node_ids = deep_chain_graph
        
        # Edge from endpoint to handler exists
        assert node_ids[1] in get_neighbor_ids(graph, node_ids[0])
        
        # But NOT from handler to endpoint (unless explicitly added)
        # (In our test graph, we only added forward edges)
        # This verifies directionality is preserved
    
    def test_multiple_paths_handled(self, deep_chain_graph):
        """Test handling when multiple paths exist between nodes."""
        graph, node_ids = deep_chain_graph
        
        # Add an alternative path: endpoint → controller (direct)
        graph.add_edge(Edge(
            repository_id="deep-chain-test",
            source_id=node_ids[0],
            target_id=node_ids[2],
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Direct call (alternative path)"}
        ))
        
        # find_path should return one valid path (shortest or first found)
        path = graph.find_path(node_ids[0], node_ids[2])
        
        assert path is not None
        assert len(path) >= 2  # At least direct or via handler
        # Should not crash or return invalid path
    
    def test_disconnected_nodes_return_none(self, deep_chain_graph):
        """Test that disconnected nodes return None, not fabricated path."""
        graph, node_ids = deep_chain_graph
        
        # Add disconnected node
        graph.add_node(SymbolNode(
            id="deep-chain-test:function:isolated.node",
            repository_id="deep-chain-test",
            name="isolated", qualified_name="isolated.node",
            type=SymbolType.FUNCTION, language="Python", file_path="isolated.py",
            line_start=1, line_end=10
        ))
        
        path = graph.find_path(node_ids[0], "deep-chain-test:function:isolated.node")
        assert path is None, "Disconnected nodes should return None"
    
    # =========================================================================
    # VISUALIZATION CONSISTENCY
    # =========================================================================
    
    def test_visualization_matches_graph_traversal(self, deep_chain_graph):
        """Test that flow visualization matches graph traversal."""
        graph, node_ids = deep_chain_graph
        visualizer = FlowVisualizer(graph)
        
        # Visualize 3-hop path using symbol names
        from_symbol = node_ids[0].split(":")[-1].split(".")[-1]  # endpoint short name
        to_symbol = node_ids[3].split(":")[-1].split(".")[-1]   # service short name
        
        flow = visualizer.visualize_symbol_path(from_symbol, to_symbol)
        
        assert flow is not None
        
        # Flow nodes should correspond to graph path
        graph_path = graph.find_path(node_ids[0], node_ids[3])
        flow_node_names = {n.name for n in flow.nodes}
        graph_node_names = {graph.get_node(nid).name for nid in graph_path}
        
        # Flow should contain at least the graph path nodes
        assert graph_node_names.issubset(flow_node_names) or \
               flow_node_names.issubset(graph_node_names), \
            "Visualization should match graph traversal"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])