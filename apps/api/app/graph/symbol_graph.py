"""
symbol_graph.py — Core Symbol Graph implementation for Repository Intelligence.

Transforms repositories from vector chunks into executable knowledge graphs.
Every symbol becomes a node with typed edges representing relationships.
"""
from __future__ import annotations

from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple, Any
from collections import deque
import json

logger = __import__("logging").getLogger(__name__)


class SymbolType(Enum):
    """Supported symbol types for graph nodes."""
    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"
    INTERFACE = "interface"
    STRUCT = "struct"
    TRAIT = "trait"
    MODULE = "module"
    PACKAGE = "package"
    VARIABLE = "variable"
    CONSTANT = "constant"
    ROUTE = "route"
    DATABASE_MODEL = "database_model"
    MIDDLEWARE = "middleware"
    CONTROLLER = "controller"
    SERVICE = "service"
    REPOSITORY = "repository"


class Visibility(Enum):
    """Symbol visibility levels."""
    PUBLIC = "public"
    PRIVATE = "private"
    PROTECTED = "protected"
    INTERNAL = "internal"


class EdgeType(Enum):
    """Relationship types between symbols."""
    # Call relationships
    CALLS = "calls"
    CALLED_BY = "called_by"
    
    # Implementation relationships
    IMPLEMENTS = "implements"
    EXTENDS = "extends"
    OVERRIDES = "overrides"
    
    # Usage relationships
    USES = "uses"
    IMPORTS = "imports"
    EXPORTS = "exports"
    
    # Dependency relationships
    DEPENDS_ON = "depends_on"
    DECLARES = "declares"
    OWNS = "owns"
    
    # Data relationships
    WRITES = "writes"
    READS = "reads"


@dataclass
class SymbolNode:
    """A symbol node in the graph."""
    id: str                              # Unique identifier
    repository_id: str                   # Repository this symbol belongs to
    name: str                            # Symbol name
    qualified_name: str                  # Fully qualified name
    type: SymbolType                     # Symbol type
    language: str                        # Programming language
    file_path: str                       # File path
    line_start: int                      # Start line number
    line_end: int                        # End line number
    signature: Optional[str] = None     # Function/class signature
    documentation: Optional[str] = None # Docstring/comments
    visibility: Visibility = Visibility.PUBLIC
    annotations: List[str] = field(default_factory=list)
    framework: Optional[str] = None      # Framework if applicable
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert node to dictionary for storage."""
        return {
            "id": self.id,
            "repository_id": self.repository_id,
            "name": self.name,
            "qualified_name": self.qualified_name,
            "type": self.type.value,
            "language": self.language,
            "file_path": self.file_path,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "signature": self.signature,
            "documentation": self.documentation,
            "visibility": self.visibility.value,
            "annotations": self.annotations,
            "framework": self.framework,
            "metadata": self.metadata,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SymbolNode":
        """Create node from dictionary."""
        return cls(
            id=data["id"],
            repository_id=data["repository_id"],
            name=data["name"],
            qualified_name=data["qualified_name"],
            type=SymbolType(data["type"]),
            language=data["language"],
            file_path=data["file_path"],
            line_start=data["line_start"],
            line_end=data["line_end"],
            signature=data.get("signature"),
            documentation=data.get("documentation"),
            visibility=Visibility(data.get("visibility", "public")),
            annotations=data.get("annotations", []),
            framework=data.get("framework"),
            metadata=data.get("metadata", {}),
        )


@dataclass
class Edge:
    """A relationship edge between two symbol nodes."""
    id: Optional[int] = None           # Database ID (optional for new edges)
    repository_id: str = ""            # Repository this edge belongs to
    source_id: str = ""                # Source node ID
    target_id: str = ""                # Target node ID
    edge_type: EdgeType = EdgeType.USES
    metadata: Dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert edge to dictionary for storage."""
        return {
            "id": self.id,
            "repository_id": self.repository_id,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "edge_type": self.edge_type.value,
            "metadata": self.metadata,
            "confidence": self.confidence,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Edge":
        """Create edge from dictionary."""
        return cls(
            id=data.get("id"),
            repository_id=data["repository_id"],
            source_id=data["source_id"],
            target_id=data["target_id"],
            edge_type=EdgeType(data["edge_type"]),
            metadata=data.get("metadata", {}),
            confidence=data.get("confidence", 1.0),
        )


class SymbolGraph:
    """
    In-memory symbol graph with fast traversal capabilities.
    
    Supports:
    - Node addition and lookup
    - Edge addition and traversal
    - Path finding between nodes
    - Neighbor queries
    - Subgraph extraction
    """
    
    def __init__(self, repository_id: str):
        self.repository_id = repository_id
        self.nodes: Dict[str, SymbolNode] = {}
        self.edges: List[Edge] = []
        self._adjacency_cache: Dict[str, List[Tuple[str, EdgeType]]] = {}
        self._reverse_adjacency_cache: Dict[str, List[Tuple[str, EdgeType]]] = {}
    
    def add_node(self, node: SymbolNode) -> None:
        """Add a node to the graph."""
        self.nodes[node.id] = node
        # Invalidate cache
        self._adjacency_cache.clear()
        self._reverse_adjacency_cache.clear()
    
    def add_edge(self, edge: Edge) -> None:
        """Add an edge to the graph."""
        self.edges.append(edge)
        # Invalidate cache
        self._adjacency_cache.clear()
        self._reverse_adjacency_cache.clear()
    
    def get_node(self, node_id: str) -> Optional[SymbolNode]:
        """Get a node by ID."""
        return self.nodes.get(node_id)
    
    def get_node_by_name(self, name: str) -> Optional[SymbolNode]:
        """Get a node by symbol name."""
        for node in self.nodes.values():
            if node.name == name or node.qualified_name == name:
                return node
        return None
    
    def get_nodes_by_type(self, symbol_type: SymbolType) -> List[SymbolNode]:
        """Get all nodes of a specific type."""
        return [node for node in self.nodes.values() if node.type == symbol_type]
    
    def get_nodes_by_file(self, file_path: str) -> List[SymbolNode]:
        """Get all nodes in a specific file."""
        return [node for node in self.nodes.values() if node.file_path == file_path]
    
    def _build_adjacency_cache(self) -> None:
        """Build adjacency cache for fast neighbor lookup."""
        self._adjacency_cache = {}
        self._reverse_adjacency_cache = {}
        
        for edge in self.edges:
            # Forward adjacency
            if edge.source_id not in self._adjacency_cache:
                self._adjacency_cache[edge.source_id] = []
            self._adjacency_cache[edge.source_id].append((edge.target_id, edge.edge_type))
            
            # Reverse adjacency
            if edge.target_id not in self._reverse_adjacency_cache:
                self._reverse_adjacency_cache[edge.target_id] = []
            self._reverse_adjacency_cache[edge.target_id].append((edge.source_id, edge.edge_type))
    
    def get_neighbors(
        self, 
        node_id: str, 
        edge_type: Optional[EdgeType] = None,
        direction: str = "outgoing"
    ) -> List[Tuple[str, EdgeType]]:
        """
        Get all nodes connected to a node.
        
        Args:
            node_id: The node ID
            edge_type: Filter by edge type (optional)
            direction: "outgoing" (default), "incoming", or "both"
        
        Returns:
            List of (neighbor_id, edge_type) tuples
        """
        if not self._adjacency_cache:
            self._build_adjacency_cache()
        
        neighbors = []
        
        if direction in ("outgoing", "both"):
            for neighbor_id, etype in self._adjacency_cache.get(node_id, []):
                if edge_type is None or etype == edge_type:
                    neighbors.append((neighbor_id, etype))
        
        if direction in ("incoming", "both"):
            for neighbor_id, etype in self._reverse_adjacency_cache.get(node_id, []):
                if edge_type is None or etype == edge_type:
                    neighbors.append((neighbor_id, etype))
        
        return neighbors
    
    def find_path(
        self, 
        source_id: str, 
        target_id: str, 
        max_depth: int = 10,
        edge_types: Optional[Set[EdgeType]] = None
    ) -> Optional[List[str]]:
        """
        Find shortest path between two nodes using BFS.
        
        Args:
            source_id: Starting node ID
            target_id: Target node ID
            max_depth: Maximum search depth
            edge_types: Filter by edge types (optional)
        
        Returns:
            List of node IDs representing the path, or None if no path exists
        """
        if source_id not in self.nodes or target_id not in self.nodes:
            return None
        
        queue = deque([(source_id, [])])
        visited = {source_id}
        
        while queue:
            current_id, path = queue.popleft()
            
            if current_id == target_id:
                return path + [current_id]
            
            if len(path) >= max_depth:
                continue
            
            for neighbor_id, edge_type in self.get_neighbors(current_id):
                if edge_types and edge_type not in edge_types:
                    continue
                
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, path + [current_id]))
        
        return None
    
    def find_all_paths(
        self,
        source_id: str,
        target_id: str,
        max_depth: int = 10,
        max_paths: int = 100
    ) -> List[List[str]]:
        """
        Find all paths between two nodes using DFS.
        
        Args:
            source_id: Starting node ID
            target_id: Target node ID
            max_depth: Maximum search depth
            max_paths: Maximum number of paths to return
        
        Returns:
            List of paths (each path is a list of node IDs)
        """
        if source_id not in self.nodes or target_id not in self.nodes:
            return []
        
        paths = []
        
        def dfs(current_id: str, path: List[str], visited: Set[str]):
            if len(paths) >= max_paths:
                return
            
            if current_id == target_id:
                paths.append(path + [current_id])
                return
            
            if len(path) >= max_depth:
                return
            
            for neighbor_id, _ in self.get_neighbors(current_id):
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    dfs(neighbor_id, path + [current_id], visited)
                    visited.remove(neighbor_id)
        
        dfs(source_id, [], {source_id})
        return paths
    
    def get_subgraph(
        self,
        node_ids: Set[str],
        include_edges: bool = True
    ) -> "SymbolGraph":
        """
        Extract a subgraph containing only specified nodes.
        
        Args:
            node_ids: Set of node IDs to include
            include_edges: Whether to include edges between nodes
        
        Returns:
            New SymbolGraph containing the subgraph
        """
        subgraph = SymbolGraph(self.repository_id)
        
        # Add nodes
        for node_id in node_ids:
            if node_id in self.nodes:
                subgraph.add_node(self.nodes[node_id])
        
        # Add edges
        if include_edges:
            for edge in self.edges:
                if edge.source_id in node_ids and edge.target_id in node_ids:
                    subgraph.add_edge(edge)
        
        return subgraph
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get graph statistics."""
        type_counts = {}
        for node in self.nodes.values():
            type_counts[node.type.value] = type_counts.get(node.type.value, 0) + 1
        
        edge_type_counts = {}
        for edge in self.edges:
            edge_type_counts[edge.edge_type.value] = edge_type_counts.get(edge.edge_type.value, 0) + 1
        
        return {
            "repository_id": self.repository_id,
            "total_nodes": len(self.nodes),
            "total_edges": len(self.edges),
            "node_types": type_counts,
            "edge_types": edge_type_counts,
            "languages": self._get_language_distribution(),
        }
    
    def _get_language_distribution(self) -> Dict[str, int]:
        """Get distribution of programming languages."""
        lang_counts = {}
        for node in self.nodes.values():
            lang_counts[node.language] = lang_counts.get(node.language, 0) + 1
        return lang_counts
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert entire graph to dictionary for storage."""
        return {
            "repository_id": self.repository_id,
            "nodes": [node.to_dict() for node in self.nodes.values()],
            "edges": [edge.to_dict() for edge in self.edges],
            "statistics": self.get_statistics(),
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SymbolGraph":
        """Create graph from dictionary."""
        graph = cls(data["repository_id"])
        
        # Add nodes
        for node_data in data["nodes"]:
            node = SymbolNode.from_dict(node_data)
            graph.add_node(node)
        
        # Add edges
        for edge_data in data["edges"]:
            edge = Edge.from_dict(edge_data)
            graph.add_edge(edge)
        
        return graph
