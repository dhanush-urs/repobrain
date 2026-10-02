"""
Tests for BlueprintValidator.

Tests that the validator:
1. Checks provenance coverage in required sections
2. Validates confidence thresholds
3. Rejects UNKNOWN in critical sections
4. Performs cross-consistency checks
5. Validates evidence quality
6. Computes correct scores
"""
import pytest
from datetime import datetime, timezone
from unittest.mock import Mock

from app.schemas.blueprint import (
    BlueprintFullResponse,
    BlueprintRepositoryOverview,
    BlueprintArchitectureAnalysis,
    BlueprintTechnologyStack,
    BlueprintTechnologyItem,
    BlueprintDatabaseArchitecture,
    BlueprintAPIEndpoint,
    BlueprintDomainItem,
    BlueprintServiceItem,
    BlueprintWorkflowItem,
    BlueprintSecurityItem,
    BlueprintEnvironmentVariable,
    BlueprintConfidenceReport,
    BlueprintEvidenceReport,
    BlueprintProjectOverview,
    BlueprintMajorModule,
    BlueprintSystemComponents,
    BlueprintOnboardingGuide,
    BlueprintBuildPlanStep,
    BlueprintDataModel,
    BlueprintDependencyGraph,
    BlueprintArchitectureDiagrams,
    BlueprintDatabaseSchema,
    BlueprintMetadata,
    BlueprintRebuildPrompts,
    BlueprintRepositoryRisk,
    BlueprintGapItem,
    EvidenceStatus,
    EvidenceSourceType,
    EvidenceRef,
    BlueprintValidationConfig,
)
from app.services.blueprint_validator import BlueprintValidator, validate_blueprint


class TestBlueprintValidator:
    """Test BlueprintValidator."""

    @pytest.fixture
    def valid_blueprint(self):
        """Create a valid blueprint with full provenance."""
        evidence = [
            EvidenceRef(source_type=EvidenceSourceType.MANIFEST, file="requirements.txt", line=10, basis="dependency"),
            EvidenceRef(source_type=EvidenceSourceType.AST, file="main.py", line=1, symbol="FastAPI", basis="import"),
        ]

        return BlueprintFullResponse(
            repo_id="test-123",
            generated_at=datetime.now(timezone.utc),
            generation_mode="evidence_backed",
            repository_overview=BlueprintRepositoryOverview(
                type="Web API",
                type_confidence=80,
                type_evidence=evidence,
                description="A test API",
                repository_url="https://github.com/test/test",
            ),
            architecture_analysis=BlueprintArchitectureAnalysis(
                primary_pattern="Layered",
                description="Layered architecture",
                confidence=75,
                evidence=evidence,
                supporting_files=["main.py"],
                supporting_directories=["app/"],
            ),
            technology_stack=BlueprintTechnologyStack(
                languages=[
                    BlueprintTechnologyItem(name="Python", category="language", status=EvidenceStatus.VERIFIED, evidence=evidence, version="3.11"),
                ],
                frameworks=[
                    BlueprintTechnologyItem(name="FastAPI", category="framework", status=EvidenceStatus.VERIFIED, evidence=evidence, version="0.109"),
                ],
                databases=[
                    BlueprintTechnologyItem(name="PostgreSQL", category="database", status=EvidenceStatus.INFERRED, evidence=evidence, version="15"),
                ],
                infrastructure=[],
                ai_ml=[],
                queues=[],
                orms=[],
                backend=["FastAPI"],
                database=["PostgreSQL"],
                frontend=[],
                ai=[],
            ),
            business_domains=[
                BlueprintDomainItem(
                    name="User Management",
                    description="Handle users",
                    files=["api.py", "models/user.py"],
                    symbols=["User", "UserService"],
                    api_routes=["/api/users"],
                    services=["UserService"],
                    tables=["users"],
                    entry_files=["api.py"],
                    confidence=75,
                    evidence=evidence,
                ),
            ],
            service_architecture=[
                BlueprintServiceItem(
                    name="UserService",
                    purpose="Manage users",
                    file="services/user.py",
                    domain="User Management",
                    confidence=80,
                    evidence=evidence,
                ),
            ],
            api_architecture=[
                BlueprintAPIEndpoint(
                    method="GET",
                    path="/api/users",
                    handler="get_users",
                    handler_file="api.py",
                    handler_line=10,
                    framework="FastAPI",
                    status=EvidenceStatus.VERIFIED,
                    evidence=evidence,
                ),
            ],
            database_architecture=BlueprintDatabaseArchitecture(
                db_type="PostgreSQL",
                db_paradigm="Relational",
                orm="SQLAlchemy",
                tables=[{"name": "users"}],
                collections=[],
                relationships=[],
                entity_diagram="",
                total_tables=1,
                evidence=evidence,
            ),
            core_workflows=[],
            security_considerations=[],
            environment_variables=[
                BlueprintEnvironmentVariable(
                    name="DATABASE_URL",
                    category="database",
                    source=".env.example",
                    required=True,
                    status=EvidenceStatus.VERIFIED,
                    evidence=evidence,
                ),
            ],
            confidence_report=BlueprintConfidenceReport(
                overall=75,
                repository_type=80,
                architecture=75,
                tech_stack=80,
                services=80,
                workflows=50,
                database=75,
                api=75,
                domains=75,
                content_coverage=60,
                note="Test",
            ),
            evidence_report=BlueprintEvidenceReport(
                total_claims=10,
                validated_claims=9,
                rejected_claims=1,
                critic_notes=[],
            ),
            project_overview=BlueprintProjectOverview(
                project_type="Web API",
                architecture_style="Layered",
                primary_language="Python",
                description="A test API",
                repository_url="https://github.com/test/test",
                detection_confidence="80%",
            ),
            architecture_overview=BlueprintArchitectureAnalysis(
                primary_pattern="Layered",
                description="Layered architecture",
                confidence=75,
                evidence=evidence,
                supporting_files=["main.py"],
                supporting_directories=["app/"],
            ),
            major_modules=[
                BlueprintMajorModule(
                    name="User Management",
                    purpose="Handle users",
                    directory="api",
                    file_count=2,
                    key_files=["api.py"],
                    languages=["Python"],
                    has_tests=False,
                ),
            ],
            system_components=BlueprintSystemComponents(
                services=[{"name": "UserService", "purpose": "Manage users"}],
                apis=[{"name": "/api/users", "path": "/api/users"}],
                databases=[{"name": "PostgreSQL", "type": "database"}],
                storage=[],
                background_jobs=[],
            ),
            onboarding_guide=BlueprintOnboardingGuide(
                recommended_reading_order=["main.py"],
                recommended_modules=["User Management"],
                high_attention_files=["api.py"],
                notes="Study the code",
            ),
            build_plan=[
                BlueprintBuildPlanStep(
                    step=1,
                    title="Setup",
                    description="Initialize project",
                    files_to_create=["README.md"],
                ),
            ],
            api_specification=[
                BlueprintAPIEndpoint(
                    method="GET",
                    path="/api/users",
                    handler="get_users",
                    handler_file="api.py",
                    handler_line=10,
                    framework="FastAPI",
                    status=EvidenceStatus.VERIFIED,
                    evidence=evidence,
                ),
            ],
            data_models=[],
            configuration_map=[
                BlueprintEnvironmentVariable(
                    name="DATABASE_URL",
                    category="database",
                    source=".env.example",
                    required=True,
                    status=EvidenceStatus.VERIFIED,
                    evidence=evidence,
                ),
            ],
            dependency_graph=BlueprintDependencyGraph(
                file_dependencies=[],
                top_external_packages=[],
                nodes=[],
                edges=[],
            ),
            function_call_graph=[],
            database_schema=BlueprintDatabaseSchema(
                db_type="PostgreSQL",
                tables=[{"name": "users"}],
                total_tables=1,
                entity_diagram="",
                relationships=[],
            ),
            frontend_backend_map=[],
            architecture_diagrams=BlueprintArchitectureDiagrams(
                system_architecture={"nodes": [], "edges": []},
                service_diagram={"nodes": [], "edges": []},
                api_diagram={"nodes": [], "edges": []},
                dependency_diagram={"nodes": [], "edges": []},
            ),
            rebuild_prompts=BlueprintRebuildPrompts(
                base_prompt="Test prompt",
                cursor_prompt="Test",
                kiro_prompt="Test",
                claude_prompt="Test",
                openai_prompt="Test",
                prompt_length=10,
            ),
            repository_risks=[],
            gap_analysis=[],
            coding_prompt="Test",
            metadata=BlueprintMetadata(
                total_files=50,
                total_edges=100,
                test_ratio=0.1,
                languages=["Python"],
                architecture_style="Layered",
                project_type="Web API",
                apis_detected=1,
                models_detected=0,
                tables_detected=1,
                env_vars_detected=1,
                risks_detected=0,
                gaps_detected=0,
                domains_detected=1,
                services_detected=1,
                content_coverage_pct=60,
                overall_confidence=75,
            ),
        )

    def test_valid_blueprint_passes(self, valid_blueprint):
        """Test that a valid blueprint passes validation."""
        result = validate_blueprint(valid_blueprint)

        assert result.is_valid is True
        assert result.overall_score > 50
        assert len([i for i in result.issues if i.severity == "error"]) == 0

    def test_low_overall_confidence_fails(self, valid_blueprint):
        """Test that low overall confidence causes failure."""
        valid_blueprint.confidence_report.overall = 29  # Below 30 threshold for error

        result = validate_blueprint(valid_blueprint)

        assert result.is_valid is False
        assert any(i.severity == "error" and i.issue_type == "low_confidence" for i in result.issues)

    def test_missing_provenance_in_required_section(self, valid_blueprint):
        """Test that missing provenance in required section creates warning."""
        # Remove evidence from tech stack framework
        valid_blueprint.technology_stack.frameworks[0].evidence = []

        result = validate_blueprint(valid_blueprint)

        assert any(i.issue_type == "missing_provenance" for i in result.issues)

    def test_unknown_in_critical_section_rejected(self, valid_blueprint):
        """Test that UNKNOWN status in critical section causes error."""
        # Set framework status to UNKNOWN
        valid_blueprint.technology_stack.frameworks[0].status = EvidenceStatus.UNKNOWN

        result = validate_blueprint(valid_blueprint)

        assert any(i.issue_type == "unknown_rejected" and i.severity == "error" for i in result.issues)

    def test_cross_consistency_tech_stack_apis(self, valid_blueprint):
        """Test cross-consistency between tech stack and APIs."""
        # Add API with framework not in tech stack
        valid_blueprint.api_architecture.append(
            BlueprintAPIEndpoint(
                method="GET",
                path="/api/other",
                handler="other",
                handler_file="other.py",
                handler_line=1,
                framework="Django",  # Not in tech stack
                status=EvidenceStatus.VERIFIED,
                evidence=[],
            )
        )

        result = validate_blueprint(valid_blueprint)

        assert any("not reflected in technology stack" in w for w in result.warnings)

    def test_cross_consistency_database(self, valid_blueprint):
        """Test cross-consistency between tech stack and database."""
        # Set database to MySQL but tech stack has PostgreSQL
        valid_blueprint.database_architecture.db_type = "MySQL"

        result = validate_blueprint(valid_blueprint)

        assert any("not in technology stack" in w for w in result.warnings)

    def test_domain_without_evidence_warning(self, valid_blueprint):
        """Test domain without evidence creates warning."""
        valid_blueprint.business_domains[0].evidence = []
        valid_blueprint.business_domains[0].files = []
        valid_blueprint.business_domains[0].symbols = []

        result = validate_blueprint(valid_blueprint)

        assert any(i.section == "business_domains" and i.issue_type == "inconsistent" for i in result.issues)

    def test_service_without_file_warning(self, valid_blueprint):
        """Test service without file reference creates warning."""
        valid_blueprint.service_architecture[0].file = None
        valid_blueprint.service_architecture[0].evidence = []

        result = validate_blueprint(valid_blueprint)

        assert any(i.section == "service_architecture" and i.issue_type == "missing_provenance" for i in result.issues)

    def test_api_without_handler_warning(self, valid_blueprint):
        """Test API endpoint without handler creates warning."""
        valid_blueprint.api_architecture[0].handler = None
        valid_blueprint.api_architecture[0].handler_file = None

        result = validate_blueprint(valid_blueprint)

        assert any(i.section == "api_architecture" and i.issue_type == "missing_provenance" for i in result.issues)

    def test_evidence_report_validation_rate(self, valid_blueprint):
        """Test evidence report validation rate check."""
        # Set low validation rate
        valid_blueprint.evidence_report.total_claims = 100
        valid_blueprint.evidence_report.validated_claims = 50  # 50% < 80% threshold

        result = validate_blueprint(valid_blueprint)

        assert any(i.field == "validation_rate" and i.issue_type == "low_confidence" for i in result.issues)

    def test_backward_compat_inconsistency(self, valid_blueprint):
        """Test backward-compat inconsistency detection."""
        # Mismatch project_type
        valid_blueprint.project_overview.project_type = "Different Type"

        result = validate_blueprint(valid_blueprint)

        assert any(i.section == "project_overview" and i.issue_type == "inconsistent" for i in result.issues)

    def test_score_computation(self, valid_blueprint):
        """Test score computation with issues."""
        # Add some issues
        valid_blueprint.technology_stack.frameworks[0].status = EvidenceStatus.UNKNOWN

        result = validate_blueprint(valid_blueprint)

        # Score should be reduced from base confidence
        assert result.overall_score < valid_blueprint.confidence_report.overall
        assert result.overall_score >= 0

    def test_summary_generation(self, valid_blueprint):
        """Test validation summary generation."""
        result = validate_blueprint(valid_blueprint)

        summary = result.summary
        assert "total_issues" in summary
        assert "errors" in summary
        assert "warnings" in summary
        assert "info" in summary
        assert "sections_checked" in summary
        assert "evidence_validation_rate" in summary
        assert "overall_confidence" in summary
        assert summary["evidence_validation_rate"] == 0.9  # 9/10
        assert summary["overall_confidence"] == 75

    def test_custom_config(self, valid_blueprint):
        """Test validator with custom config."""
        config = BlueprintValidationConfig(
            min_verifiable_coverage=0.5,  # Lower threshold
            min_overall_confidence=40,
        )

        # This blueprint has 90% validation rate, should pass with 0.5
        result = validate_blueprint(valid_blueprint, config)

        # With lower threshold, should still pass (no low confidence issue for validation rate)
        validation_rate_issues = [i for i in result.issues if i.field == "validation_rate"]
        assert len(validation_rate_issues) == 0


class TestValidatorConfig:
    """Test BlueprintValidationConfig."""

    def test_defaults(self):
        """Test default config values."""
        config = BlueprintValidationConfig()

        assert config.min_verifiable_coverage == 0.8
        assert config.min_overall_confidence == 50
        assert "technology_stack" in config.require_provenance_for
        assert "api_architecture" in config.require_provenance_for
        assert "architecture_analysis" in config.require_provenance_for
        assert "database_architecture" in config.require_provenance_for
        assert "service_architecture" in config.require_provenance_for
        assert "technology_stack.frameworks" in config.reject_unknown_in
        assert "api_architecture" in config.reject_unknown_in
        assert "architecture_analysis" in config.reject_unknown_in

    def test_custom_config(self):
        """Test custom config values."""
        config = BlueprintValidationConfig(
            min_verifiable_coverage=0.9,
            min_overall_confidence=60,
            require_provenance_for=["custom_section"],
            reject_unknown_in=["custom_section"],
        )

        assert config.min_verifiable_coverage == 0.9
        assert config.min_overall_confidence == 60
        assert config.require_provenance_for == ["custom_section"]
        assert config.reject_unknown_in == ["custom_section"]


class TestValidationIssue:
    """Test BlueprintValidationIssue schema."""

    def test_issue_creation(self):
        """Test creating validation issue."""
        from app.schemas.blueprint import BlueprintValidationIssue

        issue = BlueprintValidationIssue(
            section="technology_stack",
            field="frameworks[0]",
            issue_type="missing_provenance",
            severity="warning",
            message="Framework has no evidence",
            expected_status=EvidenceStatus.VERIFIED,
            actual_status=EvidenceStatus.UNKNOWN,
        )

        assert issue.section == "technology_stack"
        assert issue.issue_type == "missing_provenance"
        assert issue.severity == "warning"
        assert issue.expected_status == EvidenceStatus.VERIFIED
        assert issue.actual_status == EvidenceStatus.UNKNOWN


# Integration test
@pytest.mark.integration
class TestValidatorIntegration:
    """Integration tests for validator."""

    def test_validator_with_real_blueprint(self):
        """Test validator with real blueprint from service."""
        pytest.skip("Integration test - requires running service")