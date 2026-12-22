"""
Evidence Gate System for RepoBrain.

Provides deterministic evidence relevance scoring and sufficiency gating
to prevent irrelevant retrieval from reaching the LLM.

No LLM calls - purely deterministic scoring based on evidence properties.
"""
import re
import logging
import uuid
from dataclasses import dataclass
from typing import List, Optional, Dict, Any
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.intent_taxonomy import (
    Intent,
    normalize_intents,
    is_structural_intent,
    requires_api_evidence,
    requires_flow_evidence,
    requires_repo_metadata,
    requires_technology_evidence,
    requires_database_evidence,
    requires_architecture_evidence,
    requires_domain_evidence,
    requires_dependency_evidence,
    requires_configuration_evidence,
    requires_readme_evidence,
)

logger = logging.getLogger(__name__)

settings = get_settings()


class Evidence(BaseModel):
    """Evidence item from retrieval."""
    evidence_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    extraction_timestamp: datetime = Field(default_factory=datetime.utcnow)
    parser_version: str = "1.0"
    source: str
    file: str
    symbol: Optional[str] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    content: str
    score: float = 1.0
    retrieval_method: str
    relationships: List[str] = []
    tier: int = 5
    provenance_status: str = "UNKNOWN"  # VERIFIED, INFERRED, WEAK, UNKNOWN
    confidence: float = 1.0  # Confidence score with propagation decay


@dataclass
class ScoredEvidence:
    """Evidence with relevance scores."""
    evidence: Evidence
    scores: Dict[str, float]
    overall: float
    tier_weight: float


@dataclass
class GateResult:
    """Result of evidence sufficiency gate check."""
    pass_gate: bool
    reason: str
    category: str  # "retrieval", "structural", "api", "flow", "overview", "semantic", "adversarial"
    high_relevance_count: int
    total_relevant: int


class EvidenceRelevanceScorer:
    """
    Deterministic evidence relevance scoring - NO LLM.
    
    Scores evidence against query intent and entities using configurable weights.
    """

    def __init__(self, repo_id: str):
        self.repo_id = repo_id
        self.tier_weights = settings.EVIDENCE_TIER_WEIGHTS
        self.relevance_weights = settings.RELEVANCE_WEIGHTS

    def _determine_provenance_status(self, evidence: Evidence) -> tuple[str, float]:
        """
        Determine provenance status and base confidence from retrieval method.
        
        VERIFIED: Direct AST/framework evidence (annotations, explicit interfaces, decorators)
        INFERRED: Graph relationships with verified nodes
        WEAK: Naming/path only, no structural evidence
        UNKNOWN: No evidence
        
        Returns: (provenance_status, base_confidence)
        """
        retrieval = evidence.retrieval_method.lower()
        source = evidence.source.lower()
        
        # VERIFIED sources - direct AST/framework evidence
        verified_methods = {
            "ast_jpa_annotation", "ast_jpa_query", "ast_annotation", "ast_interface_declaration",
            "ast_sqlalchemy_model", "ast_sqlalchemy_column", "ast_sqlalchemy_relationship", 
            "ast_sqlalchemy_query", "ast_sqlalchemy_engine", "ast_sqlalchemy_session",
            "ast_django_model", "ast_django_field", "ast_django_query", "ast_django_connection",
            "ast_prisma_model", "ast_prisma_relation", "ast_prisma_query", "ast_prisma_client",
            "ast_typeorm_entity", "ast_typeorm_column", "ast_typeorm_relation", 
            "ast_typeorm_query", "ast_typeorm_datasource", "ast_typeorm_repository",
            "ast_sequelize_model", "ast_sequelize_column", "ast_sequelize_connection",
            "ast_mongoose_schema", "ast_mongoose_model", "ast_mongoose_connection",
            "ast_repository_class",
            "api_detection", "api_endpoint_scan", "flow_trace", "flow_tracer", "impact_analysis",
            "architecture_detector", "repo_classifier", "overview_insights",
            "archetype_service", "entrypoint_service", "symbol_graph", "graph_service",
            "impact_reverse_index", "directory_summary", "blueprint_apis",
            "blueprint_tech_stack", "blueprint_repository_overview", "blueprint_architecture",
            "blueprint_domains"
        }
        
        # INFERRED sources - graph relationships with verified nodes
        inferred_methods = {
            "graph_caller", "graph_callee", "graph", "call"
        }
        
        # WEAK sources - naming/path only
        weak_methods = {
            "exact_file", "exact_symbol", "fuzzy_file", "fuzzy_symbol", "lexical", "metadata", "manifest_file",
            "metadata_chunk", "stack_classification", "file_kind_config", 
            "file_kind_docs", "config", "test", "import", "docker_file", "readme",
            "vector", "blueprint_repository_overview", "blueprint_architecture",
            "blueprint_technology", "blueprint_apis", "blueprint_database",
            "blueprint_security", "blueprint_deployment", "blueprint_dependencies",
            "blueprint_readme", "blueprint_confidence"
        }
        
        if retrieval in verified_methods:
            return "VERIFIED", 1.0
        elif retrieval in inferred_methods:
            return "INFERRED", 0.95  # 0.95 decay per hop
        elif retrieval in weak_methods:
            return "WEAK", 0.8
        else:
            return "UNKNOWN", 0.5

    def score(self, evidence: Evidence, intents: List[Intent], entities: Dict[str, Any], query: str) -> ScoredEvidence:
        # 1. Repository match (all evidence is already repo-scoped)
        repository_match = 1.0

        # 2. File exists check
        file_exists = 1.0 if evidence.file and evidence.file not in ("unknown", "[Repository Meta]", "[Stack Classification]", "[Architecture]", "[Repository Languages]", "[Repository Meta]", "[API Analysis]") else 0.0

        # 3. Lexical relevance (query token overlap with evidence content)
        lexical_relevance = self._lexical_overlap(evidence.content, query)

        # 4. Semantic relevance (from vector search score)
        semantic_relevance = evidence.score

        # 5. Structural relevance (matches intent type)
        structural_relevance = self._structural_match(evidence, intents)

        # 6. Symbol relevance (matches extracted symbols)
        symbol_relevance = self._symbol_match(evidence, entities.get("symbols", []))

        # 7. Intent relevance (evidence source matches intent)
        intent_relevance = self._intent_match(evidence, intents)

        # 8. Evidence quality (tier * score)
        tier_weight = self.tier_weights.get(evidence.retrieval_method, 0.5)
        evidence_quality = evidence.score * tier_weight

        # 9. Determine provenance status and confidence
        provenance_status, base_confidence = self._determine_provenance_status(evidence)
        evidence.provenance_status = provenance_status
        evidence.confidence = base_confidence

        scores = {
            "repository_match": repository_match,
            "file_exists": file_exists,
            "lexical_relevance": lexical_relevance,
            "semantic_relevance": semantic_relevance,
            "structural_relevance": structural_relevance,
            "symbol_relevance": symbol_relevance,
            "intent_relevance": intent_relevance,
            "evidence_quality": evidence_quality,
        }

        overall = sum(
            self.relevance_weights.get(k, 0.1) * v
            for k, v in scores.items()
        )

        return ScoredEvidence(
            evidence=evidence,
            scores=scores,
            overall=overall,
            tier_weight=tier_weight
        )

    def _lexical_overlap(self, content: str, query: str) -> float:
        """Calculate token overlap between query and content."""
        q_tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", query.lower()))
        if not q_tokens:
            return 0.0
        c_tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", content.lower()))
        return len(q_tokens & c_tokens) / len(q_tokens)

    def _structural_match(self, evidence: Evidence, intents: List[Intent]) -> float:
        """Check if evidence type matches query intent structurally."""
        structural_indicators = {
            Intent.API: ["api_detection", "api_endpoint_scan", "blueprint_apis", "ast", "api"],
            Intent.FLOW: ["graph_caller", "graph_callee", "graph", "call", "flow_trace", "flow_tracer", "api_endpoint_scan"],
            Intent.DEPENDENCY: ["graph_caller", "graph_callee", "graph", "call", "manifest_file", "directory_summary"],
            Intent.SYMBOL: ["exact_symbol", "fuzzy_symbol", "lexical", "symbol"],
            Intent.LOCATION: ["exact_file", "fuzzy_file", "exact_symbol", "lexical", "path"],
            Intent.ARCHITECTURE: ["metadata", "manifest_file", "stack_classification", "directory_summary", "blueprint_architecture", "blueprint_repository_overview"],
            Intent.DATABASE: ["metadata", "manifest_file", "db", "overview_insights", "file_kind_config", "vector"],
            Intent.FRAMEWORK: ["metadata", "manifest_file", "stack_classification", "overview_insights", "directory_summary", "blueprint_tech_stack"],
            Intent.REPOSITORY_OVERVIEW: ["metadata", "manifest_file", "metadata_chunk", "stack_classification", "directory_summary", "blueprint_repository_overview", "blueprint_tech_stack", "blueprint_architecture"],
            Intent.CONFIG: ["metadata", "manifest_file", "file_kind_config"],
            Intent.SECURITY: ["metadata", "ast", "security"],
            Intent.TESTING: ["metadata", "directory_summary"],
            Intent.DEPLOYMENT: ["metadata", "file_kind_config"],
            Intent.TECHNOLOGY: ["overview_insights", "manifest_file", "stack_classification", "archetype_service", "directory_summary", "blueprint_tech_stack"],
            Intent.DOMAIN: ["repo_classifier", "overview_insights", "blueprint_domains"],
            Intent.CONFIGURATION: ["metadata", "manifest_file", "file_kind_config", "overview_insights"],
            Intent.README: ["readme", "metadata", "manifest_file", "file_kind_docs"],
        }

        max_match = 0.0
        for intent in intents:
            indicators = structural_indicators.get(intent, [])
            if evidence.retrieval_method in indicators:
                max_match = max(max_match, 1.0)
            elif any(ind in evidence.retrieval_method for ind in indicators):
                max_match = max(max_match, 0.7)
            elif any(ind in evidence.content.lower() for ind in indicators):
                max_match = max(max_match, 0.4)
        return max_match

    def _symbol_match(self, evidence: Evidence, query_symbols: List[str]) -> float:
        """Check if evidence symbol matches query symbols."""
        if not query_symbols or not evidence.symbol:
            return 0.0
        evidence_symbol_lower = evidence.symbol.lower()
        for qs in query_symbols:
            if qs.lower() in evidence_symbol_lower or evidence_symbol_lower in qs.lower():
                return 1.0
        return 0.0

    def _intent_match(self, evidence: Evidence, intents: List[Intent]) -> float:
        """How well does this evidence source match the query intent?"""
        intent_source_map = {
            Intent.API: ["api_detection", "api_endpoint_scan", "blueprint_apis", "ast"],
            Intent.FLOW: ["graph", "flow_trace", "flow_tracer", "api_endpoint_scan"],
            Intent.DEPENDENCY: ["graph", "manifest_file", "directory_summary"],
            Intent.SYMBOL: ["exact_symbol", "fuzzy_symbol", "lexical"],
            Intent.LOCATION: ["exact_file", "fuzzy_file", "exact_symbol", "lexical", "path"],
            Intent.ARCHITECTURE: ["metadata", "manifest_file", "stack_classification", "directory_summary", "blueprint_architecture", "blueprint_repository_overview"],
            Intent.DATABASE: ["metadata", "manifest_file", "db", "overview_insights", "file_kind_config"],
            Intent.FRAMEWORK: ["metadata", "manifest_file", "stack_classification", "overview_insights", "directory_summary", "blueprint_tech_stack"],
            Intent.REPOSITORY_OVERVIEW: ["metadata", "manifest_file", "metadata_chunk", "stack_classification", "directory_summary", "blueprint_repository_overview", "blueprint_tech_stack", "blueprint_architecture"],
            Intent.CONFIG: ["metadata", "manifest_file", "file_kind_config"],
            Intent.SECURITY: ["metadata", "ast"],
            Intent.TESTING: ["metadata", "directory_summary"],
            Intent.DEPLOYMENT: ["metadata", "file_kind_config"],
            Intent.TECHNOLOGY: ["overview_insights", "manifest_file", "stack_classification", "archetype_service", "directory_summary", "blueprint_tech_stack"],
            Intent.DOMAIN: ["repo_classifier", "overview_insights", "blueprint_domains"],
            Intent.CONFIGURATION: ["metadata", "manifest_file", "file_kind_config", "overview_insights"],
            Intent.README: ["readme", "metadata", "manifest_file", "file_kind_docs"],
        }

        max_match = 0.0
        for intent in intents:
            sources = intent_source_map.get(intent, [])
            if evidence.retrieval_method in sources:
                max_match = max(max_match, 1.0)
            elif any(s in evidence.retrieval_method for s in sources):
                max_match = max(max_match, 0.5)
        return max_match

    def score_all(self, evidence_pool: List[Evidence], intents: List[Intent],
                  entities: Dict[str, Any], query: str) -> List[ScoredEvidence]:
        """Score all evidence items."""
        return [self.score(e, intents, entities, query) for e in evidence_pool]


class EvidenceSufficiencyGate:
    """
    Deterministic gate: does evidence actually support answering?
    
    If gate fails, LLM is NOT called and NOT_FOUND is returned.
    """

    def __init__(self, repo_id: str):
        self.repo_id = repo_id
        self.high_threshold = settings.EVIDENCE_GATE_HIGH_THRESHOLD
        self.medium_threshold = settings.EVIDENCE_GATE_MEDIUM_THRESHOLD
        self.adversarial_terms = settings.ADVERSARIAL_TERMS

    def check(self, scored_evidence: List[ScoredEvidence], intents: List[Intent],
              entities: Dict[str, Any], query: str) -> GateResult:
        """Check if evidence is sufficient to answer the question."""

        # Filter by relevance thresholds
        high_rel = [e for e in scored_evidence if e.overall >= self.high_threshold]
        med_rel = [e for e in scored_evidence if self.medium_threshold <= e.overall < self.high_threshold]

        # Adversarial detection - check FIRST, even with no evidence
        if self._is_adversarial_query(query, entities):
            if not self._evidence_supports_adversarial(high_rel, query, entities):
                return GateResult(
                    pass_gate=False,
                    reason="ADVERSARIAL_QUERY_NO_EVIDENCE",
                    category="adversarial",
                    high_relevance_count=len(high_rel),
                    total_relevant=len(high_rel) + len(med_rel)
                )

        if not scored_evidence:
            return GateResult(
                pass_gate=False,
                reason="NO_EVIDENCE",
                category="retrieval",
                high_relevance_count=0,
                total_relevant=0
            )

        # Intent-specific requirements
        relevant = high_rel + med_rel
        for intent in intents:
            if is_structural_intent(intent):
                if not high_rel:
                    # Allow medium+ verified structural evidence (e.g. api_endpoint_scan, blueprint_*, manifest_file)
                    has_verified_med = any(
                        e.evidence.provenance_status == "VERIFIED" or e.evidence.retrieval_method in {
                            "api_endpoint_scan", "api_detection", "blueprint_apis", "blueprint_tech_stack",
                            "blueprint_repository_overview", "blueprint_architecture", "manifest_file",
                            "stack_classification", "directory_summary", "exact_file", "exact_symbol",
                        }
                        for e in med_rel
                    )
                    if not has_verified_med:
                        return GateResult(
                            pass_gate=False,
                            reason="NO_HIGH_RELEVANCE_STRUCTURAL_EVIDENCE",
                            category="structural",
                            high_relevance_count=len(high_rel),
                            total_relevant=len(relevant)
                        )
                pool_for_check = high_rel if high_rel else relevant

                if requires_api_evidence(intent) and not any(self._has_api_annotation(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_API_EVIDENCE",
                        category="api",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_flow_evidence(intent) and not any(self._has_flow_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_FLOW_EVIDENCE",
                        category="flow",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_repo_metadata(intent) and not any(self._has_repo_metadata(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_REPO_METADATA",
                        category="overview",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_technology_evidence(intent) and not any(self._has_technology_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_TECHNOLOGY_EVIDENCE",
                        category="technology",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_database_evidence(intent) and not any(self._has_database_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_DATABASE_EVIDENCE",
                        category="database",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_architecture_evidence(intent) and not any(self._has_architecture_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_ARCHITECTURE_EVIDENCE",
                        category="architecture",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_domain_evidence(intent) and not any(self._has_domain_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_DOMAIN_EVIDENCE",
                        category="domain",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_dependency_evidence(intent) and not any(self._has_dependency_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_DEPENDENCY_EVIDENCE",
                        category="dependency",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_configuration_evidence(intent) and not any(self._has_configuration_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_CONFIGURATION_EVIDENCE",
                        category="configuration",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

                if requires_readme_evidence(intent) and not any(self._has_readme_evidence(e) for e in pool_for_check):
                    return GateResult(
                        pass_gate=False,
                        reason="NO_README_EVIDENCE",
                        category="readme",
                        high_relevance_count=len(high_rel),
                        total_relevant=len(relevant)
                    )

        # SEMANTIC intent requires at least 2 medium+ relevance sources
        if Intent.SEMANTIC in intents:
            if len(high_rel) + len(med_rel) < 2:
                return GateResult(
                    pass_gate=False,
                    reason="INSUFFICIENT_SEMANTIC_EVIDENCE",
                    category="semantic",
                    high_relevance_count=len(high_rel),
                    total_relevant=len(high_rel) + len(med_rel)
                )

        return GateResult(
            pass_gate=True,
            reason="SUFFICIENT",
            category="pass",
            high_relevance_count=len(high_rel),
            total_relevant=len(high_rel) + len(med_rel)
        )

    # --- Helper methods ---

    def _is_adversarial_query(self, query: str, entities: Dict[str, Any]) -> bool:
        """Detect adversarial patterns in query."""
        query_lower = query.lower()
        for term in self.adversarial_terms:
            if term in query_lower:
                return True
        # Also check entities for adversarial symbols
        for sym in entities.get("symbols", []):
            sym_lower = sym.lower()
            if any(adv in sym_lower for adv in ["teleport", "time_travel", "time-travel", "quantum", "unicorn", "dragon", "warp", "flux", "capacitor"]):
                return True
        return False

    def _evidence_supports_adversarial(self, high_rel: List[ScoredEvidence], query: str, entities: Dict[str, Any]) -> bool:
        """Check if any high-relevance evidence actually contains the adversarial concept."""
        query_lower = query.lower()
        for term in self.adversarial_terms:
            if term in query_lower:
                # Normalize term for comparison (handle spaces, underscores)
                term_normalized = term.replace(" ", "_").replace("-", "_")
                for e in high_rel:
                    content_lower = e.evidence.content.lower()
                    file_lower = e.evidence.file.lower()
                    if term in content_lower or term in file_lower:
                        return True
                    if term_normalized in content_lower or term_normalized in file_lower:
                        return True
        # Check entity symbols too
        for sym in entities.get("symbols", []):
            sym_lower = sym.lower()
            for e in high_rel:
                if sym_lower in e.evidence.content.lower() or sym_lower in e.evidence.file.lower():
                    return True
        return False

    def _has_api_annotation(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        cl = e.content.lower()
        return (e.retrieval_method in ["api_detection", "api_endpoint_scan", "blueprint_apis", "ast"] or
                "api" in cl or "endpoint" in cl or "route" in cl or "fetch(" in cl or "axios" in cl)

    def _has_call_graph(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        return (e.retrieval_method in ["graph", "graph_caller", "graph_callee"] or
                "call" in e.content.lower() or
                "calls" in e.content.lower() or
                "caller" in e.content.lower())

    def _has_flow_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        return (e.retrieval_method in ["graph", "graph_caller", "graph_callee", "flow_trace", "flow_tracer", "api_endpoint_scan"] or
                "call" in e.content.lower() or
                "calls" in e.content.lower() or
                "caller" in e.content.lower() or
                "callee" in e.content.lower() or
                "flow" in e.content.lower() or
                "trace" in e.content.lower())

    def _has_repo_metadata(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        return e.retrieval_method in [
            "metadata", "manifest_file", "metadata_chunk", "file_kind_docs",
            "file_kind_config", "directory_summary", "blueprint_repository_overview",
            "blueprint_tech_stack", "blueprint_architecture"
        ]

    def _has_technology_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        cl = e.content.lower()
        return (e.retrieval_method in ["overview_insights", "manifest_file", "stack_classification", "archetype_service", "directory_summary", "blueprint_tech_stack"] or
                any(k in cl for k in ["technology", "framework", "language", "python", "typescript", "javascript", "java", "react", "fastapi", "vite", "tailwind"]))

    def _has_database_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        cl = e.content.lower()
        return (e.retrieval_method in ["metadata", "manifest_file", "db", "overview_insights", "file_kind_config"] or
                any(k in cl for k in ["database", "postgres", "mysql", "sqlite", "mongodb", "redis", "jdbc", "sqlalchemy", "psycopg", "alembic", "asyncpg", "prisma", "typeorm", "hibernate", "jpa"]))

    def _has_architecture_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        cl = e.content.lower()
        return (e.retrieval_method in ["metadata", "manifest_file", "stack_classification", "repo_classifier", "directory_summary", "blueprint_architecture", "blueprint_repository_overview"] or
                any(k in cl for k in ["architecture", "layered", "microservices", "fullstack", "backend", "frontend"]))

    def _has_domain_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        return (e.retrieval_method in ["repo_classifier", "overview_insights"] or
                "domain" in e.content.lower() or
                "module" in e.content.lower())

    def _has_dependency_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        return (e.retrieval_method in ["graph", "overview_insights"] or
                "dependency" in e.content.lower() or
                "depends on" in e.content.lower() or
                "import" in e.content.lower())

    def _has_configuration_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        return (e.retrieval_method in ["metadata", "manifest_file", "file_kind_config", "overview_insights"] or
                "config" in e.content.lower() or
                "environment" in e.content.lower() or
                "docker" in e.content.lower() or
                "kubernetes" in e.content.lower())

    def _has_readme_evidence(self, scored: ScoredEvidence) -> bool:
        e = scored.evidence
        return (e.retrieval_method in ["readme", "metadata", "manifest_file"] or
                "readme" in e.content.lower() or
                "read me" in e.content.lower())


# Convenience function for pipeline integration
def run_evidence_gates(repo_id: str, evidence_pool: List[Evidence], 
                       intents: List[str], entities: Dict[str, Any], 
                       query: str) -> tuple[List[ScoredEvidence], GateResult]:
    """
    Run evidence scoring and sufficiency gate.
    
    Returns:
        (scored_evidence, gate_result)
    """
    normalized_intents = normalize_intents(intents)
    scorer = EvidenceRelevanceScorer(repo_id)
    gate = EvidenceSufficiencyGate(repo_id)
    
    scored_evidence = scorer.score_all(evidence_pool, normalized_intents, entities, query)
    gate_result = gate.check(scored_evidence, normalized_intents, entities, query)
    
    return scored_evidence, gate_result