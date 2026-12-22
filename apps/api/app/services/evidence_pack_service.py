"""
Evidence Pack Service - Creates portable evidence bundles for LLM context.

Implements:
- EvidencePack creation from retrieval results
- Provenance-aware formatting for LLM context
- Citation mapping for traceability
- Retrieval priority strategies
"""
from __future__ import annotations

import logging
from typing import List, Dict, Any, Optional
from datetime import datetime
from collections import Counter

from app.services.evidence_gate import Evidence, ScoredEvidence
from app.schemas.repository_brain import (
    EvidenceRef, EvidencePack, EvidencePackContext, EvidenceSourceType, EvidenceStatus
)

logger = logging.getLogger(__name__)


class EvidencePackBuilder:
    """Builds EvidencePack from scored evidence with provenance tracking."""
    
    PROVENANCE_PRIORITY = {
        "VERIFIED": 1,
        "INFERRED": 2,
        "WEAK": 3,
        "UNKNOWN": 4
    }
    
    def __init__(self):
        self.citation_counter = 0
        self.citation_map: Dict[str, str] = {}
    
    def build(
        self,
        query: str,
        intents: List[str],
        entities: Dict[str, Any],
        scored_evidence: List[ScoredEvidence],
        max_evidence: int = 50,
        retrieval_priority: str = "verified_first"
    ) -> EvidencePackContext:
        """
        Build EvidencePack from scored evidence.
        
        Args:
            query: Original user query
            intents: Query intents
            entities: Extracted entities
            scored_evidence: Scored evidence from EvidenceRelevanceScorer
            max_evidence: Maximum evidence items to include
            retrieval_priority: Strategy - "verified_first", "balanced", "all"
        
        Returns:
            EvidencePackContext with pack, formatted evidence, and citation map
        """
        self.citation_counter = 0
        self.citation_map = {}
        
        # Sort by retrieval priority
        sorted_evidence = self._sort_by_priority(scored_evidence, retrieval_priority)
        
        # Limit to max_evidence
        sorted_evidence = sorted_evidence[:max_evidence]
        
        # Create EvidencePack
        pack = EvidencePack(
            query=query,
            intents=intents,
            entities=entities
        )
        
        # Add evidence refs and build formatted string
        formatted_lines = []
        
        for i, scored in enumerate(sorted_evidence):
            evidence = scored.evidence
            
            # Create EvidenceRef
            ref = self._create_evidence_ref(evidence)
            pack.evidence_refs.append(ref)
            
            # Track provenance
            status = evidence.provenance_status or "UNKNOWN"
            confidence = evidence.confidence or 1.0
            
            if status == "VERIFIED":
                pack.verified_count += 1
            elif status == "INFERRED":
                pack.inferred_count += 1
            elif status == "WEAK":
                pack.weak_count += 1
            else:
                pack.unknown_count += 1
            
            # Create citation marker
            citation = f"[{self.citation_counter + 1}]"
            self.citation_counter += 1
            self.citation_map[evidence.evidence_id] = citation
            
            # Format evidence line
            formatted_line = self._format_evidence_line(
                evidence, citation, i + 1, scored.overall
            )
            formatted_lines.append(formatted_line)
        
        pack.total_evidence = len(pack.evidence_refs)
        
        # Compute provenance summary
        pack.provenance_summary = {
            "VERIFIED": pack.verified_count,
            "INFERRED": pack.inferred_count,
            "WEAK": pack.weak_count,
            "UNKNOWN": pack.unknown_count
        }
        
        # Compute confidence stats
        confidences = [e.evidence.confidence for e in scored_evidence if e.evidence.confidence]
        if confidences:
            pack.confidence_stats = {
                "min": min(confidences),
                "max": max(confidences),
                "avg": sum(confidences) / len(confidences)
            }
        
        # Create formatted evidence block
        formatted_evidence = "\n".join(formatted_lines)
        
        # Create context
        context = EvidencePackContext(
            pack=pack,
            formatted_evidence=formatted_evidence,
            citation_map=self.citation_map,
            retrieval_priority=retrieval_priority
        )
        
        return context
    
    def _sort_by_priority(
        self,
        scored_evidence: List[ScoredEvidence],
        priority: str
    ) -> List[ScoredEvidence]:
        """Sort evidence by retrieval priority strategy."""
        
        if priority == "verified_first":
            # Sort: VERIFIED (high relevance first), then INFERRED, then WEAK, then UNKNOWN
            return sorted(
                scored_evidence,
                key=lambda e: (
                    self.PROVENANCE_PRIORITY.get(e.evidence.provenance_status or "UNKNOWN", 4),
                    -e.overall
                )
            )
        elif priority == "balanced":
            # Sort by overall relevance, but boost VERIFIED
            return sorted(
                scored_evidence,
                key=lambda e: (
                    -(e.overall + (0.2 if e.evidence.provenance_status == "VERIFIED" else 0))
                )
            )
        elif priority == "all":
            # Pure relevance sort
            return sorted(scored_evidence, key=lambda e: -e.overall)
        else:
            return scored_evidence
    
    def _create_evidence_ref(self, evidence: Evidence) -> EvidenceRef:
        """Create EvidenceRef from Evidence with provenance."""
        # Map retrieval method to EvidenceSourceType
        source_type_map = {
            "ast_jpa_annotation": EvidenceSourceType.AST_JPA_ANNOTATION,
            "ast_jpa_query": EvidenceSourceType.AST_JPA_QUERY,
            "ast_sqlalchemy_model": EvidenceSourceType.AST_SQLALCHEMY_MODEL,
            "ast_sqlalchemy_column": EvidenceSourceType.AST_SQLALCHEMY_COLUMN,
            "ast_sqlalchemy_relationship": EvidenceSourceType.AST_SQLALCHEMY_RELATIONSHIP,
            "ast_sqlalchemy_query": EvidenceSourceType.AST_SQLALCHEMY_QUERY,
            "ast_sqlalchemy_engine": EvidenceSourceType.AST_SQLALCHEMY_ENGINE,
            "ast_sqlalchemy_session": EvidenceSourceType.AST_SQLALCHEMY_SESSION,
            "ast_django_model": EvidenceSourceType.AST_DJANGO_MODEL,
            "ast_django_field": EvidenceSourceType.AST_DJANGO_FIELD,
            "ast_django_query": EvidenceSourceType.AST_DJANGO_QUERY,
            "ast_django_connection": EvidenceSourceType.AST_DJANGO_CONNECTION,
            "ast_prisma_model": EvidenceSourceType.AST_PRISMA_MODEL,
            "ast_prisma_relation": EvidenceSourceType.AST_PRISMA_RELATION,
            "ast_prisma_query": EvidenceSourceType.AST_PRISMA_QUERY,
            "ast_prisma_client": EvidenceSourceType.AST_PRISMA_CLIENT,
            "ast_typeorm_entity": EvidenceSourceType.AST_TYPEORM_ENTITY,
            "ast_typeorm_column": EvidenceSourceType.AST_TYPEORM_COLUMN,
            "ast_typeorm_relation": EvidenceSourceType.AST_TYPEORM_RELATION,
            "ast_typeorm_query": EvidenceSourceType.AST_TYPEORM_QUERY,
            "ast_typeorm_datasource": EvidenceSourceType.AST_TYPEORM_DATASOURCE,
            "ast_typeorm_repository": EvidenceSourceType.AST_TYPEORM_REPOSITORY,
            "ast_sequelize_model": EvidenceSourceType.AST_SEQUELIZE_MODEL,
            "ast_sequelize_column": EvidenceSourceType.AST_SEQUELIZE_COLUMN,
            "ast_sequelize_connection": EvidenceSourceType.AST_SEQUELIZE_CONNECTION,
            "ast_mongoose_schema": EvidenceSourceType.AST_MONGOOSE_SCHEMA,
            "ast_mongoose_model": EvidenceSourceType.AST_MONGOOSE_MODEL,
            "ast_mongoose_connection": EvidenceSourceType.AST_MONGOOSE_CONNECTION,
            "ast_repository_class": EvidenceSourceType.AST_REPOSITORY_CLASS,
            "ast_annotation": EvidenceSourceType.AST_ANNOTATION,
            "ast_interface_declaration": EvidenceSourceType.AST_INTERFACE_DECLARATION,
            "api_detection": EvidenceSourceType.API_DETECTION,
            "api_endpoint_scan": EvidenceSourceType.API_DETECTION,
            "directory_summary": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "fuzzy_file": EvidenceSourceType.STRUCTURE,
            "fuzzy_symbol": EvidenceSourceType.STRUCTURE,
            "flow_trace": EvidenceSourceType.FLOW_TRACE,
            "flow_tracer": EvidenceSourceType.FLOW_TRACER,
            "impact_analysis": EvidenceSourceType.IMPACT_ANALYSIS,
            "architecture_detector": EvidenceSourceType.ARCHITECTURE_DETECTOR,
            "repo_classifier": EvidenceSourceType.REPO_CLASSIFIER,
            "overview_insights": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "archetype_service": EvidenceSourceType.ARCHETYPE_SERVICE,
            "entrypoint_service": EvidenceSourceType.ENTRYPOINT_SERVICE,
            "symbol_graph": EvidenceSourceType.SYMBOL_GRAPH,
            "graph_service": EvidenceSourceType.GRAPH_SERVICE,
            "impact_reverse_index": EvidenceSourceType.IMPACT_REVERSE_INDEX,
            "readme": EvidenceSourceType.README,
            "metadata_chunk": EvidenceSourceType.METADATA_CHUNK,
            "stack_classification": EvidenceSourceType.STACK_CLASSIFICATION,
            "file_kind_config": EvidenceSourceType.FILE_KIND_CONFIG,
            "file_kind_docs": EvidenceSourceType.FILE_KIND_DOCS,
            "config": EvidenceSourceType.CONFIG,
            "test": EvidenceSourceType.TEST,
            "import": EvidenceSourceType.IMPORT,
            "docker_file": EvidenceSourceType.DOCKER_FILE,
            "graph_caller": EvidenceSourceType.GRAPH,
            "graph_callee": EvidenceSourceType.GRAPH,
            "graph": EvidenceSourceType.GRAPH,
            "exact_file": EvidenceSourceType.STRUCTURE,
            "exact_symbol": EvidenceSourceType.STRUCTURE,
            "lexical": EvidenceSourceType.STRUCTURE,
            "vector": EvidenceSourceType.STRUCTURE,
            "metadata": EvidenceSourceType.METADATA,
            "manifest_file": EvidenceSourceType.MANIFEST_FILE,
            "blueprint_repository_overview": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_architecture": EvidenceSourceType.ARCHITECTURE_DETECTOR,
            "blueprint_technology": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_tech_stack": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_domains": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_confidence": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_apis": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_database": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_security": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_deployment": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_dependencies": EvidenceSourceType.OVERVIEW_INSIGHTS,
            "blueprint_readme": EvidenceSourceType.README,
        }
        
        source_type = source_type_map.get(evidence.retrieval_method, EvidenceSourceType.STRUCTURE)
        
        # Map provenance status to EvidenceStatus
        status_map = {
            "VERIFIED": EvidenceStatus.VERIFIED,
            "INFERRED": EvidenceStatus.INFERRED,
            "WEAK": EvidenceStatus.WEAK,
            "UNKNOWN": EvidenceStatus.UNKNOWN
        }
        status = status_map.get(evidence.provenance_status, EvidenceStatus.UNKNOWN)
        
        return EvidenceRef(
            evidence_id=evidence.evidence_id,
            extraction_timestamp=evidence.extraction_timestamp,
            parser_version=evidence.parser_version,
            source_type=source_type,
            file=evidence.file,
            line=evidence.line_start,
            line_end=evidence.line_end,
            symbol=evidence.symbol,
            basis=f"{evidence.retrieval_method} (provenance: {evidence.provenance_status}, confidence: {evidence.confidence:.2f})",
            details=evidence.content[:1000] if evidence.content else None
        )
    
    def _format_evidence_line(
        self,
        evidence: Evidence,
        citation: str,
        index: int,
        relevance_score: float
    ) -> str:
        """Format single evidence line for LLM context."""
        provenance = evidence.provenance_status or "UNKNOWN"
        confidence = evidence.confidence or 1.0
        
        # Build provenance indicator
        prov_indicator = {
            "VERIFIED": "✓ VERIFIED",
            "INFERRED": "→ INFERRED",
            "WEAK": "∼ WEAK",
            "UNKNOWN": "? UNKNOWN"
        }.get(provenance, "? UNKNOWN")
        
        # Build location
        location_parts = []
        if evidence.file and evidence.file != "unknown":
            location_parts.append(evidence.file)
        if evidence.line_start:
            location_parts.append(f"L{evidence.line_start}")
        if evidence.line_end and evidence.line_end != evidence.line_start:
            location_parts[-1] += f"-L{evidence.line_end}"
        location = " ".join(location_parts) if location_parts else "unknown location"
        
        # Build symbol
        symbol = f" ({evidence.symbol})" if evidence.symbol else ""
        
        # Truncate content generously for long-context local LLM
        content = evidence.content[:1000] if evidence.content else ""
        if len(evidence.content or "") > 1000:
            content += "..."
        
        return (
            f"{citation} [{prov_indicator}] conf={confidence:.2f} rel={relevance_score:.2f} "
            f"{location}{symbol}: {content}"
        )


class QueryRouter:
    """Routes queries to appropriate evidence retrieval strategies."""
    
    INTENT_RETRIEVAL_MAP = {
        "API": ["api_detection", "exact_symbol", "graph_caller", "exact_file"],
        "FLOW": ["flow_trace", "flow_tracer", "graph_caller", "graph_callee", "impact_analysis"],
        "DEPENDENCY": ["graph_caller", "graph_callee", "manifest_file", "import"],
        "SYMBOL": ["exact_symbol", "ast_annotation", "lexical"],
        "LOCATION": ["exact_file", "exact_symbol", "lexical"],
        "ARCHITECTURE": ["architecture_detector", "manifest_file", "stack_classification"],
        "DATABASE": ["ast_jpa_annotation", "ast_sqlalchemy_model", "ast_prisma_model", "ast_typeorm_entity", "manifest_file"],
        "FRAMEWORK": ["stack_classification", "manifest_file", "overview_insights"],
        "REPOSITORY_OVERVIEW": ["overview_insights", "manifest_file", "metadata_chunk", "stack_classification"],
        "CONFIG": ["metadata", "manifest_file", "file_kind_config"],
        "SECURITY": ["metadata", "ast_annotation"],
        "TECHNOLOGY": ["overview_insights", "manifest_file", "stack_classification", "archetype_service"],
        "DOMAIN": ["repo_classifier", "overview_insights"],
        "CONFIGURATION": ["metadata", "manifest_file", "file_kind_config", "overview_insights"],
        "README": ["readme", "metadata", "manifest_file"],
    }
    
    def route(self, intents: List[str]) -> Dict[str, Any]:
        """
        Determine retrieval strategy for given intents.
        
        Returns:
            Dict with retrieval_methods, priority, max_evidence, etc.
        """
        # Collect all relevant retrieval methods
        all_methods = set()
        for intent in intents:
            methods = self.INTENT_RETRIEVAL_MAP.get(intent, [])
            all_methods.update(methods)
        
        # Determine priority
        priority = "verified_first"
        if any(i in intents for i in ["FLOW", "DEPENDENCY"]):
            priority = "verified_first"  # Flow needs verified paths
        elif any(i in intents for i in ["REPOSITORY_OVERVIEW", "TECHNOLOGY", "FRAMEWORK"]):
            priority = "balanced"  # Overview benefits from balanced view
        
        # Determine max evidence
        max_evidence = 50
        if "SYMBOL" in intents or "LOCATION" in intents:
            max_evidence = 20  # Focused queries need less
        elif "REPOSITORY_OVERVIEW" in intents:
            max_evidence = 80  # Broad queries need more
        
        return {
            "retrieval_methods": list(all_methods),
            "priority": priority,
            "max_evidence": max_evidence,
            "require_verified": "FLOW" in intents or "API" in intents
        }


class ExecutionRetriever:
    """Retrieves execution-flow evidence (call graphs, traces, impacts)."""
    
    def __init__(self, db_session):
        self.db = db_session
    
    def retrieve(
        self,
        repo_id: str,
        query: str,
        intents: List[str],
        entities: Dict[str, Any],
        max_depth: int = 10
    ) -> List[Evidence]:
        """Retrieve execution-flow evidence for the query."""
        evidence = []
        
        # Import here to avoid circular
        from app.db.models.symbol import Symbol
        from app.db.models.dependency_edge import DependencyEdge
        from app.db.models.file import File
        from sqlalchemy import select
        
        # Get symbols from entities
        symbols = entities.get("symbols", [])
        
        for symbol_name in symbols:
            # Find symbol in DB
            symbol = self.db.execute(
                select(Symbol).where(
                    Symbol.repository_id == repo_id,
                    Symbol.name.ilike(f"%{symbol_name}%")
                ).limit(5)
            ).scalars().all()
            
            for s in symbol:
                # Get callers (who calls this)
                callers = self._get_callers(repo_id, s, max_depth)
                evidence.extend(callers)
                
                # Get callees (what this calls)
                callees = self._get_callees(repo_id, s, max_depth)
                evidence.extend(callees)
        
        return evidence
    
    def _get_callers(self, repo_id: str, symbol: Symbol, max_depth: int) -> List[Evidence]:
        """Get callers of a symbol."""
        from app.db.models.dependency_edge import DependencyEdge
        from app.db.models.file import File
        from sqlalchemy import select
        
        evidence = []
        edges = self.db.execute(
            select(DependencyEdge, File.path).outerjoin(
                File, DependencyEdge.source_file_id == File.id
            ).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.target_ref == symbol.name,
                DependencyEdge.edge_type.in_(["AST_CALL", "call", "import", "from_import"])
            ).limit(20)
        ).all()
        
        for edge, file_path in edges:
            caller = edge.source_ref or "Unknown"
            evidence.append(Evidence(
                source="graph",
                file=file_path or "unknown",
                content=f"{caller} calls {symbol.name}",
                retrieval_method="graph_caller",
                score=0.8,
                relationships=[f"caller of {symbol.name}"],
                tier=3
            ))
        
        return evidence
    
    def _get_callees(self, repo_id: str, symbol: Symbol, max_depth: int) -> List[Evidence]:
        """Get callees of a symbol."""
        from app.db.models.dependency_edge import DependencyEdge
        from app.db.models.file import File
        from sqlalchemy import select
        
        evidence = []
        
        if not symbol.file_id:
            return evidence
        
        edges = self.db.execute(
            select(DependencyEdge).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.source_file_id == symbol.file_id,
                DependencyEdge.edge_type.in_(["AST_CALL", "call", "import", "from_import", "AST_IMPORT"])
            ).limit(20)
        ).scalars().all()
        
        for edge in edges:
            target = edge.target_ref or "unknown"
            evidence.append(Evidence(
                source="graph",
                file=symbol.file.path if symbol.file else "unknown",
                content=f"{symbol.name} calls/depends on {target} via {edge.edge_type}",
                retrieval_method="graph_callee",
                score=0.8,
                relationships=[f"{symbol.name} calls {target}"],
                tier=3
            ))
        
        return evidence


def build_evidence_pack(
    query: str,
    intents: List[str],
    entities: Dict[str, Any],
    scored_evidence: List[ScoredEvidence],
    max_evidence: int = 50,
    retrieval_priority: str = "verified_first"
) -> EvidencePackContext:
    """Convenience function to build evidence pack."""
    builder = EvidencePackBuilder()
    return builder.build(query, intents, entities, scored_evidence, max_evidence, retrieval_priority)


def route_query(intents: List[str]) -> Dict[str, Any]:
    """Convenience function to route query."""
    router = QueryRouter()
    return router.route(intents)