"""
Tests for BlueprintService v5 - Evidence-backed blueprint generation.

Tests that BlueprintService:
1. Consumes RepositoryBrain (does NOT do independent analysis)
2. Maps RepositoryBrain evidence to Blueprint schema with provenance
3. Only uses LLM for narrative enhancement
4. Produces valid BlueprintFullResponse with all required fields
5. Passes validation
"""
import pytest
from unittest.mock import Mock, MagicMock, patch, AsyncMock
from datetime import datetime, timezone

from app.schemas.blueprint import (
    BlueprintFullResponse,
    BlueprintRepositoryOverview,
    BlueprintTechnologyStack,
    BlueprintArchitectureAnalysis,
    BlueprintDomainItem,
    BlueprintServiceItem,
    BlueprintAPIEndpoint,
    BlueprintDatabaseArchitecture,
    BlueprintConfidenceReport,
    BlueprintEvidenceReport,
    EvidenceStatus,
    EvidenceSourceType,
    BlueprintValidationConfig,
)
from app.schemas.repository_brain import (
    RepositoryBrain,
    RepositoryIdentity,
    TechnologyEvidence,
    TechnologyItem,
    APIEvidence,
    APIEndpointEvidence,
    ArchitectureEvidence,
    DomainEvidence,
    DomainItem,
    SystemTypeEvidence,
    SystemTypeItem,
    DatabaseEvidence,
    DatabaseItem,
    DependencyEvidence,
    DependencyItem,
    ConfigurationEvidence,
    ConfigurationItem,
    FlowEvidence,
    FlowPath,
    FlowEdgeEvidence,
    ImpactEvidence,
    ImpactCategoryItem,
    SymbolEvidence,
    ProvenancedValue,
    EvidenceRef,
    EvidenceStatus as RBStatus,
    EvidenceSourceType as RBEvidenceSourceType,
    BuildBrainRequest,
    BuildBrainResponse,
)
from app.services.blueprint_service import BlueprintService
from app.services.repository_brain_service import RepositoryBrainService


# ============================================================================
# Module-level fixtures
# ============================================================================

@pytest.fixture
def mock_db():
    return Mock()


@pytest.fixture
def mock_repository():
    repo = Mock()
    repo.id = "test-repo-123"
    repo.name = "test-repo"
    repo.repo_url = "https://github.com/test/test-repo"
    repo.default_branch = "main"
    return repo


@pytest.fixture
def sample_brain():
    """Create a sample RepositoryBrain with evidence."""
    # Create evidence refs
    ev1 = EvidenceRef(source_type=RBEvidenceSourceType.MANIFEST, file="requirements.txt", line=10, basis="dependency")
    ev2 = EvidenceRef(source_type=RBEvidenceSourceType.AST, file="main.py", line=1, symbol="FastAPI", basis="import")
    ev3 = EvidenceRef(source_type=RBEvidenceSourceType.FLOW_TRACER, file="api.py", line=5, symbol="get_users", basis="route")

    brain = RepositoryBrain(
        identity=RepositoryIdentity(
            repository_id="test-repo-123",
            name="test-repo",
            url="https://github.com/test/test-repo",
            primary_languages=["Python"],
            total_files=50,
            source_files=40,
            test_files=5,
            config_files=3,
            manifests=["requirements.txt"],
            readme_present=True,
        ),
        system_type=SystemTypeEvidence(
            type="AI Agent Framework",
            confidence=85,
            evidence=[ev1, ev2],
            alternatives=[
                SystemTypeItem(type="Web API Service", confidence=10, evidence=[]),
            ],
        ),
        technology=TechnologyEvidence(
            languages=[TechnologyItem(name="Python", category="language", status=RBStatus.VERIFIED, evidence=[ev1], version="3.11")],
            frameworks=[TechnologyItem(name="FastAPI", category="framework", status=RBStatus.VERIFIED, evidence=[ev2], version="0.109")],
            databases=[TechnologyItem(name="PostgreSQL", category="database", status=RBStatus.INFERRED, evidence=[ev1], version="15")],
            infrastructure=[TechnologyItem(name="Docker", category="infrastructure", status=RBStatus.VERIFIED, evidence=[ev1])],
            ai_ml=[TechnologyItem(name="LangChain", category="ai_ml", status=RBStatus.INFERRED, evidence=[ev2])],
            queues=[TechnologyItem(name="Celery", category="queue", status=RBStatus.INFERRED, evidence=[ev1])],
            orms=[TechnologyItem(name="SQLAlchemy", category="orm", status=RBStatus.VERIFIED, evidence=[ev1], version="2.0")],
            total_languages=1,
            total_frameworks=1,
        ),
        apis=APIEvidence(
            endpoints=[
                APIEndpointEvidence(
                    method="GET", path="/api/users", handler_symbol="get_users",
                    handler_file="api.py", handler_line=10, framework="FastAPI",
                    status=RBStatus.VERIFIED, evidence=[ev3]
                ),
                APIEndpointEvidence(
                    method="POST", path="/api/users", handler_symbol="create_user",
                    handler_file="api.py", handler_line=20, framework="FastAPI",
                    status=RBStatus.VERIFIED, evidence=[ev3]
                ),
            ],
            frameworks=[TechnologyItem(name="FastAPI", category="framework", status=RBStatus.VERIFIED, evidence=[ev2])],
            total_endpoints=2,
        ),
        architecture=ArchitectureEvidence(
            pattern="Layered",
            confidence=80,
            evidence=[ev2],
            supporting_files=["main.py", "api.py", "services/"],
            supporting_directories=["app/", "tests/"],
        ),
        domains=DomainEvidence(
            domains=[
                DomainItem(name="User Management", files=["api.py", "models/user.py"], symbols=["User", "UserService"], evidence=[ev2], confidence=75),
                DomainItem(name="Authentication", files=["auth.py"], symbols=["AuthService"], evidence=[ev1], confidence=70),
            ]
        ),
        database=DatabaseEvidence(
            databases=[
                DatabaseItem(name="PostgreSQL", type="postgresql", orm="SQLAlchemy", tables=["users", "sessions"], models=["User", "Session"], migrations=["alembic/versions/"], connection_config=["DATABASE_URL"], status=RBStatus.VERIFIED, evidence=[ev1])
            ],
            orms=["SQLAlchemy"],
        ),
        dependencies=DependencyEvidence(
            declared=[
                DependencyItem(package="fastapi", version="0.109", ecosystem="pypi", source="manifest", status=RBStatus.VERIFIED, evidence=[ev1])
            ],
        ),
        configuration=ConfigurationEvidence(
            env_vars=[
                ConfigurationItem(name="DATABASE_URL", source=".env.example", status=RBStatus.VERIFIED, evidence=[ev1]),
                ConfigurationItem(name="SECRET_KEY", source=".env.example", status=RBStatus.VERIFIED, evidence=[ev1]),
            ],
            config_files=[],
            docker_config=[],
            k8s_manifests=[],
            service_urls=[],
            ports=[],
        ),
        flows=FlowEvidence(
            entry_points=["main:app"],
            paths=[
                FlowPath(
                    segments=["main:app", "get_users", "UserService.get_all"],
                    edges=[
                        FlowEdgeEvidence(source_symbol="main:app", target_symbol="get_users", relationship="CALLS", status="STATIC_VERIFIED", basis="AST", source_file="main.py", source_line=1, target_file="api.py", target_line=10),
                        FlowEdgeEvidence(source_symbol="get_users", target_symbol="UserService.get_all", relationship="CALLS", status="STATIC_VERIFIED", basis="AST", source_file="api.py", source_line=10, target_file="services/user.py", target_line=5),
                    ],
                    distance=2,
                )
            ],
            boundaries=[],
            total_symbols=10,
            total_edges=15,
            max_depth=3,
        ),
        impact=ImpactEvidence(
            execution_impact=[
                ImpactCategoryItem(identifier="UserService", entity_type="symbol", distance=1, category="execution_impact", path=["get_users", "UserService.get_all"], relationships=["calls"], status="STATIC_VERIFIED"),
            ],
            blast_radius={
                "direct_symbols": 5,
                "transitive_symbols": 12,
                "affected_files": 3,
                "affected_endpoints": 2,
                "affected_tests": 1,
                "affected_modules": 2,
            },
        ),
        symbols=SymbolEvidence(
            total_symbols=50,
            exported_symbols=20,
            calls_edges=ProvenancedValue(value=15, status=RBStatus.VERIFIED, evidence=[ev2]),
        ),
        readme_claims=[],
        provenance_notes=[],
    )
    return brain


@pytest.fixture
def mock_brain_service(sample_brain):
    """Mock RepositoryBrainService to return sample brain."""
    service = Mock(spec=RepositoryBrainService)
    service.build_brain.return_value = BuildBrainResponse(
        brain=sample_brain,
        build_time_ms=100,
        warnings=[],
    )
    return service


@pytest.fixture
def blueprint_service(mock_db, mock_brain_service):
    """Create BlueprintService with mocked dependencies."""
    with patch('app.services.blueprint_service.RepositoryBrainService', return_value=mock_brain_service):
        service = BlueprintService(mock_db)
        service.brain_service = mock_brain_service
        # Mock LLM provider
        service._llm_provider = Mock()
        service._llm_provider.model_name = "test-model"
        service._llm_provider.answer.return_value = '{"repository_description": "Test repo", "architecture_description": "Layered", "rebuild_summary": "Rebuild steps"}'
        return service


# ============================================================================
# BlueprintService Tests
# ============================================================================

class TestBlueprintService:
    """Test BlueprintService v5 - RepositoryBrain consumer."""

    def test_generate_consumes_repository_brain(self, blueprint_service, mock_repository, mock_brain_service, sample_brain):
        """Test that generate() calls RepositoryBrainService and consumes its output."""
        result = blueprint_service.generate(mock_repository)

        # Verify RepositoryBrainService was called
        mock_brain_service.build_brain.assert_called_once()
        call_args = mock_brain_service.build_brain.call_args[0][0]
        assert isinstance(call_args, BuildBrainRequest)
        assert call_args.repository_id == "test-repo-123"
        assert call_args.include_flows is True
        assert call_args.include_impact is True
        assert call_args.include_inferred is False  # Only VERIFIED/INFERRED

        # Verify result is a valid blueprint dict
        assert isinstance(result, dict)
        assert result["repo_id"] == "test-repo-123"
        assert result["generation_mode"] == "evidence_backed"
        assert result["llm_model"] == "test-model"

    def test_blueprint_has_all_v3_sections(self, blueprint_service, mock_repository):
        """Test that blueprint contains all v3 evidence-backed sections."""
        result = blueprint_service.generate(mock_repository)

        # v3 sections
        assert "repository_overview" in result
        assert "architecture_analysis" in result
        assert "technology_stack" in result
        assert "business_domains" in result
        assert "service_architecture" in result
        assert "api_architecture" in result
        assert "database_architecture" in result
        assert "core_workflows" in result
        assert "security_considerations" in result
        assert "environment_variables" in result
        assert "confidence_report" in result
        assert "evidence_report" in result

    def test_blueprint_has_all_backward_compat_sections(self, blueprint_service, mock_repository):
        """Test that blueprint contains all v2 backward-compat sections."""
        result = blueprint_service.generate(mock_repository)

        # v2 backward-compat
        assert "project_overview" in result
        assert "architecture_overview" in result
        assert "major_modules" in result
        assert "system_components" in result
        assert "onboarding_guide" in result
        assert "build_plan" in result
        assert "api_specification" in result
        assert "data_models" in result
        assert "configuration_map" in result
        assert "dependency_graph" in result
        assert "function_call_graph" in result
        assert "database_schema" in result
        assert "frontend_backend_map" in result
        assert "architecture_diagrams" in result
        assert "rebuild_prompts" in result
        assert "repository_risks" in result
        assert "gap_analysis" in result
        assert "coding_prompt" in result
        assert "metadata" in result

    def test_provenance_preserved_in_tech_stack(self, blueprint_service, mock_repository):
        """Test that technology items preserve provenance from RepositoryBrain."""
        result = blueprint_service.generate(mock_repository)

        tech = result["technology_stack"]
        # Check frameworks have provenance
        assert len(tech["frameworks"]) > 0
        fw = tech["frameworks"][0]
        assert fw["name"] == "FastAPI"
        assert fw["status"] == "VERIFIED"
        assert len(fw["evidence"]) > 0
        assert fw["evidence"][0]["source_type"] in ["ast", "manifest"]

    def test_provenance_preserved_in_apis(self, blueprint_service, mock_repository):
        """Test that API endpoints preserve provenance."""
        result = blueprint_service.generate(mock_repository)

        apis = result["api_architecture"]
        assert len(apis) == 2
        api = apis[0]
        assert api["method"] == "GET"
        assert api["path"] == "/api/users"
        assert api["framework"] == "FastAPI"
        assert api["status"] == "VERIFIED"
        assert len(api["evidence"]) > 0

    def test_provenance_preserved_in_architecture(self, blueprint_service, mock_repository):
        """Test that architecture preserves provenance."""
        result = blueprint_service.generate(mock_repository)

        arch = result["architecture_analysis"]
        assert arch["primary_pattern"] == "Layered"
        assert arch["confidence"] == 80
        assert len(arch["evidence"]) > 0
        assert arch["evidence"][0]["source_type"] in ["ast", "flow_tracer", "architecture_detector"]

    def test_provenance_preserved_in_domains(self, blueprint_service, mock_repository):
        """Test that domains preserve provenance."""
        result = blueprint_service.generate(mock_repository)

        domains = result["business_domains"]
        assert len(domains) == 2
        domain = domains[0]
        assert domain["name"] == "User Management"
        assert domain["confidence"] == 75
        assert len(domain["evidence"]) > 0

    def test_provenance_preserved_in_database(self, blueprint_service, mock_repository):
        """Test that database architecture preserves provenance."""
        result = blueprint_service.generate(mock_repository)

        db = result["database_architecture"]
        assert db["db_type"] == "PostgreSQL"
        assert db["orm"] == "SQLAlchemy"
        assert db["total_tables"] == 2
        assert len(db["evidence"]) > 0

    def test_workflows_from_flows(self, blueprint_service, mock_repository):
        """Test that workflows are derived from flow evidence."""
        result = blueprint_service.generate(mock_repository)

        workflows = result["core_workflows"]
        assert len(workflows) > 0
        wf = workflows[0]
        assert "main:app" in wf["entry_point"]
        assert len(wf["steps"]) > 0
        assert len(wf["evidence"]) > 0

    def test_confidence_report_structure(self, blueprint_service, mock_repository):
        """Test confidence report has all required fields."""
        result = blueprint_service.generate(mock_repository)

        conf = result["confidence_report"]
        required_fields = [
            "overall", "repository_type", "architecture", "tech_stack",
            "services", "workflows", "database", "api", "domains",
            "content_coverage", "note"
        ]
        for field in required_fields:
            assert field in conf

    def test_evidence_report_structure(self, blueprint_service, mock_repository):
        """Test evidence report has all required fields."""
        result = blueprint_service.generate(mock_repository)

        ev = result["evidence_report"]
        assert "total_claims" in ev
        assert "validated_claims" in ev
        assert "rejected_claims" in ev
        assert "critic_notes" in ev

    def test_llm_only_used_for_narrative(self, blueprint_service, mock_repository):
        """Test that LLM is only called for narrative, not facts."""
        result = blueprint_service.generate(mock_repository)

        # Verify LLM was called with context (not for fact generation)
        blueprint_service._llm_provider.answer.assert_called()
        call_args = blueprint_service._llm_provider.answer.call_args
        # System prompt should mention "only explain validated facts"
        # call_args is (args, kwargs) tuple
        kwargs = call_args[1] if len(call_args) > 1 else {}
        args = call_args[0] if len(call_args) > 0 else ()
        system_prompt = kwargs.get("system_prompt", "")
        user_prompt = kwargs.get("user_prompt", "")
        # Also check positional args
        if not system_prompt and len(args) > 0:
            system_prompt = args[0] if isinstance(args[0], str) else ""
        if not user_prompt and len(args) > 1:
            user_prompt = args[1] if isinstance(args[1], str) else ""
        assert "verified" in system_prompt.lower() or "verified" in user_prompt.lower()

    def test_llm_output_merged(self, blueprint_service, mock_repository):
        """Test that LLM narrative is merged into blueprint."""
        result = blueprint_service.generate(mock_repository)

        # LLM descriptions should appear in blueprint
        assert result["repository_overview"]["description"] == "Test repo"
        assert result["architecture_analysis"]["description"] == "Layered"
        assert "Rebuild steps" in result["rebuild_prompts"]["base_prompt"]

    def test_no_independent_analysis(self, blueprint_service, mock_repository, mock_brain_service):
        """Test that service does NOT perform independent analysis."""
        # The service should only call brain_service.build_brain
        # and not any other analysis methods
        result = blueprint_service.generate(mock_repository)

        # Verify only build_brain was called on brain_service
        assert mock_brain_service.build_brain.call_count == 1
        # No other analysis methods should be called
        assert not hasattr(mock_brain_service, 'analyze_tech_stack')
        assert not hasattr(mock_brain_service, 'detect_architecture')

    def test_generate_without_llm(self, blueprint_service, mock_repository):
        """Test generation without LLM enhancement."""
        blueprint_service._llm_provider = None

        result = blueprint_service.generate(mock_repository, include_llm_enhancement=False)

        # Should still produce valid blueprint
        assert result["generation_mode"] == "evidence_backed"
        assert "repository_overview" in result
        # Descriptions may be empty but structure should exist
        assert result["llm_status"] is None or result["llm_status"] == "LLM_UNAVAILABLE"

    def test_sanitize_for_json(self):
        """Test JSON sanitization removes control characters."""
        dirty = "Hello\x00World\x1fTest"
        clean = BlueprintService._sanitize_for_json(dirty)
        assert "\x00" not in clean
        assert "\x1f" not in clean
        assert clean == "HelloWorldTest"

        # Test nested
        nested = {"key": "val\x00ue", "list": ["a\x1fb", "c"]}
        clean_nested = BlueprintService._sanitize_for_json(nested)
        assert clean_nested["key"] == "value"
        assert clean_nested["list"][0] == "ab"


# ============================================================================
# BlueprintSchemas Tests
# ============================================================================

class TestBlueprintSchemas:
    """Test Blueprint schema validation."""

    def test_blueprint_full_response_validation(self):
        """Test BlueprintFullResponse validates correctly."""
        data = {
            "repo_id": "test-123",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generation_mode": "evidence_backed",
            "repository_overview": {
                "type": "Web API",
                "type_confidence": 80,
                "type_evidence": [],
                "description": "A test API",
                "repository_url": "https://github.com/test/test",
            },
            "architecture_analysis": {
                "primary_pattern": "Layered",
                "description": "Layered architecture",
                "confidence": 75,
                "evidence": [],
                "supporting_files": [],
                "supporting_directories": [],
            },
            "technology_stack": {
                "languages": [],
                "frameworks": [],
                "databases": [],
                "infrastructure": [],
                "ai_ml": [],
                "queues": [],
                "orms": [],
                "backend": [],
                "database": [],
                "frontend": [],
                "ai": [],
            },
            "business_domains": [],
            "service_architecture": [],
            "api_architecture": [],
            "database_architecture": {
                "db_type": None,
                "db_paradigm": None,
                "orm": None,
                "tables": [],
                "collections": [],
                "relationships": [],
                "entity_diagram": None,
                "total_tables": 0,
                "evidence": [],
            },
            "core_workflows": [],
            "security_considerations": [],
            "environment_variables": [],
            "confidence_report": {
                "overall": 70,
                "repository_type": 80,
                "architecture": 75,
                "tech_stack": 70,
                "services": 60,
                "workflows": 50,
                "database": 60,
                "api": 65,
                "domains": 70,
                "content_coverage": 60,
                "note": "Test",
            },
            "evidence_report": {
                "total_claims": 10,
                "validated_claims": 8,
                "rejected_claims": 2,
                "critic_notes": [],
            },
            "project_overview": {
                "project_type": "Web API",
                "architecture_style": "Layered",
                "primary_language": "Python",
                "description": "A test API",
                "repository_url": "https://github.com/test/test",
                "detection_confidence": "80%",
            },
            "architecture_overview": {
                "primary_pattern": "Layered",
                "description": "Layered architecture",
                "confidence": 75,
                "evidence": [],
                "supporting_files": [],
                "supporting_directories": [],
            },
            "major_modules": [],
            "system_components": {
                "services": [],
                "apis": [],
                "databases": [],
                "storage": [],
                "background_jobs": [],
            },
            "onboarding_guide": {
                "recommended_reading_order": [],
                "recommended_modules": [],
                "high_attention_files": [],
                "notes": "Study the code",
            },
            "build_plan": [],
            "api_specification": [],
            "data_models": [],
            "configuration_map": [],
            "dependency_graph": {
                "file_dependencies": [],
                "top_external_packages": [],
                "nodes": [],
                "edges": [],
            },
            "function_call_graph": [],
            "database_schema": {
                "db_type": None,
                "tables": [],
                "total_tables": 0,
                "entity_diagram": None,
                "relationships": [],
            },
            "frontend_backend_map": [],
            "architecture_diagrams": {
                "system_architecture": {"nodes": [], "edges": []},
                "service_diagram": {"nodes": [], "edges": []},
                "api_diagram": {"nodes": [], "edges": []},
                "dependency_diagram": {"nodes": [], "edges": []},
            },
            "rebuild_prompts": {
                "base_prompt": "Test prompt",
                "cursor_prompt": "Test",
                "kiro_prompt": "Test",
                "claude_prompt": "Test",
                "openai_prompt": "Test",
                "prompt_length": 10,
            },
            "repository_risks": [],
            "gap_analysis": [],
            "coding_prompt": "Test",
            "metadata": {
                "total_files": 50,
                "total_edges": 100,
                "test_ratio": 0.1,
                "languages": ["Python"],
                "architecture_style": "Layered",
                "project_type": "Web API",
                "apis_detected": 2,
                "models_detected": 0,
                "tables_detected": 2,
                "env_vars_detected": 2,
                "risks_detected": 0,
                "gaps_detected": 0,
                "domains_detected": 2,
                "services_detected": 0,
                "content_coverage_pct": 60,
                "overall_confidence": 70,
            },
        }

        bp = BlueprintFullResponse.model_validate(data)
        assert bp.repo_id == "test-123"
        assert bp.generation_mode == "evidence_backed"


# ============================================================================
# BlueprintValidator Tests
# ============================================================================

class TestBlueprintValidator:
    """Test BlueprintValidator."""

    def test_valid_blueprint_passes(self, blueprint_service, mock_repository):
        """Test that a valid blueprint passes validation."""
        result = blueprint_service.generate(mock_repository)
        blueprint = BlueprintFullResponse.model_validate(result)

        from app.services.blueprint_validator import validate_blueprint
        validation = validate_blueprint(blueprint)

        assert validation.is_valid is True
        assert validation.overall_score > 0

    def test_validation_config_defaults(self):
        """Test validation config has sensible defaults."""
        config = BlueprintValidationConfig()
        assert config.min_verifiable_coverage == 0.8
        assert config.min_overall_confidence == 50
        assert "technology_stack" in config.require_provenance_for
        assert "api_architecture" in config.require_provenance_for


# Integration test marker
@pytest.mark.integration
class TestBlueprintIntegration:
    """Integration tests (require database)."""

    def test_full_generation_cycle(self):
        """Test full generation cycle with real database.

        This test is marked as integration and requires:
        - Running database with ingested repository
        - RepositoryBrain services operational
        """
        pytest.skip("Integration test - requires running database")