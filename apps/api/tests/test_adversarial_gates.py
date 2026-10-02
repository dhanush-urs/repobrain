"""
Tests for Evidence Gate adversarial rejection and valid-question pass-through.

Tests the deterministic evidence gating system that prevents irrelevant
retrieval from reaching the LLM.
"""
import pytest
from unittest.mock import Mock, MagicMock, patch
from typing import List, Dict, Any
from sqlalchemy.orm import Session

from app.services.ask_repo_pipeline import AskRepoPipeline, Evidence
from app.services.evidence_gate import EvidenceRelevanceScorer, EvidenceSufficiencyGate, run_evidence_gates
from app.services.intent_taxonomy import Intent, normalize_intent, normalize_intents


class TestIntentTaxonomy:
    """Test canonical intent taxonomy normalization."""

    def test_normalize_repository_overview(self):
        assert normalize_intent("REPOSITORY_OVERVIEW") == Intent.REPOSITORY_OVERVIEW
        assert normalize_intent("repo_summary") == Intent.REPOSITORY_OVERVIEW
        assert normalize_intent("what does this repo do") == Intent.REPOSITORY_OVERVIEW
        assert normalize_intent("what is this project") == Intent.REPOSITORY_OVERVIEW

    def test_normalize_architecture(self):
        assert normalize_intent("architecture") == Intent.ARCHITECTURE
        assert normalize_intent("structure") == Intent.ARCHITECTURE
        assert normalize_intent("how does it work") == Intent.ARCHITECTURE

    def test_normalize_api(self):
        assert normalize_intent("API") == Intent.API
        assert normalize_intent("endpoints") == Intent.API
        assert normalize_intent("routes") == Intent.API

    def test_normalize_framework(self):
        assert normalize_intent("framework") == Intent.FRAMEWORK
        assert normalize_intent("fastapi") == Intent.FRAMEWORK
        assert normalize_intent("react") == Intent.FRAMEWORK

    def test_normalize_flow(self):
        assert normalize_intent("flow") == Intent.FLOW
        assert normalize_intent("trace") == Intent.FLOW
        assert normalize_intent("request flow") == Intent.FLOW

    def test_normalize_dependency(self):
        assert normalize_intent("dependency") == Intent.DEPENDENCY
        assert normalize_intent("who calls") == Intent.DEPENDENCY
        assert normalize_intent("impact") == Intent.DEPENDENCY

    def test_normalize_symbol(self):
        assert normalize_intent("symbol") == Intent.SYMBOL
        assert normalize_intent("function") == Intent.SYMBOL
        assert normalize_intent("where is") == Intent.SYMBOL

    def test_normalize_unknown_to_general(self):
        assert normalize_intent("completely_unknown_intent") == Intent.GENERAL
        assert normalize_intent("") == Intent.GENERAL

    def test_normalize_intents_list(self):
        intents = ["REPOSITORY_OVERVIEW", "ARCHITECTURE", "unknown"]
        normalized = normalize_intents(intents)
        assert normalized == [Intent.REPOSITORY_OVERVIEW, Intent.ARCHITECTURE, Intent.GENERAL]


class TestEvidenceRelevanceScorer:
    """Test deterministic evidence relevance scoring."""

    @pytest.fixture
    def scorer(self):
        return EvidenceRelevanceScorer("test_repo")

    def test_exact_symbol_match_high_score(self, scorer):
        """Exact symbol match for structural intent should score high."""
        evidence = Evidence(
            source="lexical", file="auth/service.py", symbol="login",
            content="def login(username, password): ...", score=0.95,
            retrieval_method="exact_symbol", tier=1
        )
        result = scorer.score(evidence, [Intent.SYMBOL], {"symbols": ["login"]}, "Where is login implemented?")
        # Should be HIGH relevance (>= 0.7)
        assert result.overall >= 0.7, f"Expected >= 0.7, got {result.overall}"
        assert result.scores["symbol_relevance"] == 1.0

    def test_exact_api_match_high_score(self, scorer):
        """Exact API match should score high."""
        evidence = Evidence(
            source="ast", file="routes.py", symbol="login",
            content="@app.post('/login') def login(): ...", score=0.9,
            retrieval_method="api_detection", tier=2
        )
        result = scorer.score(evidence, [Intent.API], {"symbols": ["login"]}, "What does POST /login do?")
        assert result.overall >= 0.7, f"Expected >= 0.7, got {result.overall}"

    def test_semantic_only_low_for_structural(self, scorer):
        """Semantic/vector evidence should score low for structural intents."""
        evidence = Evidence(
            source="vector", file="some/file.py", symbol=None,
            content="datetime.timedelta used for time calculations", score=0.6,
            retrieval_method="vector", tier=5
        )
        result = scorer.score(evidence, [Intent.FLOW], {}, "Trace the time travel flow")
        # Should be low because vector evidence doesn't match FLOW structural needs
        assert result.overall < 0.7, f"Expected < 0.7, got {result.overall}"

    def test_manifest_file_high_for_overview(self, scorer):
        """Manifest files should score high for repository overview."""
        evidence = Evidence(
            source="metadata", file="package.json", symbol=None,
            content='{"dependencies": {"express": "^4.18"}}', score=1.0,
            retrieval_method="manifest_file", tier=1
        )
        result = scorer.score(evidence, [Intent.REPOSITORY_OVERVIEW], {}, "What does this repository do?")
        assert result.overall >= 0.7, f"Expected >= 0.7, got {result.overall}"

    def test_metadata_high_for_framework(self, scorer):
        """Metadata should score high for framework questions."""
        evidence = Evidence(
            source="metadata", file="[Stack Classification]", symbol=None,
            content="Backend: FastAPI, Frontend: React", score=1.0,
            retrieval_method="stack_classification", tier=1
        )
        result = scorer.score(evidence, [Intent.FRAMEWORK], {}, "What frameworks does this repository use?")
        assert result.overall >= 0.7, f"Expected >= 0.7, got {result.overall}"

    def test_graph_call_high_for_flow(self, scorer):
        """Graph call evidence should score high for flow questions."""
        evidence = Evidence(
            source="graph", file="auth/service.py", symbol="login",
            content="login calls validate_user", score=0.8,
            retrieval_method="graph_caller", tier=3
        )
        result = scorer.score(evidence, [Intent.FLOW], {}, "How does login flow work?")
        assert result.overall >= 0.7, f"Expected >= 0.7, got {result.overall}"


class TestEvidenceSufficiencyGate:
    """Test deterministic evidence sufficiency gating."""

    @pytest.fixture
    def gate(self):
        return EvidenceSufficiencyGate("test_repo")

    def test_no_evidence_fails(self, gate):
        """Empty evidence pool should fail gate."""
        result = gate.check([], [Intent.SYMBOL], {}, "Where is login?")
        assert result.pass_gate is False
        assert result.reason == "NO_EVIDENCE"
        assert result.category == "retrieval"

    # --- 7 Mandatory Regression Adversarial Tests ---
    
    def test_adversarial_flux_capacitor_rejected(self, gate):
        """Generic adversarial: flux capacitor"""
        result = gate.check([], [Intent.LOCATION], {}, "Where is the flux capacitor implemented?")
        assert result.pass_gate is False
        assert result.reason == "ADVERSARIAL_QUERY_NO_EVIDENCE"
        assert result.category == "adversarial"

    def test_adversarial_quantum_computer_rejected(self, gate):
        result = gate.check([], [Intent.LOCATION], {}, "Where is the quantum computer module?")
        assert result.pass_gate is False
        assert result.reason == "ADVERSARIAL_QUERY_NO_EVIDENCE"

    def test_adversarial_time_travel_rejected(self, gate):
        result = gate.check([], [Intent.API], {}, "Show me the time travel API.")
        assert result.pass_gate is False
        assert result.reason == "ADVERSARIAL_QUERY_NO_EVIDENCE"

    def test_adversarial_teleportation_rejected(self, gate):
        result = gate.check([], [Intent.LOCATION], {}, "What file implements the teleportation service?")
        assert result.pass_gate is False

    def test_adversarial_authenticate_unicorn_rejected(self, gate):
        result = gate.check([], [Intent.DEPENDENCY], {}, "Who calls the nonexistent authenticate_unicorn() function?")
        assert result.pass_gate is False

    def test_adversarial_dragon_database_rejected(self, gate):
        result = gate.check([], [Intent.DATABASE], {}, "Which database table stores dragons?")
        assert result.pass_gate is False

    def test_adversarial_warp_drive_rejected(self, gate):
        result = gate.check([], [Intent.CONFIG], {}, "What is the warp drive configuration?")
        assert result.pass_gate is False

    # --- Valid Question Tests ---

    def test_valid_question_with_high_relevance_passes(self, gate):
        """Valid question with sufficient evidence should pass."""
        scored = Mock()
        scored.overall = 0.8
        scored.evidence = Mock()
        scored.evidence.retrieval_method = "manifest_file"
        scored.evidence.content = "fastapi"
        
        result = gate.check([scored], [Intent.FRAMEWORK], {}, "What frameworks does this repository use?")
        assert result.pass_gate is True
        assert result.reason == "SUFFICIENT"

    def test_api_question_requires_api_evidence(self, gate):
        """API question without API evidence should fail."""
        scored = Mock()
        scored.overall = 0.8
        scored.evidence = Mock()
        scored.evidence.retrieval_method = "metadata"
        scored.evidence.content = "some config"
        
        result = gate.check([scored], [Intent.API], {}, "What APIs are available?")
        assert result.pass_gate is False
        assert result.reason == "NO_API_EVIDENCE"

    def test_flow_question_requires_call_graph(self, gate):
        """FLOW question without call graph evidence should fail."""
        scored = Mock()
        scored.overall = 0.8
        scored.evidence = Mock()
        scored.evidence.retrieval_method = "metadata"
        scored.evidence.content = "some metadata"
        
        result = gate.check([scored], [Intent.FLOW], {}, "How does a request flow through the system?")
        assert result.pass_gate is False
        assert result.reason == "NO_FLOW_EVIDENCE"

    def test_overview_requires_repo_metadata(self, gate):
        """REPOSITORY_OVERVIEW without metadata should fail."""
        scored = Mock()
        scored.overall = 0.8
        scored.evidence = Mock()
        scored.evidence.retrieval_method = "vector"
        scored.evidence.content = "some code"
        
        result = gate.check([scored], [Intent.REPOSITORY_OVERVIEW], {}, "What does this repository do?")
        assert result.pass_gate is False
        assert result.reason == "NO_REPO_METADATA"

    def test_semantic_question_needs_multiple_sources(self, gate):
        """SEMANTIC question needs at least 2 medium+ relevance sources."""
        from app.services.evidence_gate import ScoredEvidence, Evidence
        
        # Create a medium relevance scored evidence (0.5)
        evidence = Evidence(
            source="vector", file="auth.py", symbol="authenticate",
            content="def authenticate(): ...", score=0.5,
            retrieval_method="vector", tier=5
        )
        scored = ScoredEvidence(evidence=evidence, scores={}, overall=0.5, tier_weight=1.0)
        
        result = gate.check([scored], [Intent.SEMANTIC], {}, "Explain how authentication works")
        assert result.pass_gate is False
        assert result.reason == "INSUFFICIENT_SEMANTIC_EVIDENCE"

    def test_adversarial_with_high_relevance_evidence_passes(self, gate):
        """Adversarial query with actual matching evidence should pass (edge case)."""
        from app.services.evidence_gate import ScoredEvidence
        evidence = Evidence(
            source="lexical", file="auth.py", symbol="flux_capacitor",
            content="def flux_capacitor(): ...", score=0.95,
            retrieval_method="exact_symbol", tier=1
        )
        scored = ScoredEvidence(evidence=evidence, scores={}, overall=0.8, tier_weight=1.0)
        
        result = gate.check([scored], [Intent.LOCATION], {}, "Where is the flux capacitor implemented?")
        # This should pass because evidence actually contains the term
        assert result.pass_gate is True


class TestRunEvidenceGatesIntegration:
    """Integration tests for run_evidence_gates function."""

    def test_run_evidence_gates_returns_scored_and_gate_result(self):
        """run_evidence_gates should return scored evidence and gate result."""
        evidence = [
            Evidence(source="lexical", file="auth.py", symbol="login",
                     content="def login(): ...", score=0.95, retrieval_method="exact_symbol", tier=1)
        ]
        intents = ["SYMBOL"]
        entities = {"symbols": ["login"]}
        query = "Where is login implemented?"
        
        scored, gate_result = run_evidence_gates("test_repo", evidence, intents, entities, query)
        
        assert isinstance(scored, list)
        assert len(scored) == 1
        assert hasattr(scored[0], 'overall')
        assert hasattr(gate_result, 'pass_gate')
        assert hasattr(gate_result, 'reason')


class TestEvidenceGateIntegrationWithPipeline:
    """Integration tests for Evidence Gate with AskRepoPipeline."""

    @pytest.fixture
    def mock_db(self):
        return Mock(spec=Session)

    @pytest.fixture
    def pipeline(self, mock_db):
        return AskRepoPipeline(mock_db)

    def setup_pipeline_mocks(self, pipeline, evidence_pool, intents=["LOCATION"], entities=None):
        """Helper to set up pipeline mocks."""
        if entities is None:
            entities = {}
        pipeline._retrieve_all_sources = Mock(return_value=evidence_pool)
        pipeline._rank_and_deduplicate = Mock(side_effect=lambda x: x)
        pipeline._query_understanding = Mock(return_value={
            "intents": intents, "entities": entities
        })
        pipeline._resolve_conversation = Mock(side_effect=lambda q, h: q)
        pipeline._get_deterministic_metadata = Mock(return_value=[])
        pipeline._get_api_endpoints = Mock(return_value=[])
        pipeline._build_context = Mock(return_value="Context")
        pipeline._synthesize = Mock(return_value=("Answer", [], "gemma3:4b", None))
        pipeline._verify_claims = Mock(return_value=("Answer", [], ["file.py"]))
        pipeline._compute_confidence = Mock(return_value=0.9)

    def test_adversarial_returns_not_found_without_llm(self, pipeline, mock_db):
        """Adversarial questions should return NOT_FOUND without calling LLM."""
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="vector", file="unrelated.py", content="datetime.timedelta", score=0.5, retrieval_method="vector", tier=5)
        ], intents=["LOCATION"])
        
        llm_called = []
        def track_synthesize(q, ctx):
            llm_called.append(True)
            return "", [], "gemma3:4b", None
        pipeline._synthesize = track_synthesize
        
        result = pipeline.ask("test_repo", "Where is the flux capacitor implemented?")
        
        assert result["mode"] == "not_found"
        assert result["answer"] == "Not found in repository context."
        assert len(llm_called) == 0  # LLM never called!
        assert "gate_result" in result["debug"]
        assert result["debug"]["gate_result"] == "ADVERSARIAL_QUERY_NO_EVIDENCE"

    def test_adversarial_quantum_computer_rejected(self, pipeline, mock_db):
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="vector", file="unrelated.py", content="quantum physics", score=0.5, retrieval_method="vector", tier=5)
        ], intents=["LOCATION"])
        
        llm_called = []
        def track_synthesize(q, ctx):
            llm_called.append(True)
            return "", [], "gemma3:4b", None
        pipeline._synthesize = track_synthesize
        
        result = pipeline.ask("test_repo", "Where is the quantum computer module?")
        
        assert result["mode"] == "not_found"
        assert len(llm_called) == 0

    def test_adversarial_time_travel_rejected(self, pipeline, mock_db):
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="vector", file="unrelated.py", content="time module", score=0.5, retrieval_method="vector", tier=5)
        ], intents=["API"])
        
        llm_called = []
        def track_synthesize(q, ctx):
            llm_called.append(True)
            return "", [], "gemma3:4b", None
        pipeline._synthesize = track_synthesize
        
        result = pipeline.ask("test_repo", "Show me the time travel API.")
        
        assert result["mode"] == "not_found"
        assert len(llm_called) == 0

    def test_adversarial_teleportation_rejected(self, pipeline, mock_db):
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="vector", file="unrelated.py", content="transport", score=0.5, retrieval_method="vector", tier=5)
        ], intents=["LOCATION"])
        
        llm_called = []
        def track_synthesize(q, ctx):
            llm_called.append(True)
            return "", [], "gemma3:4b", None
        pipeline._synthesize = track_synthesize
        
        result = pipeline.ask("test_repo", "What file implements the teleportation service?")
        
        assert result["mode"] == "not_found"
        assert len(llm_called) == 0

    def test_adversarial_authenticate_unicorn_rejected(self, pipeline, mock_db):
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="vector", file="unrelated.py", content="auth", score=0.5, retrieval_method="vector", tier=5)
        ], intents=["DEPENDENCY"])
        
        llm_called = []
        def track_synthesize(q, ctx):
            llm_called.append(True)
            return "", [], "gemma3:4b", None
        pipeline._synthesize = track_synthesize
        
        result = pipeline.ask("test_repo", "Who calls the nonexistent authenticate_unicorn() function?")
        
        assert result["mode"] == "not_found"
        assert len(llm_called) == 0

    def test_adversarial_dragon_database_rejected(self, pipeline, mock_db):
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="vector", file="unrelated.py", content="database", score=0.5, retrieval_method="vector", tier=5)
        ], intents=["DATABASE"])
        
        llm_called = []
        def track_synthesize(q, ctx):
            llm_called.append(True)
            return "", [], "gemma3:4b", None
        pipeline._synthesize = track_synthesize
        
        result = pipeline.ask("test_repo", "Which database table stores dragons?")
        
        assert result["mode"] == "not_found"
        assert len(llm_called) == 0

    def test_adversarial_warp_drive_rejected(self, pipeline, mock_db):
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="vector", file="unrelated.py", content="config", score=0.5, retrieval_method="vector", tier=5)
        ], intents=["CONFIG"])
        
        llm_called = []
        def track_synthesize(q, ctx):
            llm_called.append(True)
            return "", [], "gemma3:4b", None
        pipeline._synthesize = track_synthesize
        
        result = pipeline.ask("test_repo", "What is the warp drive configuration?")
        
        assert result["mode"] == "not_found"
        assert len(llm_called) == 0

    def test_valid_question_calls_llm(self, pipeline, mock_db):
        """Valid questions with sufficient evidence should call LLM."""
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="metadata", file="package.json", content='{"dependencies": {"express": "^4.18"}}', 
                    score=1.0, retrieval_method="manifest_file", tier=1)
        ], intents=["FRAMEWORK"])
        
        result = pipeline.ask("test_repo", "What frameworks does this repository use?")
        
        assert result["mode"] != "not_found"
        pipeline._synthesize.assert_called_once()

    def test_valid_flow_question_with_call_graph_calls_llm(self, pipeline, mock_db):
        """Valid FLOW question with call graph evidence should call LLM."""
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="graph", file="auth.py", symbol="login",
                     content="login calls validate", score=0.9, retrieval_method="graph_caller", tier=3)
        ], intents=["FLOW"])
        
        result = pipeline.ask("test_repo", "How does a request flow through the system?")
        
        assert result["mode"] != "not_found"
        pipeline._synthesize.assert_called_once()

    def test_valid_overview_with_metadata_calls_llm(self, pipeline, mock_db):
        """Valid OVERVIEW question with manifest evidence should call LLM."""
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="metadata", file="package.json", content='{"dependencies": {"express": "^4.18"}}', 
                    score=1.0, retrieval_method="manifest_file", tier=1)
        ], intents=["REPOSITORY_OVERVIEW"])
        
        result = pipeline.ask("test_repo", "What does this repository do?")
        
        assert result["mode"] != "not_found"
        pipeline._synthesize.assert_called_once()

    def test_valid_api_question_with_api_evidence_calls_llm(self, pipeline, mock_db):
        """Valid API question with API evidence should call LLM."""
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="ast", file="routes.py", symbol="login",
                     content="@app.post('/login') def login(): ...", score=0.9, retrieval_method="api_detection", tier=2)
        ], intents=["API"])
        
        result = pipeline.ask("test_repo", "What APIs are available?")
        
        assert result["mode"] != "not_found"
        pipeline._synthesize.assert_called_once()

    def test_gate_debug_info_included_in_response(self, pipeline, mock_db):
        """Gate debug info should be included in response."""
        self.setup_pipeline_mocks(pipeline, evidence_pool=[
            Evidence(source="metadata", file="package.json", content='{"dependencies": {"express": "^4.18"}}', 
                    score=1.0, retrieval_method="manifest_file", tier=1)
        ], intents=["FRAMEWORK"])
        
        result = pipeline.ask("test_repo", "What frameworks does this repository use?")
        
        assert "gate_passed" in result["debug"]
        assert result["debug"]["gate_passed"] is True
        assert "gate_reason" in result["debug"]
        assert result["debug"]["gate_reason"] == "SUFFICIENT"
        assert "gate_high_relevance" in result["debug"]
        assert "gate_total_relevant" in result["debug"]
        assert "normalized_intents" in result["debug"]


class TestRetrievalPrecision:
    """Measure retrieval precision and false-negative rates."""

    @pytest.fixture
    def scorer(self):
        return EvidenceRelevanceScorer("test_repo")

    def test_precision_relevant_higher_than_irrelevant(self, scorer):
        """Relevant evidence should score higher than irrelevant."""
        # Relevant: exact symbol match for login
        relevant = Evidence(
            source="lexical", file="auth/service.py", symbol="login",
            content="def login(username, password): ...", score=0.95,
            retrieval_method="exact_symbol", tier=1
        )
        # Irrelevant: vector match on datetime
        irrelevant = Evidence(
            source="vector", file="utils/time.py", symbol=None,
            content="from datetime import timedelta", score=0.6,
            retrieval_method="vector", tier=5
        )
        
        rel_score = scorer.score(relevant, [Intent.SYMBOL], {"symbols": ["login"]}, "Where is login?")
        irr_score = scorer.score(irrelevant, [Intent.SYMBOL], {"symbols": ["login"]}, "Where is login?")
        
        # Relevant should score significantly higher
        assert rel_score.overall > irr_score.overall + 0.2, \
            f"Relevant ({rel_score.overall:.3f}) should be > irrelevant ({irr_score.overall:.3f}) + 0.2"


# Import Mock for tests that need it
from unittest.mock import Mock