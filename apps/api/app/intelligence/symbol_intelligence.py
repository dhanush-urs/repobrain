"""
symbol_intelligence.py — Symbol Intelligence for code navigation.

Ask Repo should answer:
- Where is createUser implemented?
- Who calls login()?
- What depends on UserService?
- Which classes implement Repository?
- What files use JWT?
- Where is this interface used?

Returns:
- Definition
- Calls
- Called By
- Dependencies
- Imports
- Exports
- Implementations
- Inheritance
- Related files
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple, Any
from enum import Enum

from app.graph.symbol_graph import SymbolGraph, SymbolType, EdgeType

logger = __import__("logging").getLogger(__name__)


@dataclass
class SymbolDefinition:
    """Symbol definition information."""
    symbol_id: str
    name: str
    qualified_name: str
    type: SymbolType
    file_path: str
    line_start: int
    line_end: int
    signature: Optional[str]
    documentation: Optional[str]
    visibility: str
    annotations: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol_id": self.symbol_id,
            "name": self.name,
            "qualified_name": self.qualified_name,
            "type": self.type.value,
            "file_path": self.file_path,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "signature": self.signature,
            "documentation": self.documentation,
            "visibility": self.visibility,
            "annotations": self.annotations,
        }


@dataclass
class SymbolRelationship:
    """Relationship information for a symbol."""
    relationship_type: str
    related_symbol_id: str
    related_symbol_name: str
    related_symbol_type: SymbolType
    file_path: str
    line_number: int
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "relationship_type": self.relationship_type,
            "related_symbol_id": self.related_symbol_id,
            "related_symbol_name": self.related_symbol_name,
            "related_symbol_type": self.related_symbol_type.value,
            "file_path": self.file_path,
            "line_number": self.line_number,
        }


@dataclass
class SymbolIntelligenceResult:
    """Complete symbol intelligence result."""
    definition: Optional[SymbolDefinition]
    calls: List[SymbolRelationship]
    called_by: List[SymbolRelationship]
    dependencies: List[SymbolRelationship]
    dependents: List[SymbolRelationship]
    imports: List[SymbolRelationship]
    imported_by: List[SymbolRelationship]
    implementations: List[SymbolRelationship]
    implements: List[SymbolRelationship]
    extends: List[SymbolRelationship]
    extended_by: List[SymbolRelationship]
    related_files: List[str]
    confidence: float
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "definition": self.definition.to_dict() if self.definition else None,
            "calls": [r.to_dict() for r in self.calls],
            "called_by": [r.to_dict() for r in self.called_by],
            "dependencies": [r.to_dict() for r in self.dependencies],
            "dependents": [r.to_dict() for r in self.dependents],
            "imports": [r.to_dict() for r in self.imports],
            "imported_by": [r.to_dict() for r in self.imported_by],
            "implementations": [r.to_dict() for r in self.implementations],
            "implements": [r.to_dict() for r in self.implements],
            "extends": [r.to_dict() for r in self.extends],
            "extended_by": [r.to_dict() for r in self.extended_by],
            "related_files": self.related_files,
            "confidence": self.confidence,
        }


class SymbolIntelligence:
    """
    Provides symbol-level intelligence for code navigation.
    
    Answers questions like:
    - Where is X implemented?
    - Who calls X?
    - What depends on X?
    - Which classes implement X?
    - What files use X?
    """
    
    def __init__(self, symbol_graph: SymbolGraph):
        self.symbol_graph = symbol_graph
    
    def find_definition(self, symbol_name: str) -> Optional[SymbolDefinition]:
        """Find where a symbol is defined."""
        node = self.symbol_graph.get_node_by_name(symbol_name)
        
        if not node:
            return None
        
        return SymbolDefinition(
            symbol_id=node.id,
            name=node.name,
            qualified_name=node.qualified_name,
            type=node.type,
            file_path=node.file_path,
            line_start=node.line_start,
            line_end=node.line_end,
            signature=node.signature,
            documentation=node.documentation,
            visibility=node.visibility.value,
            annotations=node.annotations,
        )
    
    def find_calls(self, symbol_name: str) -> List[SymbolRelationship]:
        """Find all symbols that this symbol calls."""
        node = self.symbol_graph.get_node_by_name(symbol_name)
        
        if not node:
            return []
        
        relationships = []
        neighbors = self.symbol_graph.get_neighbors(node.id, EdgeType.CALLS)
        
        for neighbor_id, _ in neighbors:
            neighbor = self.symbol_graph.get_node(neighbor_id)
            if neighbor:
                relationships.append(SymbolRelationship(
                    relationship_type="CALLS",
                    related_symbol_id=neighbor.id,
                    related_symbol_name=neighbor.name,
                    related_symbol_type=neighbor.type,
                    file_path=neighbor.file_path,
                    line_number=neighbor.line_start,
                ))
        
        return relationships
    
    def find_called_by(self, symbol_name: str) -> List[SymbolRelationship]:
        """Find all symbols that call this symbol."""
        node = self.symbol_graph.get_node_by_name(symbol_name)
        
        if not node:
            return []
        
        relationships = []
        # Use CALLS edge type with incoming direction to find callers
        neighbors = self.symbol_graph.get_neighbors(node.id, EdgeType.CALLS, direction="incoming")
        
        for neighbor_id, _ in neighbors:
            neighbor = self.symbol_graph.get_node(neighbor_id)
            if neighbor:
                relationships.append(SymbolRelationship(
                    relationship_type="CALLED_BY",
                    related_symbol_id=neighbor.id,
                    related_symbol_name=neighbor.name,
                    related_symbol_type=neighbor.type,
                    file_path=neighbor.file_path,
                    line_number=neighbor.line_start,
                ))
        
        return relationships
    
    def find_dependencies(self, symbol_name: str) -> List[SymbolRelationship]:
        """Find all symbols this symbol depends on."""
        node = self.symbol_graph.get_node_by_name(symbol_name)
        
        if not node:
            return []
        
        relationships = []
        
        # Check DEPENDS_ON edges
        for edge_type in [EdgeType.DEPENDS_ON, EdgeType.IMPORTS, EdgeType.USES]:
            neighbors = self.symbol_graph.get_neighbors(node.id, edge_type)
            for neighbor_id, _ in neighbors:
                neighbor = self.symbol_graph.get_node(neighbor_id)
                if neighbor:
                    relationships.append(SymbolRelationship(
                        relationship_type=edge_type.value,
                        related_symbol_id=neighbor.id,
                        related_symbol_name=neighbor.name,
                        related_symbol_type=neighbor.type,
                        file_path=neighbor.file_path,
                        line_number=neighbor.line_start,
                    ))
        
        return relationships
    
    def find_dependents(self, symbol_name: str) -> List[SymbolRelationship]:
        """Find all symbols that depend on this symbol."""
        node = self.symbol_graph.get_node_by_name(symbol_name)
        
        if not node:
            return []
        
        relationships = []
        
        # Check incoming DEPENDS_ON edges
        for edge_type in [EdgeType.DEPENDS_ON, EdgeType.IMPORTS, EdgeType.USES]:
            neighbors = self.symbol_graph.get_neighbors(node.id, edge_type, direction="incoming")
            for neighbor_id, _ in neighbors:
                neighbor = self.symbol_graph.get_node(neighbor_id)
                if neighbor:
                    relationships.append(SymbolRelationship(
                        relationship_type=f"DEPENDED_BY_{edge_type.value}",
                        related_symbol_id=neighbor.id,
                        related_symbol_name=neighbor.name,
                        related_symbol_type=neighbor.type,
                        file_path=neighbor.file_path,
                        line_number=neighbor.line_start,
                    ))
        
        return relationships
    
    def find_implementations(self, interface_name: str) -> List[SymbolRelationship]:
        """Find all classes that implement an interface."""
        node = self.symbol_graph.get_node_by_name(interface_name)
        
        if not node:
            return []
        
        relationships = []
        neighbors = self.symbol_graph.get_neighbors(node.id, EdgeType.IMPLEMENTS, direction="incoming")
        
        for neighbor_id, _ in neighbors:
            neighbor = self.symbol_graph.get_node(neighbor_id)
            if neighbor:
                relationships.append(SymbolRelationship(
                    relationship_type="IMPLEMENTED_BY",
                    related_symbol_id=neighbor.id,
                    related_symbol_name=neighbor.name,
                    related_symbol_type=neighbor.type,
                    file_path=neighbor.file_path,
                    line_number=neighbor.line_start,
                ))
        
        return relationships
    
    def find_implements(self, class_name: str) -> List[SymbolRelationship]:
        """Find all interfaces that a class implements."""
        node = self.symbol_graph.get_node_by_name(class_name)
        
        if not node:
            return []
        
        relationships = []
        neighbors = self.symbol_graph.get_neighbors(node.id, EdgeType.IMPLEMENTS)
        
        for neighbor_id, _ in neighbors:
            neighbor = self.symbol_graph.get_node(neighbor_id)
            if neighbor:
                relationships.append(SymbolRelationship(
                    relationship_type="IMPLEMENTS",
                    related_symbol_id=neighbor.id,
                    related_symbol_name=neighbor.name,
                    related_symbol_type=neighbor.type,
                    file_path=neighbor.file_path,
                    line_number=neighbor.line_start,
                ))
        
        return relationships
    
    def find_extends(self, class_name: str) -> List[SymbolRelationship]:
        """Find all classes that this class extends."""
        node = self.symbol_graph.get_node_by_name(class_name)
        
        if not node:
            return []
        
        relationships = []
        neighbors = self.symbol_graph.get_neighbors(node.id, EdgeType.EXTENDS)
        
        for neighbor_id, _ in neighbors:
            neighbor = self.symbol_graph.get_node(neighbor_id)
            if neighbor:
                relationships.append(SymbolRelationship(
                    relationship_type="EXTENDS",
                    related_symbol_id=neighbor.id,
                    related_symbol_name=neighbor.name,
                    related_symbol_type=neighbor.type,
                    file_path=neighbor.file_path,
                    line_number=neighbor.line_start,
                ))
        
        return relationships
    
    def find_extended_by(self, class_name: str) -> List[SymbolRelationship]:
        """Find all classes that extend this class."""
        node = self.symbol_graph.get_node_by_name(class_name)
        
        if not node:
            return []
        
        relationships = []
        neighbors = self.symbol_graph.get_neighbors(node.id, EdgeType.EXTENDS, direction="incoming")
        
        for neighbor_id, _ in neighbors:
            neighbor = self.symbol_graph.get_node(neighbor_id)
            if neighbor:
                relationships.append(SymbolRelationship(
                    relationship_type="EXTENDED_BY",
                    related_symbol_id=neighbor.id,
                    related_symbol_name=neighbor.name,
                    related_symbol_type=neighbor.type,
                    file_path=neighbor.file_path,
                    line_number=neighbor.line_start,
                ))
        
        return relationships
    
    def find_files_using_symbol(self, symbol_name: str) -> List[str]:
        """Find all files that use a symbol."""
        node = self.symbol_graph.get_node_by_name(symbol_name)
        
        if not node:
            return []
        
        # Get all symbols that depend on this one
        dependents = self.find_dependents(symbol_name)
        
        # Collect unique file paths
        files = set()
        files.add(node.file_path)
        
        for rel in dependents:
            files.add(rel.file_path)
        
        return list(files)
    
    def find_symbols_in_file(self, file_path: str) -> List[SymbolDefinition]:
        """Find all symbols in a file."""
        nodes = self.symbol_graph.get_nodes_by_file(file_path)
        
        return [
            SymbolDefinition(
                symbol_id=node.id,
                name=node.name,
                qualified_name=node.qualified_name,
                type=node.type,
                file_path=node.file_path,
                line_start=node.line_start,
                line_end=node.line_end,
                signature=node.signature,
                documentation=node.documentation,
                visibility=node.visibility.value,
                annotations=node.annotations,
            )
            for node in nodes
        ]
    
    def get_complete_intelligence(self, symbol_name: str) -> SymbolIntelligenceResult:
        """Get complete intelligence for a symbol."""
        definition = self.find_definition(symbol_name)
        
        if not definition:
            return SymbolIntelligenceResult(
                definition=None,
                calls=[],
                called_by=[],
                dependencies=[],
                dependents=[],
                imports=[],
                imported_by=[],
                implementations=[],
                implements=[],
                extends=[],
                extended_by=[],
                related_files=[],
                confidence=0.0,
            )
        
        calls = self.find_calls(symbol_name)
        called_by = self.find_called_by(symbol_name)
        dependencies = self.find_dependencies(symbol_name)
        dependents = self.find_dependents(symbol_name)
        implementations = self.find_implementations(symbol_name)
        implements = self.find_implements(symbol_name)
        extends = self.find_extends(symbol_name)
        extended_by = self.find_extended_by(symbol_name)
        related_files = self.find_files_using_symbol(symbol_name)
        
        # Calculate confidence based on information completeness
        confidence = self._calculate_intelligence_confidence(
            definition, calls, called_by, dependencies, dependents
        )
        
        return SymbolIntelligenceResult(
            definition=definition,
            calls=calls,
            called_by=called_by,
            dependencies=dependencies,
            dependents=dependents,
            imports=[],  # Would be populated from IMPORTS edges
            imported_by=[],  # Would be populated from incoming IMPORTS edges
            implementations=implementations,
            implements=implements,
            extends=extends,
            extended_by=extended_by,
            related_files=related_files,
            confidence=confidence,
        )
    
    def _calculate_intelligence_confidence(
        self,
        definition: Optional[SymbolDefinition],
        calls: List[SymbolRelationship],
        called_by: List[SymbolRelationship],
        dependencies: List[SymbolRelationship],
        dependents: List[SymbolRelationship],
    ) -> float:
        """Calculate confidence score for symbol intelligence."""
        if not definition:
            return 0.0
        
        # Base confidence from having a definition
        confidence = 0.5
        
        # Add confidence for each type of relationship found
        if calls:
            confidence += 0.1
        if called_by:
            confidence += 0.1
        if dependencies:
            confidence += 0.1
        if dependents:
            confidence += 0.1
        
        # Cap at 1.0
        return min(confidence, 1.0)
    
    def search_symbols(self, query: str, limit: int = 20) -> List[SymbolDefinition]:
        """Search for symbols by name."""
        results = []
        query_lower = query.lower()
        
        for node in self.symbol_graph.nodes.values():
            if query_lower in node.name.lower() or query_lower in node.qualified_name.lower():
                results.append(SymbolDefinition(
                    symbol_id=node.id,
                    name=node.name,
                    qualified_name=node.qualified_name,
                    type=node.type,
                    file_path=node.file_path,
                    line_start=node.line_start,
                    line_end=node.line_end,
                    signature=node.signature,
                    documentation=node.documentation,
                    visibility=node.visibility.value,
                    annotations=node.annotations,
                ))
            
            if len(results) >= limit:
                break
        
        return results
    
    def get_symbols_by_type(self, symbol_type: SymbolType) -> List[SymbolDefinition]:
        """Get all symbols of a specific type."""
        nodes = self.symbol_graph.get_nodes_by_type(symbol_type)
        
        return [
            SymbolDefinition(
                symbol_id=node.id,
                name=node.name,
                qualified_name=node.qualified_name,
                type=node.type,
                file_path=node.file_path,
                line_start=node.line_start,
                line_end=node.line_end,
                signature=node.signature,
                documentation=node.documentation,
                visibility=node.visibility.value,
                annotations=node.annotations,
            )
            for node in nodes
        ]
    
    def trace_execution_path(
        self,
        from_symbol: str,
        to_symbol: str,
        max_depth: int = 10
    ) -> List[SymbolDefinition]:
        """Trace execution path between two symbols."""
        path_ids = self.symbol_graph.find_path(
            self._get_symbol_id(from_symbol),
            self._get_symbol_id(to_symbol),
            max_depth
        )
        
        if not path_ids:
            return []
        
        path = []
        for path_id in path_ids:
            node = self.symbol_graph.get_node(path_id)
            if node:
                path.append(SymbolDefinition(
                    symbol_id=node.id,
                    name=node.name,
                    qualified_name=node.qualified_name,
                    type=node.type,
                    file_path=node.file_path,
                    line_start=node.line_start,
                    line_end=node.line_end,
                    signature=node.signature,
                    documentation=node.documentation,
                    visibility=node.visibility.value,
                    annotations=node.annotations,
                ))
        
        return path
    
    def _get_symbol_id(self, symbol_name: str) -> str:
        """Get symbol ID from name."""
        node = self.symbol_graph.get_node_by_name(symbol_name)
        return node.id if node else ""
