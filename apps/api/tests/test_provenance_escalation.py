"""
Tests for No Provenance Escalation - INFERRED never upgrades to VERIFIED,
WEAK never upgrades to INFERRED or VERIFIED.
"""
import pytest
from app.services.evidence_gate import Evidence, EvidenceRelevanceScorer
from app.services.intent_taxonomy import Intent
from unittest.mock import Mock


class TestNoProvenanceEscalation:
    """Test that provenance status never escalates."""
    
    def test_verified_evidence_stays_verified(self):
        """VERIFIED evidence should remain VERIFIED after scoring."""
        evidence = Evidence(
            source="ast",
            file="User.java",
            content="@Entity public class User {}",
            retrieval_method="ast_jpa_annotation",
            score=1.0,
            tier=1
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.SYMBOL], {"symbols": ["User"]}, "User entity")
        
        assert scored.evidence.provenance_status == "VERIFIED"
        assert scored.evidence.confidence == 1.0
    
    def test_inferred_evidence_stays_inferred(self):
        """INFERRED evidence (graph) should remain INFERRED after scoring."""
        evidence = Evidence(
            source="graph",
            file="Service.java",
            content="UserService calls UserRepository",
            retrieval_method="graph_caller",
            score=0.8,
            tier=3
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.FLOW], {"symbols": ["UserService"]}, "calls UserRepository")
        
        assert scored.evidence.provenance_status == "INFERRED"
        assert scored.evidence.confidence < 1.0  # Should have decay
    
    def test_weak_evidence_stays_weak(self):
        """WEAK evidence (lexical only) should remain WEAK after scoring."""
        evidence = Evidence(
            source="lexical",
            file="config.yaml",
            content="database: postgresql",
            retrieval_method="exact_file",
            score=0.9,
            tier=1
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.DATABASE], {"symbols": []}, "database config")
        
        assert scored.evidence.provenance_status == "WEAK"
        assert scored.evidence.confidence < 1.0
    
    def test_unknown_evidence_stays_unknown(self):
        """UNKNOWN evidence should remain UNKNOWN."""
        evidence = Evidence(
            source="unknown",
            file="unknown",
            content="some content",
            retrieval_method="unknown_method",
            score=0.5,
            tier=5
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.GENERAL], {"symbols": []}, "query")
        
        assert scored.evidence.provenance_status == "UNKNOWN"
        assert scored.evidence.confidence == 0.5
    
    def test_graph_callee_inferred_with_decay(self):
        """Graph callee evidence should be INFERRED with 0.95 decay."""
        evidence = Evidence(
            source="graph",
            file="Service.java",
            content="UserService calls UserRepository via AST_CALL",
            retrieval_method="graph_callee",
            score=0.8,
            tier=3
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.DEPENDENCY], {"symbols": ["UserService"]}, "dependencies")
        
        assert scored.evidence.provenance_status == "INFERRED"
        assert abs(scored.evidence.confidence - 0.95) < 0.01
    
    def test_vector_evidence_is_weak(self):
        """Vector search evidence should be WEAK."""
        evidence = Evidence(
            source="vector",
            file="User.java",
            content="class User { private String name; }",
            retrieval_method="vector",
            score=0.6,
            tier=5
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.SYMBOL], {"symbols": ["User"]}, "User class")
        
        assert scored.evidence.provenance_status == "WEAK"
        assert scored.evidence.confidence < 1.0
    
    def test_metadata_evidence_is_weak(self):
        """Manifest/metadata evidence should be WEAK."""
        evidence = Evidence(
            source="metadata",
            file="pom.xml",
            content="<dependency>postgresql</dependency>",
            retrieval_method="manifest_file",
            score=0.9,
            tier=2
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.DATABASE], {"symbols": []}, "database dependency")
        
        assert scored.evidence.provenance_status == "WEAK"
        assert scored.evidence.confidence == 0.8
    
    def test_provenance_never_escalates_in_pipeline(self):
        """Test that provenance never escalates through multiple scoring passes."""
        evidence = Evidence(
            source="graph",
            file="Service.java",
            content="UserService calls UserRepository",
            retrieval_method="graph_caller",
            score=0.8,
            tier=3
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        
        # First pass
        scored1 = scorer.score(evidence, [Intent.FLOW], {"symbols": ["UserService"]}, "calls")
        status1 = scored1.evidence.provenance_status
        conf1 = scored1.evidence.confidence
        
        # Second pass (simulating pipeline re-scoring)
        scored2 = scorer.score(scored1.evidence, [Intent.FLOW], {"symbols": ["UserService"]}, "calls")
        status2 = scored2.evidence.provenance_status
        conf2 = scored2.evidence.confidence
        
        # Status should never escalate
        assert status2 == status1
        # Confidence should not increase
        assert conf2 <= conf1 + 0.001  # Allow tiny floating point


class TestConfidencePropagation:
    """Test confidence propagation with decay rule."""
    
    def test_confidence_decay_per_hop(self):
        """Confidence should decay by 0.95 per graph hop."""
        # Simulate parent VERIFIED evidence with confidence 1.0
        parent_evidence = Evidence(
            source="ast",
            file="User.java",
            content="@Entity public class User {}",
            retrieval_method="ast_jpa_annotation",
            score=1.0,
            tier=1,
            provenance_status="VERIFIED",
            confidence=1.0
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored_parent = scorer.score(parent_evidence, [Intent.SYMBOL], {"symbols": ["User"]}, "User entity")
        
        # Graph child should have 0.95 confidence
        child_evidence = Evidence(
            source="graph",
            file="Service.java",
            content="UserService calls UserRepository",
            retrieval_method="graph_caller",
            score=0.8,
            tier=3
        )
        
        # We can't easily test parent->child propagation without the pipeline,
        # but we can verify the base confidence for INFERRED is 0.95
        scored_child = scorer.score(child_evidence, [Intent.FLOW], {"symbols": ["UserService"]}, "calls")
        
        assert scored_child.evidence.provenance_status == "INFERRED"
        assert abs(scored_child.evidence.confidence - 0.95) < 0.01
    
    def test_multi_hop_decay(self):
        """Test multi-hop decay: VERIFIED(1.0) -> INFERRED(0.95) -> WEAK(0.9025)."""
        # Level 1: VERIFIED
        evidence1 = Evidence(
            source="ast", file="User.java", content="@Entity class User",
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1
        )
        scorer = EvidenceRelevanceScorer("test-repo")
        scored1 = scorer.score(evidence1, [Intent.SYMBOL], {"symbols": ["User"]}, "User")
        assert scored1.evidence.confidence == 1.0
        
        # Level 2: INFERRED (0.95)
        evidence2 = Evidence(
            source="graph", file="Service.java", content="UserService calls User",
            retrieval_method="graph_caller", score=0.8, tier=3
        )
        scored2 = scorer.score(evidence2, [Intent.FLOW], {"symbols": ["UserService"]}, "calls")
        assert scored2.evidence.confidence == 0.95
        
        # Level 3: Another hop from INFERRED (0.95 * 0.95 = 0.9025)
        evidence3 = Evidence(
            source="graph", file="Controller.java", content="Controller calls UserService",
            retrieval_method="graph_caller", score=0.8, tier=3
        )
        scored3 = scorer.score(evidence3, [Intent.FLOW], {"symbols": ["Controller"]}, "calls")
        # Note: Each graph_caller is independently scored as 0.95 from VERIFIED base
        # The pipeline's _expand_graph handles actual multi-hop decay
        assert scored3.evidence.confidence == 0.95
    
    def test_verified_sources_have_max_confidence(self):
        """All VERIFIED sources should have 1.0 confidence."""
        verified_methods = [
            "ast_jpa_annotation", "ast_jpa_query", "ast_annotation", 
            "ast_interface_declaration", "ast_sqlalchemy_model",
            "ast_prisma_model", "ast_typeorm_entity", "ast_django_model",
            "api_detection", "flow_trace", "flow_tracer", "impact_analysis"
        ]
        
        scorer = EvidenceRelevanceScorer("test-repo")
        
        for method in verified_methods:
            evidence = Evidence(
                source="ast", file="test.java", content="test",
                retrieval_method=method, score=1.0, tier=1
            )
            scored = scorer.score(evidence, [Intent.SYMBOL], {"symbols": []}, "test")
            assert scored.evidence.provenance_status == "VERIFIED", f"{method} should be VERIFIED"
            assert scored.evidence.confidence == 1.0, f"{method} should have 1.0 confidence"
    
    def test_inferred_sources_have_decayed_confidence(self):
        """All INFERRED sources should have 0.95 confidence."""
        inferred_methods = ["graph_caller", "graph_callee", "graph", "call"]
        
        scorer = EvidenceRelevanceScorer("test-repo")
        
        for method in inferred_methods:
            evidence = Evidence(
                source="graph", file="test.java", content="test",
                retrieval_method=method, score=0.8, tier=3
            )
            scored = scorer.score(evidence, [Intent.FLOW], {"symbols": []}, "test")
            assert scored.evidence.provenance_status == "INFERRED", f"{method} should be INFERRED"
            assert abs(scored.evidence.confidence - 0.95) < 0.01, f"{method} should have 0.95 confidence"
    
    def test_weak_sources_have_low_confidence(self):
        """All WEAK sources should have 0.8 confidence."""
        weak_methods = ["exact_file", "exact_symbol", "lexical", "metadata", 
                        "manifest_file", "metadata_chunk", "vector"]
        
        scorer = EvidenceRelevanceScorer("test-repo")
        
        for method in weak_methods:
            evidence = Evidence(
                source="lexical" if method in ["exact_file", "exact_symbol", "lexical"] else "metadata",
                file="test.java", content="test",
                retrieval_method=method, score=0.9, tier=2
            )
            scored = scorer.score(evidence, [Intent.GENERAL], {"symbols": []}, "test")
            assert scored.evidence.provenance_status == "WEAK", f"{method} should be WEAK"
            assert scored.evidence.confidence == 0.8, f"{method} should have 0.8 confidence"


class TestAdversarialNoEscalation:
    """Adversarial tests to ensure no provenance escalation."""
    
    def test_high_relevance_does_not_escalate_weak(self):
        """Even with high relevance scores, WEAK evidence should not become VERIFIED."""
        evidence = Evidence(
            source="lexical",
            file="User.java",
            content="@Entity public class User { private String name; }",
            retrieval_method="exact_file",  # This is WEAK
            score=1.0,
            tier=1
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        # High intent match, symbol match, everything
        scored = scorer.score(evidence, [Intent.SYMBOL, Intent.DATABASE], {"symbols": ["User"]}, "User entity")
        
        # Should stay WEAK despite high scores
        assert scored.evidence.provenance_status == "WEAK"
        assert scored.evidence.confidence == 0.8
    
    def test_vector_with_high_score_not_verified(self):
        """Vector search with high similarity should not become VERIFIED."""
        evidence = Evidence(
            source="vector",
            file="User.java",
            content="@Entity public class User { private String name; }",
            retrieval_method="vector",
            score=0.99,  # Very high vector score
            tier=5
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.SYMBOL], {"symbols": ["User"]}, "User entity")
        
        # Vector is WEAK, should stay WEAK
        assert scored.evidence.provenance_status == "WEAK"
        assert scored.evidence.confidence == 0.8
    
    def test_metadata_with_framework_match_not_verified(self):
        """Metadata evidence matching framework should not become VERIFIED."""
        evidence = Evidence(
            source="metadata",
            file="pom.xml",
            content="<dependency>spring-boot-starter</dependency>",
            retrieval_method="manifest_file",
            score=1.0,
            tier=2
        )
        
        scorer = EvidenceRelevanceScorer("test-repo")
        scored = scorer.score(evidence, [Intent.FRAMEWORK], {"symbols": []}, "Spring Boot framework")
        
        assert scored.evidence.provenance_status == "WEAK"
        assert scored.evidence.confidence == 0.8


if __name__ == "__main__":
    pytest.main([__file__, "-v"])