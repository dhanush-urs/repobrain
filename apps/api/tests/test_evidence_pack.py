"""
Tests for Evidence Pack, Query Routing, and Retrieval Priority.
"""
import pytest
from app.services.evidence_pack_service import (
    EvidencePackBuilder, QueryRouter, ExecutionRetriever, build_evidence_pack, route_query
)
from app.services.evidence_gate import Evidence, ScoredEvidence
from app.services.intent_taxonomy import Intent


class TestEvidencePackBuilder:
    """Test EvidencePack creation."""
    
    def test_build_evidence_pack_basic(self):
        """Test basic evidence pack creation."""
        evidence = Evidence(
            source="ast",
            file="User.java",
            content="@Entity public class User {}",
            retrieval_method="ast_jpa_annotation",
            score=1.0,
            tier=1,
            provenance_status="VERIFIED",
            confidence=1.0
        )
        scored = ScoredEvidence(
            evidence=evidence,
            scores={"overall": 0.9},
            overall=0.9,
            tier_weight=1.0
        )
        
        context = build_evidence_pack(
            query="User entity",
            intents=["SYMBOL"],
            entities={"symbols": ["User"]},
            scored_evidence=[scored],
            max_evidence=10,
            retrieval_priority="verified_first"
        )
        
        assert context.pack.total_evidence == 1
        assert context.pack.verified_count == 1
        assert context.pack.inferred_count == 0
        assert context.pack.weak_count == 0
        assert context.pack.unknown_count == 0
        assert len(context.citation_map) == 1
    
    def test_verified_first_priority(self):
        """Test verified_first priority puts VERIFIED first."""
        verified_evidence = Evidence(
            source="ast", file="User.java", content="@Entity class User",
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0
        )
        weak_evidence = Evidence(
            source="lexical", file="config.yaml", content="database: postgresql",
            retrieval_method="exact_file", score=0.9, tier=1,
            provenance_status="WEAK", confidence=0.8
        )
        
        verified_scored = ScoredEvidence(evidence=verified_evidence, scores={}, overall=0.9, tier_weight=1.0)
        weak_scored = ScoredEvidence(evidence=weak_evidence, scores={}, overall=0.95, tier_weight=0.5)  # Higher relevance
        
        context = build_evidence_pack(
            query="User",
            intents=["SYMBOL"],
            entities={"symbols": ["User"]},
            scored_evidence=[weak_scored, verified_scored],  # Weak first in input
            max_evidence=10,
            retrieval_priority="verified_first"
        )
        
        # VERIFIED should come first despite lower relevance
        first_ref = context.pack.evidence_refs[0]
        assert "ast_jpa_annotation" in first_ref.basis
    
    def test_balanced_priority(self):
        """Test balanced priority boosts VERIFIED but considers relevance."""
        verified_evidence = Evidence(
            source="ast", file="User.java", content="@Entity class User",
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0
        )
        weak_evidence = Evidence(
            source="lexical", file="config.yaml", content="database: postgresql",
            retrieval_method="exact_file", score=0.9, tier=1,
            provenance_status="WEAK", confidence=0.8
        )
        
        verified_scored = ScoredEvidence(evidence=verified_evidence, scores={}, overall=0.7, tier_weight=1.0)
        weak_scored = ScoredEvidence(evidence=weak_evidence, scores={}, overall=0.95, tier_weight=0.5)
        
        context = build_evidence_pack(
            query="User",
            intents=["SYMBOL"],
            entities={"symbols": ["User"]},
            scored_evidence=[weak_scored, verified_scored],
            max_evidence=10,
            retrieval_priority="balanced"
        )
        
        # In balanced, VERIFIED gets +0.2 boost
        # verified: 0.7 + 0.2 = 0.9, weak: 0.95
        # Weak should still come first since 0.95 > 0.9
        first_ref = context.pack.evidence_refs[0]
        assert "exact_file" in first_ref.basis
    
    def test_all_priority(self):
        """Test all priority sorts purely by relevance."""
        weak_evidence = Evidence(
            source="lexical", file="config.yaml", content="database: postgresql",
            retrieval_method="exact_file", score=0.9, tier=1,
            provenance_status="WEAK", confidence=0.8
        )
        verified_evidence = Evidence(
            source="ast", file="User.java", content="@Entity class User",
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0
        )
        
        weak_scored = ScoredEvidence(evidence=weak_evidence, scores={}, overall=0.95, tier_weight=0.5)
        verified_scored = ScoredEvidence(evidence=verified_evidence, scores={}, overall=0.7, tier_weight=1.0)
        
        context = build_evidence_pack(
            query="User",
            intents=["SYMBOL"],
            entities={"symbols": ["User"]},
            scored_evidence=[verified_scored, weak_scored],
            max_evidence=10,
            retrieval_priority="all"
        )
        
        # Pure relevance - weak should come first
        first_ref = context.pack.evidence_refs[0]
        assert "exact_file" in first_ref.basis
    
    def test_provenance_summary(self):
        """Test provenance summary counts."""
        evidence_list = []
        for status, method in [
            ("VERIFIED", "ast_jpa_annotation"),
            ("VERIFIED", "api_detection"),
            ("INFERRED", "graph_caller"),
            ("WEAK", "exact_file"),
            ("WEAK", "vector"),
            ("UNKNOWN", "unknown_method")
        ]:
            ev = Evidence(
                source="ast" if status != "WEAK" else "lexical",
                file="test.java",
                content="test",
                retrieval_method=method,
                score=1.0,
                tier=1,
                provenance_status=status,
                confidence=1.0 if status == "VERIFIED" else (0.95 if status == "INFERRED" else 0.8 if status == "WEAK" else 0.5)
            )
            evidence_list.append(ScoredEvidence(evidence=ev, scores={}, overall=0.9, tier_weight=1.0))
        
        context = build_evidence_pack(
            query="test",
            intents=["SYMBOL"],
            entities={"symbols": ["test"]},
            scored_evidence=evidence_list,
            max_evidence=10
        )
        
        assert context.pack.verified_count == 2
        assert context.pack.inferred_count == 1
        assert context.pack.weak_count == 2
        assert context.pack.unknown_count == 1
        assert context.pack.provenance_summary["VERIFIED"] == 2
        assert context.pack.provenance_summary["INFERRED"] == 1
        assert context.pack.provenance_summary["WEAK"] == 2
        assert context.pack.provenance_summary["UNKNOWN"] == 1
    
    def test_confidence_stats(self):
        """Test confidence statistics computation."""
        evidence_list = []
        for conf in [1.0, 0.95, 0.8, 0.5]:
            ev = Evidence(
                source="ast", file="test.java", content="test",
                retrieval_method="ast_jpa_annotation",
                score=1.0, tier=1,
                provenance_status="VERIFIED", confidence=conf
            )
            evidence_list.append(ScoredEvidence(evidence=ev, scores={}, overall=0.9, tier_weight=1.0))
        
        context = build_evidence_pack(
            query="test",
            intents=["SYMBOL"],
            entities={"symbols": ["test"]},
            scored_evidence=evidence_list,
            max_evidence=10
        )
        
        assert context.pack.confidence_stats["min"] == 0.5
        assert context.pack.confidence_stats["max"] == 1.0
        assert context.pack.confidence_stats["avg"] == 0.8125  # (1.0 + 0.95 + 0.8 + 0.5) / 4
    
    def test_max_evidence_limit(self):
        """Test max_evidence limits output."""
        evidence_list = []
        for i in range(20):
            ev = Evidence(
                source="ast", file=f"test{i}.java", content="test",
                retrieval_method="ast_jpa_annotation",
                score=1.0, tier=1,
                provenance_status="VERIFIED", confidence=1.0
            )
            evidence_list.append(ScoredEvidence(evidence=ev, scores={}, overall=0.9, tier_weight=1.0))
        
        context = build_evidence_pack(
            query="test",
            intents=["SYMBOL"],
            entities={"symbols": ["test"]},
            scored_evidence=evidence_list,
            max_evidence=5
        )
        
        assert context.pack.total_evidence == 5
    
    def test_formatted_evidence_contains_provenance(self):
        """Test formatted evidence includes provenance indicators."""
        evidence = Evidence(
            source="ast", file="User.java", content="@Entity public class User {}",
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0
        )
        scored = ScoredEvidence(evidence=evidence, scores={}, overall=0.9, tier_weight=1.0)
        
        context = build_evidence_pack(
            query="User",
            intents=["SYMBOL"],
            entities={"symbols": ["User"]},
            scored_evidence=[scored],
            max_evidence=10
        )
        
        formatted = context.formatted_evidence
        assert "VERIFIED" in formatted
        assert "conf=1.00" in formatted
        assert "rel=0.90" in formatted
        assert "User.java" in formatted
    
    def test_citation_map(self):
        """Test citation map creation."""
        evidence_list = []
        for i in range(3):
            ev = Evidence(
                source="ast", file=f"test{i}.java", content="test",
                retrieval_method="ast_jpa_annotation",
                score=1.0, tier=1,
                provenance_status="VERIFIED", confidence=1.0,
                evidence_id=f"evid-{i}"
            )
            evidence_list.append(ScoredEvidence(evidence=ev, scores={}, overall=0.9, tier_weight=1.0))
        
        context = build_evidence_pack(
            query="test",
            intents=["SYMBOL"],
            entities={"symbols": ["test"]},
            scored_evidence=evidence_list,
            max_evidence=10
        )
        
        assert len(context.citation_map) == 3
        assert "evid-0" in context.citation_map
        assert "evid-1" in context.citation_map
        assert "evid-2" in context.citation_map


class TestQueryRouter:
    """Test query routing to retrieval strategies."""
    
    def test_api_intent_routes_to_api_methods(self):
        """Test API intent routes to API detection methods."""
        routing = route_query(["API"])
        
        assert "api_detection" in routing["retrieval_methods"]
        assert "exact_symbol" in routing["retrieval_methods"]
        assert routing["priority"] == "verified_first"
        assert routing["require_verified"] is True
    
    def test_flow_intent_routes_to_graph_methods(self):
        """Test FLOW intent routes to graph/flow methods."""
        routing = route_query(["FLOW"])
        
        assert "flow_trace" in routing["retrieval_methods"]
        assert "graph_caller" in routing["retrieval_methods"]
        assert "graph_callee" in routing["retrieval_methods"]
        assert routing["priority"] == "verified_first"
        assert routing["require_verified"] is True
    
    def test_database_intent_routes_to_orm_methods(self):
        """Test DATABASE intent routes to ORM detection methods."""
        routing = route_query(["DATABASE"])
        
        assert "ast_jpa_annotation" in routing["retrieval_methods"]
        assert "ast_sqlalchemy_model" in routing["retrieval_methods"]
        assert "ast_prisma_model" in routing["retrieval_methods"]
        assert "ast_typeorm_entity" in routing["retrieval_methods"]
        assert "manifest_file" in routing["retrieval_methods"]
    
    def test_repository_overview_balanced_priority(self):
        """Test REPOSITORY_OVERVIEW uses balanced priority."""
        routing = route_query(["REPOSITORY_OVERVIEW"])
        
        assert routing["priority"] == "balanced"
        assert routing["max_evidence"] >= 50
    
    def test_symbol_intent_limits_evidence(self):
        """Test SYMBOL intent limits evidence count."""
        routing = route_query(["SYMBOL"])
        
        assert routing["max_evidence"] <= 25
    
    def test_multi_intent_combines_methods(self):
        """Test multiple intents combine retrieval methods."""
        routing = route_query(["API", "DATABASE", "FLOW"])
        
        # Should have methods from all three
        methods = routing["retrieval_methods"]
        assert "api_detection" in methods
        assert "ast_jpa_annotation" in methods
        assert "flow_trace" in methods
        assert "graph_caller" in methods
    
    def test_unknown_intent_uses_defaults(self):
        """Test unknown intent uses defaults."""
        routing = route_query(["UNKNOWN_INTENT"])
        
        assert routing["priority"] == "verified_first"
        assert routing["max_evidence"] == 50
        assert routing["require_verified"] is False


class TestExecutionRetriever:
    """Test execution flow retriever."""
    
    def test_retrieve_returns_evidence_structure(self):
        """Test retriever returns proper evidence structure."""
        # This is more of an integration test - just verify class exists
        from app.services.evidence_pack_service import ExecutionRetriever
        assert ExecutionRetriever is not None


class TestRetrievalPriorityStrategies:
    """Test different retrieval priority strategies."""
    
    def test_verified_first_always_first(self):
        """VERIFIED evidence always comes first in verified_first mode."""
        builder = EvidencePackBuilder()
        
        # Create mixed evidence with varying relevance
        evidence_data = [
            ("WEAK", "exact_file", 0.99),
            ("VERIFIED", "ast_jpa_annotation", 0.50),
            ("INFERRED", "graph_caller", 0.90),
            ("WEAK", "vector", 0.95),
        ]
        
        scored_list = []
        for status, method, relevance in evidence_data:
            ev = Evidence(
                source="ast" if status != "WEAK" else "lexical",
                file=f"test.java",
                content="test",
                retrieval_method=method,
                score=1.0, tier=1,
                provenance_status=status,
                confidence=1.0 if status == "VERIFIED" else (0.95 if status == "INFERRED" else 0.8)
            )
            scored_list.append(ScoredEvidence(evidence=ev, scores={}, overall=relevance, tier_weight=1.0))
        
        # Test verified_first - VERIFIED should be first despite lowest relevance
        sorted_evidence = builder._sort_by_priority(scored_list, "verified_first")
        assert sorted_evidence[0].evidence.provenance_status == "VERIFIED"
        
        # Test all - highest relevance first (WEAK with 0.99)
        sorted_evidence = builder._sort_by_priority(scored_list, "all")
        assert sorted_evidence[0].evidence.provenance_status == "WEAK"
        assert sorted_evidence[0].evidence.retrieval_method == "exact_file"
        
        # Test balanced - VERIFIED gets boost
        # VERIFIED: 0.50 + 0.2 = 0.70
        # WEAK 0.99: 0.99 (no boost)
        # INFERRED: 0.90 (no boost, not VERIFIED)
        # WEAK 0.95: 0.95 (no boost)
        sorted_evidence = builder._sort_by_priority(scored_list, "balanced")
        # WEAK 0.99 should still be first
        assert sorted_evidence[0].evidence.provenance_status == "WEAK"
        assert sorted_evidence[0].evidence.retrieval_method == "exact_file"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])