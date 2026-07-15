"""
flow_visualizer.py — Execution Flow Visualization.

Supports flow responses for UI rendering:

Example:
POST /orders
↓
OrderController
↓
OrderService
↓
InventoryService
↓
Database
↓
RabbitMQ
↓
Notification Worker
↓
Email

The UI should render structured flow data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any
from enum import Enum

from app.graph.symbol_graph import SymbolGraph, SymbolType
from app.workflow.workflow_extractor import Workflow, WorkflowStep

logger = __import__("logging").getLogger(__name__)


class FlowNodeType(Enum):
    """Types of flow nodes for visualization."""
    ENTRY = "entry"
    PROCESSING = "processing"
    EXIT = "exit"
    ASYNC = "async"
    ERROR = "error"
    DATABASE = "database"
    QUEUE = "queue"
    EXTERNAL = "external"


@dataclass
class FlowNode:
    """A node in the execution flow visualization."""
    id: str
    name: str
    type: FlowNodeType
    file_path: str
    line_number: int
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type.value,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "metadata": self.metadata,
        }


@dataclass
class FlowEdge:
    """An edge between flow nodes."""
    source_id: str
    target_id: str
    edge_type: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_id": self.source_id,
            "target_id": self.target_id,
            "edge_type": self.edge_type,
            "metadata": self.metadata,
        }


@dataclass
class ExecutionFlow:
    """Complete execution flow for visualization."""
    id: str
    name: str
    description: str
    nodes: List[FlowNode]
    edges: List[FlowEdge]
    entry_point: str
    exit_points: List[str]
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
            "entry_point": self.entry_point,
            "exit_points": self.exit_points,
            "metadata": self.metadata,
        }


class FlowVisualizer:
    """
    Converts workflows and symbol graphs into visualizable execution flows.
    
    Supports multiple visualization formats:
    - Linear flow (step-by-step)
    - Tree structure (branching flows)
    - Graph structure (complex flows with cycles)
    """
    
    def __init__(self, symbol_graph: Optional[SymbolGraph] = None):
        self.symbol_graph = symbol_graph
    
    def visualize_workflow(self, workflow: Workflow) -> ExecutionFlow:
        """Convert a workflow into a visualizable execution flow."""
        nodes = []
        edges = []
        
        # Convert workflow steps to flow nodes
        for i, step in enumerate(workflow.steps):
            node_type = self._map_step_type_to_flow_type(step.step_type)
            
            node = FlowNode(
                id=f"node_{i}",
                name=step.symbol_name,
                type=node_type,
                file_path=step.file_path,
                line_number=step.line_number,
                metadata={
                    "symbol_id": step.symbol_id,
                    "symbol_type": step.symbol_type.value,
                }
            )
            nodes.append(node)
        
        # Create edges between consecutive steps
        for i in range(len(nodes) - 1):
            edge = FlowEdge(
                source_id=nodes[i].id,
                target_id=nodes[i + 1].id,
                edge_type="sequential",
                metadata={"step_index": i},
            )
            edges.append(edge)
        
        return ExecutionFlow(
            id=workflow.id,
            name=workflow.name,
            description=workflow.description,
            nodes=nodes,
            edges=edges,
            entry_point=workflow.entry_point,
            exit_points=workflow.exit_points,
            metadata={
                "workflow_type": workflow.workflow_type.value,
                "confidence": workflow.confidence,
            },
        )
    
    def visualize_symbol_path(
        self,
        from_symbol: str,
        to_symbol: str,
        max_depth: int = 10
    ) -> Optional[ExecutionFlow]:
        """Visualize execution path between two symbols."""
        if not self.symbol_graph:
            return None
        
        # Get symbol IDs
        from_node = self.symbol_graph.get_node_by_name(from_symbol)
        to_node = self.symbol_graph.get_node_by_name(to_symbol)
        
        if not from_node or not to_node:
            return None
        
        # Find path
        path_ids = self.symbol_graph.find_path(from_node.id, to_node.id, max_depth)
        
        if not path_ids:
            return None
        
        # Convert path to flow
        nodes = []
        edges = []
        
        for i, path_id in enumerate(path_ids):
            node = self.symbol_graph.get_node(path_id)
            if node:
                node_type = FlowNodeType.ENTRY if i == 0 else FlowNodeType.PROCESSING
                if i == len(path_ids) - 1:
                    node_type = FlowNodeType.EXIT
                
                flow_node = FlowNode(
                    id=f"node_{i}",
                    name=node.name,
                    type=node_type,
                    file_path=node.file_path,
                    line_number=node.line_start,
                    metadata={
                        "symbol_id": node.id,
                        "symbol_type": node.type.value,
                    }
                )
                nodes.append(flow_node)
        
        # Create edges
        for i in range(len(nodes) - 1):
            edge = FlowEdge(
                source_id=nodes[i].id,
                target_id=nodes[i + 1].id,
                edge_type="call",
                metadata={"path_index": i},
            )
            edges.append(edge)
        
        return ExecutionFlow(
            id=f"path_{from_symbol}_to_{to_symbol}",
            name=f"Path: {from_symbol} → {to_symbol}",
            description=f"Execution path from {from_symbol} to {to_symbol}",
            nodes=nodes,
            edges=edges,
            entry_point=from_symbol,
            exit_points=[to_symbol],
            metadata={
                "path_length": len(path_ids),
                "max_depth": max_depth,
            },
        )
    
    def visualize_api_flow(self, route: str) -> Optional[ExecutionFlow]:
        """Visualize API request flow for a route."""
        if not self.symbol_graph:
            return None
        
        # Find route node
        route_node = self.symbol_graph.get_node_by_name(route)
        if not route_node:
            return None
        
        # Trace call chain from route
        nodes = []
        edges = []
        visited = {route_node.id}
        queue = [(route_node.id, 0)]
        max_depth = 10
        
        while queue and len(nodes) < max_depth:
            current_id, depth = queue.pop(0)
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            # Determine node type
            if depth == 0:
                node_type = FlowNodeType.ENTRY
            elif depth == max_depth - 1:
                node_type = FlowNodeType.EXIT
            else:
                node_type = FlowNodeType.PROCESSING
            
            # Special handling for database operations
            if "database" in node.name.lower() or "db" in node.name.lower():
                node_type = FlowNodeType.DATABASE
            
            flow_node = FlowNode(
                id=f"node_{depth}",
                name=node.name,
                type=node_type,
                file_path=node.file_path,
                line_number=node.line_start,
                metadata={
                    "symbol_id": node.id,
                    "symbol_type": node.type.value,
                }
            )
            nodes.append(flow_node)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        # Create edges
        for i in range(len(nodes) - 1):
            edge = FlowEdge(
                source_id=nodes[i].id,
                target_id=nodes[i + 1].id,
                edge_type="http_call" if i == 0 else "function_call",
                metadata={"depth": i},
            )
            edges.append(edge)
        
        return ExecutionFlow(
            id=f"api_flow_{route}",
            name=f"API Flow: {route}",
            description=f"HTTP request flow for {route}",
            nodes=nodes,
            edges=edges,
            entry_point=route,
            exit_points=[nodes[-1].name] if nodes else [],
            metadata={
                "route": route,
                "depth": len(nodes),
            },
        )
    
    def visualize_database_flow(self, table_name: str) -> Optional[ExecutionFlow]:
        """Visualize database operation flow."""
        if not self.symbol_graph:
            return None
        
        # Find database model node
        model_node = self.symbol_graph.get_node_by_name(table_name)
        if not model_node:
            return None
        
        nodes = []
        edges = []
        
        # Add database node
        db_node = FlowNode(
            id="db_node",
            name=f"Table: {table_name}",
            type=FlowNodeType.DATABASE,
            file_path=model_node.file_path,
            line_number=model_node.line_start,
            metadata={
                "symbol_id": model_node.id,
                "symbol_type": model_node.type.value,
            }
        )
        nodes.append(db_node)
        
        # Find symbols that use this table
        dependents = []
        for edge in self.symbol_graph.edges:
            if edge.edge_type == EdgeType.DEPENDS_ON:
                target = self.symbol_graph.get_node(edge.target_id)
                source = self.symbol_graph.get_node(edge.source_id)
                if target and target.name == table_name and source:
                    dependents.append(source)
        
        # Add dependent nodes
        for i, dep in enumerate(dependents[:5]):  # Limit to 5 dependents
            dep_node = FlowNode(
                id=f"dep_{i}",
                name=dep.name,
                type=FlowNodeType.PROCESSING,
                file_path=dep.file_path,
                line_number=dep.line_start,
                metadata={
                    "symbol_id": dep.id,
                    "symbol_type": dep.type.value,
                }
            )
            nodes.append(dep_node)
            
            # Create edge from dependent to database
            edge = FlowEdge(
                source_id=dep_node.id,
                target_id=db_node.id,
                edge_type="database_access",
                metadata={"access_type": "read/write"},
            )
            edges.append(edge)
        
        return ExecutionFlow(
            id=f"db_flow_{table_name}",
            name=f"Database Flow: {table_name}",
            description=f"Database access flow for {table_name}",
            nodes=nodes,
            edges=edges,
            entry_point=dependents[0].name if dependents else table_name,
            exit_points=[table_name],
            metadata={
                "table": table_name,
                "dependent_count": len(dependents),
            },
        )
    
    def format_for_ui(self, flow: ExecutionFlow) -> Dict[str, Any]:
        """Format execution flow for UI rendering."""
        return {
            "flow": flow.to_dict(),
            "render_options": {
                "layout": "vertical" if len(flow.nodes) > 5 else "horizontal",
                "show_metadata": True,
                "highlight_entry_exit": True,
                "animate": True,
            },
        }
    
    def format_as_text(self, flow: ExecutionFlow) -> str:
        """Format execution flow as text (for CLI display)."""
        lines = [f"Execution Flow: {flow.name}"]
        lines.append(f"Description: {flow.description}")
        lines.append("")
        
        for i, node in enumerate(flow.nodes):
            prefix = "↓" if i < len(flow.nodes) - 1 else "✓"
            type_indicator = {
                FlowNodeType.ENTRY: "→",
                FlowNodeType.PROCESSING: "→",
                FlowNodeType.EXIT: "→",
                FlowNodeType.ASYNC: "~",
                FlowNodeType.DATABASE: "◉",
                FlowNodeType.QUEUE: "◇",
            }.get(node.type, "→")
            
            lines.append(f"{prefix} {type_indicator} {node.name}")
            lines.append(f"   File: {node.file_path}:{node.line_number}")
            lines.append("")
        
        return "\n".join(lines)
    
    def _map_step_type_to_flow_type(self, step_type: str) -> FlowNodeType:
        """Map workflow step type to flow node type."""
        mapping = {
            "entry": FlowNodeType.ENTRY,
            "processing": FlowNodeType.PROCESSING,
            "exit": FlowNodeType.EXIT,
            "error": FlowNodeType.ERROR,
            "async": FlowNodeType.ASYNC,
        }
        return mapping.get(step_type, FlowNodeType.PROCESSING)
