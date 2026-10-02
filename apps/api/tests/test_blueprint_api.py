"""
Tests for Blueprint API endpoints.

Tests that the API:
1. Returns cached blueprints correctly
2. Generates blueprints via POST
3. Handles cache properly
4. Returns sub-sections correctly
5. Validates blueprints
"""
import pytest
from unittest.mock import Mock, MagicMock, patch
from datetime import datetime, timezone
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.blueprint import BlueprintFullResponse


class TestBlueprintAPI:
    """Test Blueprint API endpoints."""

    @pytest.fixture
    def client(self):
        return TestClient(app)

    @pytest.fixture
    def mock_db(self):
        return Mock()

    @pytest.fixture
    def mock_repo(self):
        repo = Mock()
        repo.id = "test-repo-123"
        repo.name = "test-repo"
        repo.repo_url = "https://github.com/test/test-repo"
        repo.default_branch = "main"
        return repo

    @pytest.fixture
    def sample_blueprint(self):
        """Create a minimal valid blueprint for caching."""
        return {
            "repo_id": "test-repo-123",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generation_mode": "evidence_backed",
            "llm_model": "test-model",
            "llm_status": "success",
            "repository_overview": {
                "type": "Web API",
                "type_confidence": 80,
                "type_evidence": [],
                "description": "A test API",
                "repository_url": "https://github.com/test/test-repo",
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
                "repository_url": "https://github.com/test/test-repo",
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

    def test_get_blueprint_not_found(self, client, mock_db, mock_repo):
        """Test GET blueprint returns 404 when not cached."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=None):
            response = client.get("/api/v1/repos/test-repo-123/blueprint")
            assert response.status_code == 404
            assert "not generated yet" in response.json()["detail"]

    def test_get_blueprint_cached(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET blueprint returns cached blueprint."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint")
            assert response.status_code == 200
            data = response.json()
            assert data["repo_id"] == "test-repo-123"
            assert data["generation_mode"] == "evidence_backed"

    def test_generate_blueprint_not_ingested(self, client, mock_db, mock_repo):
        """Test generate returns 409 if repo not ingested."""
        mock_repo.default_branch = None
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo):
            response = client.post("/api/v1/repos/test-repo-123/blueprint/generate")
            assert response.status_code == 409
            assert "not been fully ingested" in response.json()["detail"]

    def test_generate_blueprint_in_progress(self, client, mock_db, mock_repo):
        """Test generate returns 429 if already in progress."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._active_generations', {"test-repo-123"}), \
             patch('app.api.v1.blueprint._active_lock', MagicMock()):
            response = client.post("/api/v1/repos/test-repo-123/blueprint/generate")
            assert response.status_code == 429
            assert "already in progress" in response.json()["detail"]

    def test_generate_blueprint_success(self, client, mock_db, mock_repo, sample_blueprint):
        """Test successful blueprint generation."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint.BlueprintService') as mock_service_class, \
             patch('app.api.v1.blueprint._set_cached_blueprint') as mock_cache, \
             patch('app.api.v1.blueprint._active_lock', MagicMock()), \
             patch('app.api.v1.blueprint._active_generations', set()):

            mock_service = Mock()
            mock_service.generate.return_value = sample_blueprint
            mock_service_class.return_value = mock_service

            response = client.post("/api/v1/repos/test-repo-123/blueprint/generate")
            assert response.status_code == 200
            data = response.json()
            assert data["repo_id"] == "test-repo-123"
            mock_cache.assert_called_once_with("test-repo-123", sample_blueprint)

    def test_generate_blueprint_with_entrypoint(self, client, mock_db, mock_repo, sample_blueprint):
        """Test generation with selected entrypoint."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint.BlueprintService') as mock_service_class, \
             patch('app.api.v1.blueprint._set_cached_blueprint'), \
             patch('app.api.v1.blueprint._active_lock', MagicMock()), \
             patch('app.api.v1.blueprint._active_generations', set()):

            mock_service = Mock()
            mock_service.generate.return_value = sample_blueprint
            mock_service_class.return_value = mock_service

            response = client.post(
                "/api/v1/repos/test-repo-123/blueprint/generate",
                json={"selected_entrypoint": "main:app"}
            )
            assert response.status_code == 200
            # Verify entrypoint was passed
            mock_service.generate.assert_called_once()
            call_kwargs = mock_service.generate.call_args[1]
            assert call_kwargs["selected_entrypoint"] == "main:app"

    def test_regenerate_clears_cache(self, client, mock_db, mock_repo, sample_blueprint):
        """Test regenerate clears cache and regenerates."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint.BlueprintService') as mock_service_class, \
             patch('app.api.v1.blueprint._clear_cached_blueprint') as mock_clear, \
             patch('app.api.v1.blueprint._set_cached_blueprint'), \
             patch('app.api.v1.blueprint._active_lock', MagicMock()), \
             patch('app.api.v1.blueprint._active_generations', set()):

            mock_service = Mock()
            mock_service.generate.return_value = sample_blueprint
            mock_service_class.return_value = mock_service

            response = client.post("/api/v1/repos/test-repo-123/blueprint/regenerate")
            assert response.status_code == 200
            mock_clear.assert_called_once_with("test-repo-123")

    def test_sub_section_apis(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /apis sub-section."""
        sample_blueprint["api_architecture"] = [{"method": "GET", "path": "/test"}]
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/apis")
            assert response.status_code == 200
            data = response.json()
            assert data["repo_id"] == "test-repo-123"
            assert data["section"] == "apis"
            assert len(data["data"]) == 1

    def test_sub_section_models(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /models sub-section."""
        sample_blueprint["data_models"] = [{"name": "User"}]
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/models")
            assert response.status_code == 200
            data = response.json()
            assert data["section"] == "models"

    def test_sub_section_workflows(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /workflows sub-section."""
        sample_blueprint["core_workflows"] = [{"name": "wf1"}]
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/workflows")
            assert response.status_code == 200
            assert response.json()["section"] == "workflows"

    def test_sub_section_risks(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /risks sub-section."""
        sample_blueprint["repository_risks"] = [{"category": "test"}]
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/risks")
            assert response.status_code == 200
            assert response.json()["section"] == "risks"

    def test_sub_section_gaps(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /gaps sub-section."""
        sample_blueprint["gap_analysis"] = [{"category": "test"}]
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/gaps")
            assert response.status_code == 200
            assert response.json()["section"] == "gaps"

    def test_sub_section_confidence(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /confidence sub-section."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/confidence")
            assert response.status_code == 200
            assert response.json()["section"] == "confidence"

    def test_sub_section_rebuild_prompt(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /rebuild-prompt sub-section."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/rebuild-prompt")
            assert response.status_code == 200
            assert response.json()["section"] == "rebuild_prompt"

    def test_export_json(self, client, mock_db, mock_repo, sample_blueprint):
        """Test GET /export/json returns JSON file."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint):
            response = client.get("/api/v1/repos/test-repo-123/blueprint/export/json")
            assert response.status_code == 200
            assert response.headers["content-type"] == "application/json"
            assert "attachment" in response.headers["content-disposition"]
            assert "blueprint-test-repo-123.json" in response.headers["content-disposition"]

    def test_validate_blueprint_not_found(self, client, mock_db, mock_repo):
        """Test validate returns 404 when blueprint not cached."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=None):
            response = client.post("/api/v1/repos/test-repo-123/blueprint/validate")
            assert response.status_code == 404

    def test_validate_blueprint_success(self, client, mock_db, mock_repo, sample_blueprint):
        """Test validate blueprint endpoint."""
        with patch('app.api.v1.blueprint.get_db', return_value=mock_db), \
             patch('app.api.v1.blueprint._get_repo_or_404', return_value=mock_repo), \
             patch('app.api.v1.blueprint._get_cached_blueprint', return_value=sample_blueprint), \
             patch('app.api.v1.blueprint.BlueprintValidator') as mock_validator_class:

            mock_validator = Mock()
            mock_validator.validate.return_value = Mock(
                is_valid=True,
                overall_score=85,
                issues=[],
                warnings=[],
                summary={"total_issues": 0}
            )
            mock_validator_class.return_value = mock_validator

            response = client.post("/api/v1/repos/test-repo-123/blueprint/validate")
            assert response.status_code == 200
            data = response.json()
            assert data["is_valid"] is True
            assert data["overall_score"] == 85


class TestBlueprintAPISchemaValidation:
    """Test API request/response schema validation."""

    def test_generate_request_defaults(self):
        """Test GenerateRequest has correct defaults."""
        from app.api.v1.blueprint import GenerateRequest
        req = GenerateRequest()
        assert req.generation_mode == "evidence_backed"
        assert req.include_llm_enhancement is True
        assert req.selected_entrypoint is None

    def test_validate_request_defaults(self):
        """Test ValidateRequest has correct defaults."""
        from app.api.v1.blueprint import ValidateRequest
        req = ValidateRequest()
        assert req.min_verifiable_coverage == 0.8
        assert req.min_overall_confidence == 50


# Integration test marker
@pytest.mark.integration
class TestBlueprintAPIIntegration:
    """Integration tests for API (require running server)."""

    def test_full_api_cycle(self):
        """Test full API cycle with real server."""
        pytest.skip("Integration test - requires running server")