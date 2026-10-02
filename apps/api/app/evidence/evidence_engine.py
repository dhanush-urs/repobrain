"""
evidence_engine.py — Evidence Engine for answer verification.

Every answer must contain evidence:
- Files Used
- Functions Used
- Classes Used
- Routes Used
- Tables Used
- Configurations Used
- Workflows Used
- Graph Nodes Used
- Repository Brain Sections Used

Never answer without evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any
from enum import Enum

from app.graph.symbol_graph import SymbolGraph, SymbolType, EdgeType
from app.brain.repository_brain import RepositoryBrain

logger = __import__("logging").getLogger(__name__)


class EvidenceType(Enum):
    """Types of evidence."""
    FILE = "file"
    FUNCTION = "function"
    CLASS = "class"
    ROUTE = "route"
    TABLE = "table"
    CONFIGURATION = "configuration"
    WORKFLOW = "workflow"
    GRAPH_NODE = "graph_node"
    BRAIN_SECTION = "brain_section"
    SYMBOL = "symbol"


@dataclass
class EvidenceItem:
    """A single piece of evidence."""
    type: EvidenceType
    id: str
    name: str
    source: str
    confidence: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type.value,
            "id": self.id,
            "name": self.name,
            "source": self.source,
            "confidence": self.confidence,
            "metadata": self.metadata,
        }


@dataclass
class EvidenceSet:
    """Complete evidence set for an answer."""
    files_used: List[EvidenceItem] = field(default_factory=list)
    functions_used: List[EvidenceItem] = field(default_factory=list)
    classes_used: List[EvidenceItem] = field(default_factory=list)
    routes_used: List[EvidenceItem] = field(default_factory=list)
    tables_used: List[EvidenceItem] = field(default_factory=list)
    configurations_used: List[EvidenceItem] = field(default_factory=list)
    workflows_used: List[EvidenceItem] = field(default_factory=list)
    graph_nodes_used: List[EvidenceItem] = field(default_factory=list)
    brain_sections_used: List[EvidenceItem] = field(default_factory=list)
    total_evidence_count: int = 0
    overall_confidence: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "files_used": [e.to_dict() for e in self.files_used],
            "functions_used": [e.to_dict() for e in self.functions_used],
            "classes_used": [e.to_dict() for e in self.classes_used],
            "routes_used": [e.to_dict() for e in self.routes_used],
            "tables_used": [e.to_dict() for e in self.tables_used],
            "configurations_used": [e.to_dict() for e in self.configurations_used],
            "workflows_used": [e.to_dict() for e in self.workflows_used],
            "graph_nodes_used": [e.to_dict() for e in self.graph_nodes_used],
            "brain_sections_used": [e.to_dict() for e in self.brain_sections_used],
            "total_evidence_count": self.total_evidence_count,
            "overall_confidence": self.overall_confidence,
        }
    
    def has_evidence(self) -> bool:
        """Check if any evidence exists."""
        return self.total_evidence_count > 0


class EvidenceEngine:
    """
    Extracts evidence from answers and intelligence sources.
    
    Ensures every answer is backed by traceable evidence from:
    - Symbol Graph
    - Repository Brain
    - Workflow Graph
    - Configuration files
    """
    
    def __init__(
        self,
        symbol_graph: Optional[SymbolGraph] = None,
        repository_brain: Optional[RepositoryBrain] = None,
        workflows: Optional[List[Any]] = None,
    ):
        self.symbol_graph = symbol_graph
        self.repository_brain = repository_brain
        self.workflows = workflows or []
    
    def extract_evidence(
        self,
        answer: str,
        referenced_symbols: Optional[List[str]] = None,
        referenced_files: Optional[List[str]] = None,
    ) -> EvidenceSet:
        """
        Extract evidence from an answer.
        
        Args:
            answer: The generated answer text
            referenced_symbols: Symbols explicitly referenced in the answer
            referenced_files: Files explicitly referenced in the answer
        
        Returns:
            Complete evidence set
        """
        evidence_set = EvidenceSet()
        
        # Extract evidence from answer text
        self._extract_from_answer_text(answer, evidence_set)
        
        # Add explicitly referenced symbols
        if referenced_symbols:
            self._add_symbol_evidence(referenced_symbols, evidence_set)
        
        # Add explicitly referenced files
        if referenced_files:
            self._add_file_evidence(referenced_files, evidence_set)
        
        # Calculate overall confidence
        evidence_set.overall_confidence = self._calculate_overall_confidence(evidence_set)
        evidence_set.total_evidence_count = self._count_total_evidence(evidence_set)
        
        return evidence_set
    
    def _extract_from_answer_text(self, answer: str, evidence_set: EvidenceSet) -> None:
        """Extract evidence from answer text using pattern matching."""
        import re
        
        # Extract file paths
        file_patterns = [
            r'[\w/]+\.py',
            r'[\w/]+\.js',
            r'[\w/]+\.go',
            r'[\w/]+\.java',
            r'[\w/]+\.ts',
            r'[\w/]+\.tsx',
        ]
        
        for pattern in file_patterns:
            matches = re.findall(pattern, answer)
            for match in matches:
                self._add_file_evidence([match], evidence_set)
        
        # Extract function names (snake_case)
        function_matches = re.findall(r'\b[a-z_][a-z0-9_]{2,}\b', answer)
        for match in function_matches:
            self._add_function_evidence([match], evidence_set)
        
        # Extract class names (CamelCase)
        class_matches = re.findall(r'\b[A-Z][a-zA-Z0-9]*\b', answer)
        for match in class_matches:
            self._add_class_evidence([match], evidence_set)
        
        # Extract routes
        route_matches = re.findall(r'/[a-zA-Z0-9/_-]+', answer)
        for match in route_matches:
            self._add_route_evidence([match], evidence_set)
    
    def _add_symbol_evidence(self, symbol_names: List[str], evidence_set: EvidenceSet) -> None:
        """Add evidence for referenced symbols."""
        if not self.symbol_graph:
            return
        
        for symbol_name in symbol_names:
            # Try to find symbol in graph
            node = self.symbol_graph.get_node_by_name(symbol_name)
            if node:
                evidence_item = EvidenceItem(
                    type=EvidenceType.SYMBOL,
                    id=node.id,
                    name=node.name,
                    source=node.file_path,
                    confidence=1.0,
                    metadata={
                        "type": node.type.value,
                        "line": node.line_start,
                    }
                )
                
                # Add to appropriate category
                if node.type == SymbolType.FUNCTION or node.type == SymbolType.METHOD:
                    evidence_set.functions_used.append(evidence_item)
                elif node.type == SymbolType.CLASS:
                    evidence_set.classes_used.append(evidence_item)
                elif node.type == SymbolType.ROUTE:
                    evidence_set.routes_used.append(evidence_item)
                else:
                    evidence_set.graph_nodes_used.append(evidence_item)
    
    def _add_file_evidence(self, file_paths: List[str], evidence_set: EvidenceSet) -> None:
        """Add evidence for referenced files."""
        for file_path in file_paths:
            # Check if file exists in symbol graph
            if self.symbol_graph:
                nodes = self.symbol_graph.get_nodes_by_file(file_path)
                if nodes:
                    evidence_item = EvidenceItem(
                        type=EvidenceType.FILE,
                        id=file_path,
                        name=file_path,
                        source=file_path,
                        confidence=1.0,
                        metadata={
                            "symbol_count": len(nodes),
                        }
                    )
                    evidence_set.files_used.append(evidence_item)
                else:
                    # File not in graph, add with lower confidence
                    evidence_item = EvidenceItem(
                        type=EvidenceType.FILE,
                        id=file_path,
                        name=file_path,
                        source="answer_text",
                        confidence=0.5,
                    )
                    evidence_set.files_used.append(evidence_item)
    
    def _add_function_evidence(self, function_names: List[str], evidence_set: EvidenceSet) -> None:
        """Add evidence for referenced functions."""
        self._add_symbol_evidence(function_names, evidence_set)
    
    def _add_class_evidence(self, class_names: List[str], evidence_set: EvidenceSet) -> None:
        """Add evidence for referenced classes."""
        self._add_symbol_evidence(class_names, evidence_set)
    
    def _add_route_evidence(self, routes: List[str], evidence_set: EvidenceSet) -> None:
        """Add evidence for referenced routes."""
        if not self.symbol_graph:
            return
        
        for route in routes:
            # Try to find route in graph
            for node in self.symbol_graph.nodes.values():
                if node.type == SymbolType.ROUTE and route in node.name:
                    evidence_item = EvidenceItem(
                        type=EvidenceType.ROUTE,
                        id=node.id,
                        name=node.name,
                        source=node.file_path,
                        confidence=1.0,
                        metadata={
                            "line": node.line_start,
                        }
                    )
                    evidence_set.routes_used.append(evidence_item)
                    break
    
    def extract_from_repository_brain(self, sections: List[str], evidence_set: EvidenceSet) -> None:
        """Extract evidence from Repository Brain sections."""
        if not self.repository_brain:
            return
        
        for section in sections:
            evidence_item = EvidenceItem(
                type=EvidenceType.BRAIN_SECTION,
                id=section,
                name=section,
                source="repository_brain",
                confidence=1.0,
            )
            evidence_set.brain_sections_used.append(evidence_item)
    
    def extract_from_workflows(self, workflow_names: List[str], evidence_set: EvidenceSet) -> None:
        """Extract evidence from workflows."""
        for workflow_name in workflow_names:
            # Try to find workflow
            for workflow in self.workflows:
                if workflow.name == workflow_name:
                    evidence_item = EvidenceItem(
                        type=EvidenceType.WORKFLOW,
                        id=workflow.id,
                        name=workflow.name,
                        source="workflow_graph",
                        confidence=workflow.confidence,
                        metadata={
                            "type": workflow.workflow_type.value,
                            "steps": len(workflow.steps),
                        }
                    )
                    evidence_set.workflows_used.append(evidence_item)
                    break
    
    def extract_from_database_schema(self, table_names: List[str], evidence_set: EvidenceSet) -> None:
        """Extract evidence from database schema."""
        if not self.repository_brain:
            return
        
        for table_name in table_names:
            # Check if table exists in database summary
            for table in self.repository_brain.database_summary.tables:
                if table["name"] == table_name:
                    evidence_item = EvidenceItem(
                        type=EvidenceType.TABLE,
                        id=table_name,
                        name=table_name,
                        source="database_schema",
                        confidence=self.repository_brain.database_summary.confidence,
                        metadata=table,
                    )
                    evidence_set.tables_used.append(evidence_item)
                    break
    
    def extract_from_configuration(self, config_keys: List[str], evidence_set: EvidenceSet) -> None:
        """Extract evidence from configuration."""
        for config_key in config_keys:
            evidence_item = EvidenceItem(
                type=EvidenceType.CONFIGURATION,
                id=config_key,
                name=config_key,
                source="configuration",
                confidence=0.8,
            )
            evidence_set.configurations_used.append(evidence_item)
    
    def _calculate_overall_confidence(self, evidence_set: EvidenceSet) -> float:
        """Calculate overall confidence from evidence."""
        # Count actual evidence items instead of relying on cached count
        total_count = self._count_total_evidence(evidence_set)
        if total_count == 0:
            return 0.0
        
        # Average confidence of all evidence items
        all_evidence = (
            evidence_set.files_used +
            evidence_set.functions_used +
            evidence_set.classes_used +
            evidence_set.routes_used +
            evidence_set.tables_used +
            evidence_set.configurations_used +
            evidence_set.workflows_used +
            evidence_set.graph_nodes_used +
            evidence_set.brain_sections_used
        )
        
        if not all_evidence:
            return 0.0
        
        total_confidence = sum(e.confidence for e in all_evidence)
        return total_confidence / len(all_evidence)
    
    def _count_total_evidence(self, evidence_set: EvidenceSet) -> int:
        """Count total evidence items."""
        return (
            len(evidence_set.files_used) +
            len(evidence_set.functions_used) +
            len(evidence_set.classes_used) +
            len(evidence_set.routes_used) +
            len(evidence_set.tables_used) +
            len(evidence_set.configurations_used) +
            len(evidence_set.workflows_used) +
            len(evidence_set.graph_nodes_used) +
            len(evidence_set.brain_sections_used)
        )
    
    def validate_answer(self, answer: str, evidence_set: EvidenceSet) -> bool:
        """
        Validate that an answer has sufficient evidence.
        
        Returns True if answer has evidence, False otherwise.
        """
        if not evidence_set.has_evidence():
            logger.warning("Answer has no evidence")
            return False
        
        # Check if confidence is sufficient
        if evidence_set.overall_confidence < 0.5:
            logger.warning(f"Answer has low confidence: {evidence_set.overall_confidence}")
            return False
        
        return True
    
    def format_evidence_for_display(self, evidence_set: EvidenceSet) -> str:
        """Format evidence for display in answer."""
        if not evidence_set.has_evidence():
            return "No evidence available."
        
        lines = ["\n\n**Evidence:**"]
        
        if evidence_set.files_used:
            lines.append("\n**Files Used:**")
            for file in evidence_set.files_used:
                lines.append(f"- {file.name} ({file.source})")
        
        if evidence_set.functions_used:
            lines.append("\n**Functions Used:**")
            for func in evidence_set.functions_used:
                lines.append(f"- {func.name} in {func.source}")
        
        if evidence_set.classes_used:
            lines.append("\n**Classes Used:**")
            for cls in evidence_set.classes_used:
                lines.append(f"- {cls.name} in {cls.source}")
        
        if evidence_set.routes_used:
            lines.append("\n**Routes Used:**")
            for route in evidence_set.routes_used:
                lines.append(f"- {route.name}")
        
        if evidence_set.tables_used:
            lines.append("\n**Tables Used:**")
            for table in evidence_set.tables_used:
                lines.append(f"- {table.name}")
        
        if evidence_set.workflows_used:
            lines.append("\n**Workflows Used:**")
            for workflow in evidence_set.workflows_used:
                lines.append(f"- {workflow.name}")
        
        if evidence_set.brain_sections_used:
            lines.append("\n**Repository Brain Sections Used:**")
            for section in evidence_set.brain_sections_used:
                lines.append(f"- {section.name}")
        
        lines.append(f"\n**Overall Confidence:** {evidence_set.overall_confidence:.1%}")
        
        return "\n".join(lines)
