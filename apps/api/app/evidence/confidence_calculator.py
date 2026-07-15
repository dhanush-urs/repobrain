"""
confidence_calculator.py — Evidence-Based Confidence scoring system.

Removes arbitrary confidence scores. Calculates confidence from evidence.

Example:
- Technology: 100% (go.mod, main.go, Dockerfile)
- Architecture: 92% (folder hierarchy, dependency graph, imports)
- Workflow: 98% (Controller → Service → Repository → Database)

Confidence must be reproducible.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any
from enum import Enum

from app.graph.symbol_graph import SymbolGraph, SymbolType, EdgeType
from app.brain.repository_brain import RepositoryBrain
from app.evidence.evidence_engine import EvidenceSet

logger = __import__("logging").getLogger(__name__)


class ConfidenceCategory(Enum):
    """Categories for confidence calculation."""
    TECHNOLOGY = "technology"
    ARCHITECTURE = "architecture"
    WORKFLOW = "workflow"
    API = "api"
    DATABASE = "database"
    SECURITY = "security"
    DEPLOYMENT = "deployment"
    SYMBOL = "symbol"
    GENERAL = "general"


@dataclass
class ConfidenceScore:
    """Evidence-based confidence score."""
    category: ConfidenceCategory
    score: float
    evidence_count: int
    evidence_sources: List[str]
    calculation_method: str
    reproducible: bool
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category.value,
            "score": self.score,
            "evidence_count": self.evidence_count,
            "evidence_sources": self.evidence_sources,
            "calculation_method": self.calculation_method,
            "reproducible": self.reproducible,
            "metadata": self.metadata,
        }


class ConfidenceCalculator:
    """
    Calculates evidence-based confidence scores.
    
    Rules:
    - Confidence is calculated from evidence, not arbitrary
    - Same evidence → same confidence (reproducible)
    - More diverse evidence = higher confidence
    - Evidence from multiple sources = higher confidence
    """
    
    def __init__(self):
        self.evidence_weights = {
            "manifest_file": 0.95,      # go.mod, package.json, etc.
            "source_code": 0.85,         # Actual source files
            "configuration": 0.80,      # Config files
            "documentation": 0.60,     # README, docs
            "inference": 0.50,          # Inferred from patterns
        }
    
    def calculate_technology_confidence(
        self,
        manifest_files: List[str],
        source_files: List[str],
        config_files: List[str]
    ) -> ConfidenceScore:
        """
        Calculate technology confidence from evidence.
        
        Example:
        - go.mod found: +0.95
        - main.go found: +0.85
        - Dockerfile found: +0.80
        - Total: Weighted average
        """
        evidence_sources = []
        total_weight = 0
        total_score = 0
        
        # Check manifest files
        for manifest in manifest_files:
            if manifest in ["go.mod", "package.json", "requirements.txt", "Cargo.toml", "pom.xml"]:
                evidence_sources.append(f"Manifest: {manifest}")
                total_weight += self.evidence_weights["manifest_file"]
                total_score += self.evidence_weights["manifest_file"]
        
        # Check source files
        if source_files:
            evidence_sources.append(f"Source files: {len(source_files)}")
            total_weight += self.evidence_weights["source_code"]
            total_score += self.evidence_weights["source_code"]
        
        # Check config files
        for config in config_files:
            if config in ["Dockerfile", "docker-compose.yml", ".env"]:
                evidence_sources.append(f"Config: {config}")
                total_weight += self.evidence_weights["configuration"]
                total_score += self.evidence_weights["configuration"]
        
        # Calculate final score
        if total_weight == 0:
            score = 0.0
        else:
            score = total_score / total_weight
        
        return ConfidenceScore(
            category=ConfidenceCategory.TECHNOLOGY,
            score=score,
            evidence_count=len(evidence_sources),
            evidence_sources=evidence_sources,
            calculation_method="weighted_average",
            reproducible=True,
            metadata={
                "manifest_files": manifest_files,
                "source_file_count": len(source_files),
                "config_files": config_files,
            },
        )
    
    def calculate_architecture_confidence(
        self,
        folder_hierarchy: Dict[str, List[str]],
        dependency_graph: List[Tuple[str, str]],
        import_graph: List[Tuple[str, str]]
    ) -> ConfidenceScore:
        """
        Calculate architecture confidence from evidence.
        
        Example:
        - Folder hierarchy: +0.85
        - Dependency graph: +0.80
        - Import graph: +0.75
        """
        evidence_sources = []
        total_weight = 0
        total_score = 0
        
        # Check folder hierarchy
        if folder_hierarchy:
            evidence_sources.append(f"Folder hierarchy: {len(folder_hierarchy)} folders")
            total_weight += self.evidence_weights["source_code"]
            total_score += self.evidence_weights["source_code"]
        
        # Check dependency graph
        if dependency_graph:
            evidence_sources.append(f"Dependency graph: {len(dependency_graph)} edges")
            total_weight += self.evidence_weights["source_code"]
            total_score += self.evidence_weights["source_code"] * 0.95
        
        # Check import graph
        if import_graph:
            evidence_sources.append(f"Import graph: {len(import_graph)} imports")
            total_weight += self.evidence_weights["source_code"]
            total_score += self.evidence_weights["source_code"] * 0.90
        
        # Calculate final score
        if total_weight == 0:
            score = 0.0
        else:
            score = total_score / total_weight
        
        return ConfidenceScore(
            category=ConfidenceCategory.ARCHITECTURE,
            score=score,
            evidence_count=len(evidence_sources),
            evidence_sources=evidence_sources,
            calculation_method="weighted_average",
            reproducible=True,
            metadata={
                "folder_count": len(folder_hierarchy),
                "dependency_count": len(dependency_graph),
                "import_count": len(import_graph),
            },
        )
    
    def calculate_workflow_confidence(
        self,
        call_chain: List[str],
        symbol_graph: Optional[SymbolGraph] = None
    ) -> ConfidenceScore:
        """
        Calculate workflow confidence from evidence.
        
        Example:
        - Controller → Service → Repository → Database
        - Each step verified in symbol graph: +0.25
        - Total: 1.0 (100%)
        """
        evidence_sources = []
        verified_steps = 0
        
        if symbol_graph:
            for step in call_chain:
                node = symbol_graph.get_node_by_name(step)
                if node:
                    verified_steps += 1
                    evidence_sources.append(f"Verified: {step} in {node.file_path}")
                else:
                    evidence_sources.append(f"Unverified: {step}")
        else:
            # No symbol graph, can't verify
            verified_steps = 0
            evidence_sources = [f"Unverified: {step}" for step in call_chain]
        
        # Calculate score based on verification ratio
        if call_chain:
            score = verified_steps / len(call_chain)
        else:
            score = 0.0
        
        return ConfidenceScore(
            category=ConfidenceCategory.WORKFLOW,
            score=score,
            evidence_count=len(evidence_sources),
            evidence_sources=evidence_sources,
            calculation_method="verification_ratio",
            reproducible=True,
            metadata={
                "total_steps": len(call_chain),
                "verified_steps": verified_steps,
                "call_chain": call_chain,
            },
        )
    
    def calculate_api_confidence(
        self,
        route_definitions: List[Dict[str, Any]],
        symbol_graph: Optional[SymbolGraph] = None
    ) -> ConfidenceScore:
        """
        Calculate API confidence from evidence.
        
        Example:
        - Route definitions found: +0.85
        - Verified in symbol graph: +0.10
        """
        evidence_sources = []
        total_weight = 0
        total_score = 0
        
        # Check route definitions
        if route_definitions:
            evidence_sources.append(f"Route definitions: {len(route_definitions)}")
            total_weight += self.evidence_weights["source_code"]
            total_score += self.evidence_weights["source_code"]
        
        # Verify in symbol graph
        if symbol_graph:
            route_nodes = symbol_graph.get_nodes_by_type(SymbolType.ROUTE)
            if route_nodes:
                evidence_sources.append(f"Verified routes in graph: {len(route_nodes)}")
                total_weight += 0.10
                total_score += 0.10
        
        # Calculate final score
        if total_weight == 0:
            score = 0.0
        else:
            score = total_score / total_weight
        
        return ConfidenceScore(
            category=ConfidenceCategory.API,
            score=score,
            evidence_count=len(evidence_sources),
            evidence_sources=evidence_sources,
            calculation_method="weighted_average",
            reproducible=True,
            metadata={
                "route_count": len(route_definitions),
                "verified_routes": len(route_nodes) if symbol_graph else 0,
            },
        )
    
    def calculate_database_confidence(
        self,
        table_definitions: List[Dict[str, Any]],
        orm_detected: bool,
        migration_system: Optional[str]
    ) -> ConfidenceScore:
        """
        Calculate database confidence from evidence.
        
        Example:
        - Table definitions: +0.85
        - ORM detected: +0.10
        - Migration system: +0.05
        """
        evidence_sources = []
        total_weight = 0
        total_score = 0
        
        # Check table definitions
        if table_definitions:
            evidence_sources.append(f"Table definitions: {len(table_definitions)}")
            total_weight += self.evidence_weights["source_code"]
            total_score += self.evidence_weights["source_code"]
        
        # Check ORM
        if orm_detected:
            evidence_sources.append("ORM detected")
            total_weight += 0.10
            total_score += 0.10
        
        # Check migration system
        if migration_system:
            evidence_sources.append(f"Migration system: {migration_system}")
            total_weight += 0.05
            total_score += 0.05
        
        # Calculate final score
        if total_weight == 0:
            score = 0.0
        else:
            score = total_score / total_weight
        
        return ConfidenceScore(
            category=ConfidenceCategory.DATABASE,
            score=score,
            evidence_count=len(evidence_sources),
            evidence_sources=evidence_sources,
            calculation_method="weighted_average",
            reproducible=True,
            metadata={
                "table_count": len(table_definitions),
                "orm_detected": orm_detected,
                "migration_system": migration_system,
            },
        )
    
    def calculate_from_evidence_set(self, evidence_set: EvidenceSet) -> ConfidenceScore:
        """
        Calculate confidence from an EvidenceSet.
        
        Uses the evidence engine's collected evidence to calculate
        a reproducible confidence score.
        """
        evidence_count = evidence_set.total_evidence_count
        
        if evidence_count == 0:
            return ConfidenceScore(
                category=ConfidenceCategory.GENERAL,
                score=0.0,
                evidence_count=0,
                evidence_sources=[],
                calculation_method="no_evidence",
                reproducible=True,
            )
        
        # Base score from evidence count
        base_score = min(evidence_count / 10.0, 1.0)  # Cap at 10 evidence items
        
        # Adjust by evidence type diversity
        evidence_types = set()
        if evidence_set.files_used:
            evidence_types.add("file")
        if evidence_set.functions_used:
            evidence_types.add("function")
        if evidence_set.classes_used:
            evidence_types.add("class")
        if evidence_set.routes_used:
            evidence_types.add("route")
        if evidence_set.tables_used:
            evidence_types.add("table")
        if evidence_set.workflows_used:
            evidence_types.add("workflow")
        if evidence_set.brain_sections_used:
            evidence_types.add("brain_section")
        
        diversity_bonus = len(evidence_types) * 0.05
        final_score = min(base_score + diversity_bonus, 1.0)
        
        # Collect evidence sources
        evidence_sources = []
        for item in evidence_set.files_used:
            evidence_sources.append(f"File: {item.name}")
        for item in evidence_set.functions_used:
            evidence_sources.append(f"Function: {item.name}")
        for item in evidence_set.classes_used:
            evidence_sources.append(f"Class: {item.name}")
        
        return ConfidenceScore(
            category=ConfidenceCategory.GENERAL,
            score=final_score,
            evidence_count=evidence_count,
            evidence_sources=evidence_sources[:20],  # Limit to 20
            calculation_method="evidence_diversity",
            reproducible=True,
            metadata={
                "evidence_types": list(evidence_types),
                "diversity_bonus": diversity_bonus,
            },
        )
    
    def calculate_symbol_confidence(
        self,
        symbol_name: str,
        symbol_graph: Optional[SymbolGraph] = None
    ) -> ConfidenceScore:
        """
        Calculate confidence for a specific symbol.
        
        Example:
        - Symbol found in graph: +0.95
        - Has documentation: +0.05
        """
        evidence_sources = []
        total_weight = 0
        total_score = 0
        
        if symbol_graph:
            node = symbol_graph.get_node_by_name(symbol_name)
            if node:
                evidence_sources.append(f"Symbol found in graph: {node.file_path}:{node.line_start}")
                total_weight += 0.95
                total_score += 0.95
                
                # Check documentation
                if node.documentation:
                    evidence_sources.append("Has documentation")
                    total_weight += 0.05
                    total_score += 0.05
            else:
                evidence_sources.append(f"Symbol not found in graph")
                total_weight += 1.0
                total_score += 0.0
        else:
            evidence_sources.append("No symbol graph available")
            total_weight += 1.0
            total_score += 0.0
        
        # Calculate final score
        if total_weight == 0:
            score = 0.0
        else:
            score = total_score / total_weight
        
        return ConfidenceScore(
            category=ConfidenceCategory.SYMBOL,
            score=score,
            evidence_count=len(evidence_sources),
            evidence_sources=evidence_sources,
            calculation_method="symbol_verification",
            reproducible=True,
            metadata={
                "symbol_name": symbol_name,
                "found_in_graph": symbol_graph is not None and symbol_graph.get_node_by_name(symbol_name) is not None,
            },
        )
    
    def calculate_repository_brain_confidence(
        self,
        repository_brain: RepositoryBrain
    ) -> ConfidenceScore:
        """
        Calculate confidence for Repository Brain summaries.
        
        Based on the confidence scores of individual summaries.
        """
        evidence_sources = []
        total_weight = 0
        total_score = 0
        
        # Check each summary's confidence
        summaries = [
            ("repository", repository_brain.repository_summary.confidence),
            ("architecture", repository_brain.architecture_summary.confidence),
            ("api", repository_brain.api_summary.confidence),
            ("database", repository_brain.database_summary.confidence),
            ("workflow", repository_brain.workflow_summary.confidence),
            ("domain", repository_brain.domain_summary.confidence),
            ("security", repository_brain.security_summary.confidence),
            ("deployment", repository_brain.deployment_summary.confidence),
        ]
        
        for name, confidence in summaries:
            evidence_sources.append(f"{name}_summary: {confidence:.2%}")
            total_weight += 1.0
            total_score += confidence
        
        # Calculate final score
        if total_weight == 0:
            score = 0.0
        else:
            score = total_score / total_weight
        
        return ConfidenceScore(
            category=ConfidenceCategory.GENERAL,
            score=score,
            evidence_count=len(evidence_sources),
            evidence_sources=evidence_sources,
            calculation_method="summary_average",
            reproducible=True,
            metadata={
                "summary_count": len(summaries),
                "individual_scores": {name: conf for name, conf in summaries},
            },
        )
    
    def format_confidence_report(self, scores: List[ConfidenceScore]) -> str:
        """Format a confidence report for display."""
        lines = ["**Confidence Report:**\n"]
        
        for score in scores:
            lines.append(f"**{score.category.value.title()}:** {score.score:.1%}")
            lines.append(f"  Evidence: {score.evidence_count} items")
            lines.append(f"  Sources: {', '.join(score.evidence_sources[:3])}")
            if len(score.evidence_sources) > 3:
                lines.append(f"  ... and {len(score.evidence_sources) - 3} more")
            lines.append(f"  Method: {score.calculation_method}")
            lines.append("")
        
        return "\n".join(lines)
