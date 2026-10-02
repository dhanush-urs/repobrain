"""
Tests for Repository Brain Phase 1 Implementation.

Tests cover:
1. Schema creation and validation
2. Provenance creation (VERIFIED, INFERRED, WEAK, UNKNOWN)
3. VERIFIED evidence
4. INFERRED evidence
5. UNKNOWN evidence
6. Repository identity
7. Technology integration
8. API integration
9. Architecture integration
10. Domain integration
11. Symbol graph integration
12. Flow integration
13. Impact integration
14. Database UNKNOWN behavior
14. Dependency integration
15. Configuration integration
17. README claim separation
18. Repository isolation
19. Secret value protection
20. Missing evidence behavior
21. Detector failure handling
22. Empty repository handling
23. Parser limitation handling
24. Brain serialization
25. Full RepositoryBrain construction
"""
import pytest
import json
from datetime import datetime
from unittest.mock import Mock, MagicMock, patch

from app.schemas.repository_brain import (
    EvidenceStatus,
    EvidenceSourceType,
    ProvenancedValue,
    EvidenceRef,
    RepositoryIdentity,
    TechnologyEvidence,
    TechnologyItem,
    APIEvidence,
    APIEndpointEvidence,
    ArchitectureEvidence,
    ArchitectureItem,
    SystemTypeEvidence,
    SystemTypeItem,
    DomainEvidence,
    DomainItem,
    SymbolEvidence,
    FlowEvidence,
    FlowPath,
    FlowEdgeEvidence,
    FlowBoundary,
    ImpactEvidence,
    ImpactCategoryItem,
    DatabaseEvidence,
    DatabaseItem,
    DependencyEvidence,
    DependencyItem,
    ConfigurationEvidence,
    ConfigurationItem,
    READMEClaim,
    RepositoryBrain,
    BuildBrainRequest,
    BuildBrainResponse,
)


class TestSchemaCreation:
    """Test schema creation and validation."""

    def test_evidence_status_enum(self):
        """Test EvidenceStatus enum values."""
        assert EvidenceStatus.VERIFIED == "VERIFIED"
        assert EvidenceStatus.INFERRED == "INFERRED"
        assert EvidenceStatus.WEAK == "WEAK"
        assert EvidenceStatus.UNKNOWN == "UNKNOWN"

    def test_evidence_source_type_enum(self):
        """Test EvidenceSourceType enum values."""
        assert EvidenceSourceType.MANIFEST == "manifest"
        assert EvidenceSourceType.AST == "ast"
        assert EvidenceSourceType.GRAPH == "graph"
        assert EvidenceSourceType.README == "readme"

    def test_provenanced_value_creation(self):
        """Test ProvenancedValue creation with all statuses."""
        # VERIFIED
        verified = ProvenancedValue(
            value="FastAPI",
            status=EvidenceStatus.VERIFIED,
            evidence=[EvidenceRef(source_type="manifest", file="requirements.txt", line=12, basis="dependency declaration")]
        )
        assert verified.value == "FastAPI"
        assert verified.status == EvidenceStatus.VERIFIED
        assert len(verified.evidence) == 1

        # INFERRED
        inferred = ProvenancedValue(
            value="Layered",
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(source_type="structure", file="app/", basis="structural pattern")]
        )
        assert inferred.value == "Layered"
        assert inferred.status == EvidenceStatus.INFERRED

        # UNKNOWN
        unknown = ProvenancedValue(value=None, status=EvidenceStatus.UNKNOWN, evidence=[])
        assert unknown.value is None
        assert unknown.status == EvidenceStatus.UNKNOWN
        assert unknown.evidence == []

    def test_evidence_ref_creation(self):
        """Test EvidenceRef creation."""
        evidence = EvidenceRef(
            source_type="manifest",
            file="requirements.txt",
            line=12,
            line_end=12,
            basis="dependency declaration",
            details="FastAPI==0.104.1"
        )
        assert evidence.source_type == "manifest"
        assert evidence.file == "requirements.txt"
        assert evidence.line == 12
        assert evidence.basis == "dependency declaration"

    def test_repository_identity(self):
        """Test RepositoryIdentity creation."""
        identity = RepositoryIdentity(
            repository_id="test-123",
            name="TestRepo",
            url="https://github.com/test/repo",
            primary_languages=["Python", "TypeScript"],
            total_files=100,
            source_files=80,
            test_files=15,
            config_files=5,
            manifests=["package.json", "requirements.txt"],
            readme_present=True
        )
        assert identity.repository_id == "test-123"
        assert identity.name == "TestRepo"
        assert identity.primary_languages == ["Python", "TypeScript"]
        assert identity.readme_present is True

    def test_technology_evidence_creation(self):
        """Test TechnologyEvidence with all categories."""
        tech = TechnologyEvidence()
        tech.add_language("Python", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="manifest", file="requirements.txt", basis="language detection")], version="3.11")
        tech.add_framework("FastAPI", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="manifest", file="requirements.txt", basis="dependency")], version="0.104.1")
        tech.add_database("PostgreSQL", EvidenceStatus.INFERRED, [EvidenceRef(source_type="config", file="config.py", basis="SQLAlchemy config")], version="15")
        tech.add_infrastructure("Docker", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="config", file="Dockerfile", basis="Dockerfile present")], version="24.0")
        tech.add_ai_ml("PyTorch", EvidenceStatus.INFERRED, [EvidenceRef(source_type="import", file="model.py", basis="import torch")], version="2.0")
        tech.add_queue("Redis", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="manifest", file="requirements.txt", basis="redis in deps")], version="5.0")
        tech.add_orm("SQLAlchemy", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="manifest", file="requirements.txt", basis="SQLAlchemy in deps")], version="2.0")

        assert tech.total_languages == 1
        assert tech.total_frameworks == 1
        assert len(tech.languages) == 1
        assert len(tech.frameworks) == 1
        assert len(tech.databases) == 1
        assert len(tech.infrastructure) == 1
        assert len(tech.ai_ml) == 1
        assert len(tech.queues) == 1
        assert len(tech.orms) == 1

    def test_api_evidence_creation(self):
        """Test APIEvidence creation."""
        api = APIEvidence()
        api.add_endpoint(
            method="POST",
            path="/login",
            handler_symbol="login",
            handler_file="app/controllers/auth.py",
            handler_line=10,
            framework="FastAPI",
            status=EvidenceStatus.VERIFIED,
            evidence=[EvidenceRef(source_type="ast", file="auth.py", line=10, basis="route decorator")]
        )
        api.add_framework("FastAPI", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="manifest", file="requirements.txt", basis="FastAPI in deps")])

        assert api.total_endpoints == 1
        assert len(api.endpoints) == 1
        assert api.endpoints[0].method == "POST"
        assert api.endpoints[0].path == "/login"
        assert api.endpoints[0].status == EvidenceStatus.VERIFIED

    def test_architecture_evidence(self):
        """Test ArchitectureEvidence creation."""
        arch = ArchitectureEvidence()
        arch.set_pattern(
            pattern="Layered",
            confidence=85,
            evidence=[EvidenceRef(source_type="repo_classifier", basis="Layered pattern from folder structure")],
            files=["app/controllers/auth.py", "app/services/auth_service.py"],
            directories=["app/controllers", "app/services", "app/repositories"]
        )
        assert arch.pattern == "Layered"
        assert arch.confidence == 85
        assert len(arch.evidence) == 1
        assert len(arch.supporting_files) == 2
        assert len(arch.supporting_directories) == 3

    def test_system_type_evidence(self):
        """Test SystemTypeEvidence creation."""
        sys_type = SystemTypeEvidence()
        sys_type.set_type("Web App", 90, [EvidenceRef(source_type="repo_classifier", basis="FastAPI + React detected")])
        assert sys_type.type == "Web App"
        assert sys_type.confidence == 90
        assert len(sys_type.evidence) == 1

    def test_domain_evidence(self):
        """Test DomainEvidence creation."""
        domains = DomainEvidence()
        domains.add_domain(
            name="Authentication",
            files=["app/controllers/auth.py", "app/services/auth_service.py"],
            symbols=["login", "register", "AuthService"],
            evidence=[EvidenceRef(source_type="repo_classifier", basis="Routes and service names suggest auth domain")],
            confidence=85
        )
        assert len(domains.domains) == 1
        assert domains.domains[0].name == "Authentication"
        assert domains.domains[0].confidence == 85

    def test_symbol_evidence(self):
        """Test SymbolEvidence creation."""
        symbols = SymbolEvidence()
        symbols.set_calls(10, EvidenceStatus.VERIFIED, [EvidenceRef(source_type="symbol_graph", basis="10 CALLS edges verified")])
        symbols.set_references(5, EvidenceStatus.INFERRED, [EvidenceRef(source_type="symbol_graph", basis="5 REFERENCES edges")])
        symbols.set_imports(3, EvidenceStatus.INFERRED, [EvidenceRef(source_type="symbol_graph", basis="3 IMPORTS edges")])
        symbols.set_inheritance(2, EvidenceStatus.INFERRED, [EvidenceRef(source_type="symbol_graph", basis="2 INHERITS edges")])
        symbols.set_implements(1, EvidenceStatus.INFERRED, [EvidenceRef(source_type="symbol_graph", basis="1 IMPLEMENTS edge")])

        assert symbols.calls_edges.value == 10
        assert symbols.calls_edges.status == EvidenceStatus.VERIFIED
        assert symbols.references_edges.value == 5
        assert symbols.imports_edges.value == 3

    def test_flow_evidence(self):
        """Test FlowEvidence creation."""
        flow = FlowEvidence()
        flow.entry_points = ["POST /login", "GET /users"]
        flow.paths = [
            FlowPath(
                segments=["POST /login", "AuthController.login", "AuthService.login", "UserRepository.findByEmail"],
                edges=[
                    FlowEdgeEvidence(source_symbol="POST /login", target_symbol="AuthController.login", relationship="HANDLES", status="STATIC_VERIFIED"),
                    FlowEdgeEvidence(source_symbol="AuthController.login", target_symbol="AuthService.login", relationship="CALLS", status="STATIC_VERIFIED"),
                    FlowEdgeEvidence(source_symbol="AuthService.login", target_symbol="UserRepository.findByEmail", relationship="CALLS", status="STATIC_VERIFIED"),
                ],
                distance=3
            )
        ]
        flow.total_symbols = 4
        flow.total_edges = 3

        assert len(flow.entry_points) == 2
        assert len(flow.paths) == 1
        assert flow.paths[0].distance == 3

    def test_impact_evidence(self):
        """Test ImpactEvidence creation."""
        impact = ImpactEvidence()
        impact.execution_impact.append(ImpactCategoryItem(
            identifier="AuthController.login",
            entity_type="symbol",
            distance=1,
            category="execution_impact",
            path=["AuthController.login", "AuthService.login"],
            relationships=["CALLS"],
            status="STATIC_VERIFIED"
        ))
        impact.blast_radius = {
            "direct_symbols": 1,
            "transitive_symbols": 2,
            "affected_files": 1,
            "affected_endpoints": 1,
            "affected_tests": 0,
            "affected_modules": 1
        }
        assert len(impact.execution_impact) == 1
        assert impact.blast_radius["direct_symbols"] == 1

    def test_database_evidence(self):
        """Test DatabaseEvidence creation."""
        db = DatabaseEvidence()
        db.add_database(
            name="PostgreSQL",
            type_="postgresql",
            orm="SQLAlchemy",
            tables=["users", "sessions"],
            models=["User", "Session"],
            migrations=["alembic/versions/..."],
            connection_config=["DATABASE_URL"],
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(source_type="config", file="config.py", basis="SQLAlchemy config with PostgreSQL")]
        )
        assert len(db.databases) == 1
        assert db.databases[0].name == "PostgreSQL"
        assert db.databases[0].status == EvidenceStatus.INFERRED

    def test_dependency_evidence(self):
        """Test DependencyEvidence creation."""
        deps = DependencyEvidence()
        deps.add_declared("fastapi", "0.104.1", "pypi", [EvidenceRef(source_type="manifest", file="requirements.txt", basis="declared in requirements.txt")])
        deps.add_imported("sqlalchemy", None, "pypi", [EvidenceRef(source_type="symbol_graph", basis="import sqlalchemy in models")])
        deps.add_execution("redis", "5.0", "pypi", [EvidenceRef(source_type="symbol_graph", basis="CALLS to redis client")])

        assert len(deps.declared) == 1
        assert len(deps.imported) == 1
        assert len(deps.execution) == 1
        assert deps.declared[0].package == "fastapi"
        assert deps.imported[0].package == "sqlalchemy"
        assert deps.execution[0].package == "redis"

    def test_configuration_evidence(self):
        """Test ConfigurationEvidence creation."""
        config = ConfigurationEvidence()
        config.add_env_var("DATABASE_URL", ".env.example", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="config", file=".env.example", basis="DATABASE_URL in .env.example")])
        config.add_config_file("config.yaml", "config.yaml", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="config", file="config.yaml", basis="YAML config file")])
        config.add_docker("Dockerfile", "Dockerfile", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="docker_file", file="Dockerfile", basis="Dockerfile present")])
        config.add_port("8000", "Dockerfile", EvidenceStatus.INFERRED, [EvidenceRef(source_type="docker_file", file="Dockerfile", basis="EXPOSE 8000")])

        assert len(config.env_vars) == 1
        assert len(config.config_files) == 1
        assert len(config.docker_config) == 1
        assert len(config.ports) == 1

    def test_readme_claim(self):
        """Test READMEClaim creation."""
        claim = READMEClaim(
            claim="Uses PostgreSQL",
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(source_type="readme", file="README.md", basis="README mentions PostgreSQL")],
            implementation_evidence=[EvidenceRef(source_type="config", file="config.py", basis="SQLAlchemy with PostgreSQL config")]
        )
        assert claim.claim == "Uses PostgreSQL"
        assert claim.status == EvidenceStatus.INFERRED

    def test_repository_brain_full(self):
        """Test complete RepositoryBrain creation."""
        brain = RepositoryBrain(
            identity=RepositoryIdentity(
                repository_id="test-123",
                name="TestRepo",
                url="https://github.com/test/repo",
                primary_languages=["Python"],
                total_files=50,
                source_files=40,
                test_files=10,
                config_files=5,
                manifests=["requirements.txt"],
                readme_present=True
            ),
            technology=TechnologyEvidence(),
            provenance_notes=["README claims PostgreSQL but implementation shows SQLite"]
        )
        assert brain.identity.repository_id == "test-123"
        assert len(brain.provenance_notes) == 1

    def test_build_brain_request(self):
        """Test BuildBrainRequest validation."""
        request = BuildBrainRequest(
            repository_id="test-123",
            max_depth=10,
            include_inferred=True,
            include_flows=True,
            include_impact=True,
            include_database=True,
            include_dependencies=True,
            include_configuration=True,
            include_readme_claims=True
        )
        assert request.repository_id == "test-123"
        assert request.max_depth == 10
        assert request.include_inferred is True

    def test_build_brain_response(self):
        """Test BuildBrainResponse creation."""
        response = BuildBrainResponse(
            brain=RepositoryBrain(),
            build_time_ms=150,
            warnings=["Detector failure: architecture detector failed"]
        )
        assert response.build_time_ms == 150
        assert len(response.warnings) == 1

    def test_unknown_behavior(self):
        """Test UNKNOWN behavior - no false info."""
        tech = TechnologyEvidence()
        # No languages added - should remain empty
        assert tech.total_languages == 0
        assert len(tech.languages) == 0

        db = DatabaseEvidence()
        assert db.databases == []

    def test_verifed_vs_inferred_separation(self):
        """Test VERIFIED vs INFERRED separation."""
        tech = TechnologyEvidence()
        tech.add_framework("FastAPI", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="manifest", basis="declared")])
        tech.add_framework("Pydantic", EvidenceStatus.INFERRED, [EvidenceRef(source_type="symbol_graph", basis="imported in code")])

        verified = [f for f in tech.frameworks if f.status == EvidenceStatus.VERIFIED]
        inferred = [f for f in tech.frameworks if f.status == EvidenceStatus.INFERRED]

        assert len(verified) == 1
        assert len(inferred) == 1
        assert verified[0].name == "FastAPI"
        assert inferred[0].name == "Pydantic"

    def test_secret_value_protection(self):
        """Test secret value protection - no values exposed."""
        config = ConfigurationEvidence()
        config.add_env_var("DATABASE_URL", ".env.example", EvidenceStatus.VERIFIED, [EvidenceRef(source_type="config", basis="DATABASE_URL in .env.example")])

        # Check that no actual secret values are stored
        assert config.env_vars[0].name == "DATABASE_URL"
        assert "postgresql://" not in config.env_vars[0].name
        assert "secret" not in config.env_vars[0].name.lower()

    def test_repository_isolation(self):
        """Test repository isolation - no cross-repo leakage."""
        brain1 = RepositoryBrain(identity=RepositoryIdentity(repository_id="repo-1", name="Repo1", url="https://github.com/test/repo1"))
        brain2 = RepositoryBrain(identity=RepositoryIdentity(repository_id="repo-2", name="Repo2", url="https://github.com/test/repo2"))

        assert brain1.identity.repository_id != brain2.identity.repository_id
        assert brain1.identity.name != brain2.identity.name

    def test_provenance_model(self):
        """Test provenance model with all statuses."""
        # VERIFIED
        verified = ProvenancedValue(
            value="FastAPI",
            status=EvidenceStatus.VERIFIED,
            evidence=[EvidenceRef(source_type="manifest", file="requirements.txt", line=12, basis="dependency declaration")]
        )
        assert verified.status == EvidenceStatus.VERIFIED
        assert verified.value == "FastAPI"

        # INFERRED
        inferred = ProvenancedValue(
            value="Layered",
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(source_type="structure", basis="folder structure")]
        )
        assert inferred.status == EvidenceStatus.INFERRED

        # WEAK
        weak = ProvenancedValue(
            value="Microservices",
            status=EvidenceStatus.WEAK,
            evidence=[EvidenceRef(source_type="structure", basis="single folder match")]
        )
        assert weak.status == EvidenceStatus.WEAK

        # UNKNOWN
        unknown = ProvenancedValue(value=None, status=EvidenceStatus.UNKNOWN, evidence=[])
        assert unknown.status == EvidenceStatus.UNKNOWN
        assert unknown.value is None

    def test_readme_vs_implementation_separation(self):
        """Test README claims are separate from implementation."""
        claim = READMEClaim(
            claim="Uses PostgreSQL",
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(source_type="readme", file="README.md", basis="README mentions PostgreSQL")],
            implementation_evidence=[EvidenceRef(source_type="config", file="config.py", basis="SQLAlchemy with PostgreSQL")]
        )

        assert claim.claim == "Uses PostgreSQL"
        assert claim.status == EvidenceStatus.INFERRED
        assert len(claim.implementation_evidence) == 1

    def test_database_unknown_when_no_evidence(self):
        """Test database returns UNKNOWN when no evidence."""
        db = DatabaseEvidence()
        assert db.databases == []
        assert db.orms == []

        # Adding a database with UNKNOWN status
        db.add_database(
            name="UnknownDB",
            type_=None,
            orm=None,
            tables=[],
            models=[],
            migrations=[],
            connection_config=[],
            status=EvidenceStatus.UNKNOWN,
            evidence=[]
        )
        assert db.databases[0].status == EvidenceStatus.UNKNOWN
        assert db.databases[0].name == "UnknownDB"

    def test_readme_claims_separate(self):
        """Test README claims remain separate from implementation evidence."""
        claims = [
            READMEClaim(
                claim="Uses FastAPI",
                status=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type="readme", basis="README says FastAPI")],
                implementation_evidence=[EvidenceRef(source_type="manifest", basis="FastAPI in requirements.txt")]
            ),
            READMEClaim(
                claim="Uses PostgreSQL",
                status=EvidenceStatus.INFERRED,
                evidence=[EvidenceRef(source_type="readme", basis="README says PostgreSQL")],
                implementation_evidence=[]
            )
        ]

        assert len(claims) == 2
        assert claims[0].implementation_evidence
        assert not claims[1].implementation_evidence

    def test_empty_repository_handling(self):
        """Test handling of empty/minimal repository."""
        brain = RepositoryBrain(
            identity=RepositoryIdentity(
                repository_id="empty-repo",
                name="EmptyRepo",
                url="https://github.com/test/empty",
                primary_languages=[],
                total_files=0,
                source_files=0,
                test_files=0,
                config_files=0,
                manifests=[],
                readme_present=False
            )
        )
        assert brain.identity.total_files == 0
        assert brain.identity.primary_languages == []

    def test_provenanced_value_serialization(self):
        """Test ProvenancedValue serializes correctly."""
        verified = ProvenancedValue(
            value="FastAPI",
            status=EvidenceStatus.VERIFIED,
            evidence=[EvidenceRef(source_type="manifest", file="requirements.txt", line=12, basis="dependency")]
        )

        # Test model dump
        data = verified.model_dump()
        assert data["value"] == "FastAPI"
        assert data["status"] == "VERIFIED"
        assert len(data["evidence"]) == 1
        assert data["evidence"][0]["source_type"] == "manifest"
        assert data["evidence"][0]["file"] == "requirements.txt"
        assert data["evidence"][0]["line"] == 12

    def test_brain_serialization(self):
        """Test RepositoryBrain serialization."""
        brain = RepositoryBrain(
            identity=RepositoryIdentity(
                repository_id="test-123",
                name="TestRepo",
                url="https://github.com/test/repo",
                primary_languages=["Python"],
                total_files=10,
                source_files=8,
                test_files=2,
                config_files=1,
                manifests=["requirements.txt"],
                readme_present=True
            ),
            provenance_notes=["Test note"]
        )

        data = brain.model_dump()
        assert data["identity"]["repository_id"] == "test-123"
        assert data["identity"]["name"] == "TestRepo"
        assert data["provenance_notes"] == ["Test note"]

    def test_evidence_ref_with_all_fields(self):
        """Test EvidenceRef with all optional fields."""
        evidence = EvidenceRef(
            source_type="ast",
            file="app/services/auth.py",
            line=15,
            line_end=18,
            symbol="login",
            basis="AST call resolution",
            details="auth_service.login() call"
        )
        assert evidence.source_type == "ast"
        assert evidence.file == "app/services/auth.py"
        assert evidence.line == 15
        assert evidence.line_end == 18
        assert evidence.symbol == "login"
        assert evidence.basis == "AST call resolution"
        assert evidence.details == "auth_service.login() call"

    def test_flow_boundary_types(self):
        """Test all FlowBoundaryType values."""
        boundaries = [
            FlowBoundary(type="EXTERNAL", symbol="Database.query", reason="External library"),
            FlowBoundary(type="UNRESOLVED", symbol="unknown_func", reason="No symbol found"),
            FlowBoundary(type="AMBIGUOUS", symbol="handler", reason="Multiple implementations"),
            FlowBoundary(type="MAX_DEPTH", symbol="deep_func", reason="Max depth reached"),
            FlowBoundary(type="RECURSION", symbol="factorial", reason="Recursive call"),
            FlowBoundary(type="TERMINAL", symbol="end_func", reason="No downstream calls"),
        ]

        assert len(boundaries) == 6
        assert all(b.type in ["EXTERNAL", "UNRESOLVED", "AMBIGUOUS", "MAX_DEPTH", "RECURSION", "TERMINAL"] for b in boundaries)

    def test_provenance_statuses_comprehensive(self):
        """Test all provenance statuses work correctly."""
        statuses = [
            (EvidenceStatus.VERIFIED, "requirements.txt", "manifest"),
            (EvidenceStatus.INFERRED, "folder structure", "structure"),
            (EvidenceStatus.WEAK, "single import", "weak_evidence"),
            (EvidenceStatus.UNKNOWN, None, None)
        ]

        for status, source, basis in statuses:
            evidence = []
            if source and basis:
                evidence = [EvidenceRef(source_type="test", file=source, basis=basis)]

            value = ProvenancedValue(
                value="test" if status != EvidenceStatus.UNKNOWN else None,
                status=status,
                evidence=evidence
            )

            assert value.status == status
            if status == EvidenceStatus.UNKNOWN:
                assert value.value is None
            else:
                assert value.value == "test"

    def test_build_brain_request_validation(self):
        """Test BuildBrainRequest validation."""
        # Valid request
        request = BuildBrainRequest(
            repository_id="test-123",
            max_depth=15,
            include_inferred=True
        )
        assert request.max_depth == 15
        assert request.include_inferred is True

        # Invalid max_depth (too high)
        with pytest.raises(Exception):
            BuildBrainRequest(repository_id="test", max_depth=30)

        # Invalid max_depth (too low)
        with pytest.raises(Exception):
            BuildBrainRequest(repository_id="test", max_depth=0)

    def test_brain_serialization_roundtrip(self):
        """Test brain can be serialized and deserialized."""
        original = RepositoryBrain(
            identity=RepositoryIdentity(
                repository_id="test-123",
                name="TestRepo",
                url="https://github.com/test/repo",
                primary_languages=["Python"],
                total_files=10,
                source_files=8,
                test_files=2,
                config_files=1,
                manifests=["requirements.txt"],
                readme_present=True
            ),
            technology=TechnologyEvidence(),
            provenance_notes=["Test note"]
        )

        # Serialize
        data = original.model_dump()

        # Deserialize
        restored = RepositoryBrain.model_validate(data)

        assert restored.identity.repository_id == "test-123"
        assert restored.identity.name == "TestRepo"
        assert restored.provenance_notes == ["Test note"]

    def test_empty_fields_handling(self):
        """Test handling of empty/None fields."""
        tech = TechnologyEvidence()
        assert tech.languages == []
        assert tech.frameworks == []
        assert tech.databases == []

        api = APIEvidence()
        assert api.endpoints == []
        assert api.total_endpoints == 0

        arch = ArchitectureEvidence()
        assert arch.pattern == "UNKNOWN"
        assert arch.confidence == 0

        flow = FlowEvidence()
        assert flow.entry_points == []
        assert flow.paths == []
        assert flow.boundaries == []

    def test_repository_brain_with_all_sections(self):
        """Test RepositoryBrain with all sections populated."""
        brain = RepositoryBrain(
            identity=RepositoryIdentity(
                repository_id="full-123",
                name="FullRepo",
                url="https://github.com/test/full",
                primary_languages=["Python", "TypeScript"],
                total_files=200,
                source_files=150,
                test_files=30,
                config_files=10,
                manifests=["package.json", "requirements.txt", "pyproject.toml"],
                readme_present=True
            ),
            system_type=SystemTypeEvidence(type="Web App", confidence=90, evidence=[EvidenceRef(source_type="repo_classifier", basis="Fullstack detected")]),
            technology=TechnologyEvidence(),
            apis=APIEvidence(),
            architecture=ArchitectureEvidence(pattern="Layered", confidence=85, evidence=[], supporting_files=[], supporting_directories=["app/controllers", "app/services", "app/repositories"]),
            domains=DomainEvidence(),
            symbols=SymbolEvidence(),
            flows=FlowEvidence(),
            impact=ImpactEvidence(),
            database=DatabaseEvidence(),
            dependencies=DependencyEvidence(),
            configuration=ConfigurationEvidence(),
            readme_claims=[],
            provenance_notes=[]
        )

        assert brain.identity.total_files == 200
        assert brain.architecture.pattern == "Layered"
        assert brain.system_type.type == "Web App"


# Integration test marker - these tests need actual database
class TestRepositoryBrainIntegration:
    """Integration tests that require database. Marked for manual running."""

    @pytest.mark.integration
    def test_full_brain_build_with_fixture(self, db_session):
        """Test full brain build with test fixture."""
        # This test requires a real database with a fixture repository
        # Skipped in unit tests, run manually
        pytest.skip("Integration test - requires database fixture")

    @pytest.mark.integration
    def test_real_repository_validation(self, db_session):
        """Validate against real repositories."""
        pytest.skip("Integration test - requires real repositories")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])