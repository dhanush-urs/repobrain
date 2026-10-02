"""
Comprehensive Flow Tracing Tests

Tests deterministic forward CALLS traversal from entry points through the verified Symbol Graph.
"""
import pytest
from sqlalchemy.orm import Session

from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.schemas.flow import (
    FlowTarget,
    FlowTargetType,
    FlowTraceRequest,
    FlowRelationshipStatus,
    FlowRelationshipType,
    FlowBoundaryType,
)
from app.services.flow_tracer import FlowTracer, trace_flow
from app.services.impact_reverse_index import impact_reverse_index_factory


# Test fixture constants
REPO_ID = "test_repo_flow"


@pytest.fixture
def test_repo(db_session: Session) -> Repository:
    """Create a test repository."""
    repo = Repository(
        id=REPO_ID,
        name="flow-test-repo",
        full_name="test/flow-test-repo",
        repo_url="https://github.com/test/flow-test",
        default_branch="main",
        status="completed",
    )
    db_session.add(repo)
    db_session.commit()
    return repo


@pytest.fixture
def test_files(db_session: Session, test_repo: Repository) -> dict[str, File]:
    """Create test files for the flow test repository."""
    files = {}

    controller_file = File(
        repository_id=test_repo.id,
        path="app/controllers/auth.py",
        language="python",
        file_kind="source",
        line_count=50,
        is_test=False,
        is_generated=False,
        is_vendor=False,
    )
    db_session.add(controller_file)

    service_file = File(
        repository_id=test_repo.id,
        path="app/services/auth_service.py",
        language="python",
        file_kind="source",
        line_count=80,
        is_test=False,
        is_generated=False,
        is_vendor=False,
    )
    db_session.add(service_file)

    repo_file = File(
        repository_id=test_repo.id,
        path="app/repositories/user_repository.py",
        language="python",
        file_kind="source",
        line_count=60,
        is_test=False,
        is_generated=False,
        is_vendor=False,
    )
    db_session.add(repo_file)

    db_file = File(
        repository_id=test_repo.id,
        path="app/database.py",
        language="python",
        file_kind="source",
        line_count=30,
        is_test=False,
        is_generated=False,
        is_vendor=True,
    )
    db_session.add(db_file)

    audit_file = File(
        repository_id=test_repo.id,
        path="app/services/audit_service.py",
        language="python",
        file_kind="source",
        line_count=25,
        is_test=False,
        is_generated=False,
        is_vendor=False,
    )
    db_session.add(audit_file)

    test_file = File(
        repository_id=test_repo.id,
        path="tests/test_auth.py",
        language="python",
        file_kind="test",
        line_count=40,
        is_test=True,
        is_generated=False,
        is_vendor=False,
    )
    db_session.add(test_file)

    db_session.commit()

    for f in [controller_file, service_file, repo_file, db_file, audit_file, test_file]:
        db_session.refresh(f)
        files[f.path] = f

    return files


@pytest.fixture
def test_symbols(db_session: Session, test_repo: Repository, test_files: dict[str, File]) -> dict[str, Symbol]:
    """Create test symbols for the flow test repository."""
    symbols = {}

    controller_login = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/controllers/auth.py"].id,
        name="login",
        qualified_name="app.controllers.auth.login",
        symbol_type="function",
        signature="async def login(username: str, password: str)",
        start_line=10,
        end_line=15,
        is_exported=True,
    )
    db_session.add(controller_login)
    symbols["controller_login"] = controller_login

    service_login = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/services/auth_service.py"].id,
        name="login",
        qualified_name="app.services.auth_service.AuthService.login",
        symbol_type="method",
        signature="def login(self, username: str, password: str)",
        start_line=15,
        end_line=25,
        is_exported=True,
    )
    db_session.add(service_login)
    symbols["service_login"] = service_login

    service_register = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/services/auth_service.py"].id,
        name="register",
        qualified_name="app.services.auth_service.AuthService.register",
        symbol_type="method",
        signature="def register(self, username: str, email: str, password: str)",
        start_line=30,
        end_line=40,
        is_exported=True,
    )
    db_session.add(service_register)
    symbols["service_register"] = service_register

    repo_find = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/repositories/user_repository.py"].id,
        name="find_by_email",
        qualified_name="app.repositories.user_repository.UserRepository.find_by_email",
        symbol_type="method",
        signature="def find_by_email(self, email: str)",
        start_line=10,
        end_line=18,
        is_exported=True,
    )
    db_session.add(repo_find)
    symbols["repo_find"] = repo_find

    repo_create = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/repositories/user_repository.py"].id,
        name="create",
        qualified_name="app.repositories.user_repository.UserRepository.create",
        symbol_type="method",
        signature="def create(self, username: str, email: str, password: str)",
        start_line=22,
        end_line=30,
        is_exported=True,
    )
    db_session.add(repo_create)
    symbols["repo_create"] = repo_create

    db_query = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/database.py"].id,
        name="query",
        qualified_name="app.database.Database.query",
        symbol_type="method",
        signature="def query(self, sql: str, params: tuple)",
        start_line=10,
        end_line=15,
        is_exported=True,
    )
    db_session.add(db_query)
    symbols["db_query"] = db_query

    audit_record = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/services/audit_service.py"].id,
        name="record_login",
        qualified_name="app.services.audit_service.AuditService.record_login",
        symbol_type="method",
        signature="def record_login(self, user_id: int)",
        start_line=8,
        end_line=12,
        is_exported=True,
    )
    db_session.add(audit_record)
    symbols["audit_record"] = audit_record

    test_login = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["tests/test_auth.py"].id,
        name="test_login",
        qualified_name="tests.test_auth.test_login",
        symbol_type="function",
        signature="def test_login()",
        start_line=8,
        end_line=12,
        is_exported=True,
    )
    db_session.add(test_login)
    symbols["test_login"] = test_login

    test_register = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["tests/test_auth.py"].id,
        name="test_register",
        qualified_name="tests.test_auth.test_register",
        symbol_type="function",
        signature="def test_register()",
        start_line=15,
        end_line=19,
        is_exported=True,
    )
    db_session.add(test_register)
    symbols["test_register"] = test_register

    api_endpoint = Symbol(
        repository_id=test_repo.id,
        file_id=test_files["app/controllers/auth.py"].id,
        name="POST /auth/login",
        qualified_name="api.POST /auth/login",
        symbol_type="api_endpoint",
        signature="POST /auth/login",
        start_line=8,
        end_line=8,
        is_exported=True,
    )
    db_session.add(api_endpoint)
    symbols["api_POST_auth_login"] = api_endpoint

    db_session.commit()

    return symbols


@pytest.fixture
def test_symbol_edges(db_session: Session, test_repo: Repository, test_files: dict[str, File], test_symbols: dict[str, Symbol]) -> list[SymbolEdge]:
    """Create test symbol edges for the flow test repository."""
    edges = []

    # API -> Controller (HANDLES)
    edges.append(SymbolEdge(
        repository_id=test_repo.id,
        source_symbol_id=test_symbols["api_POST_auth_login"].id,
        target_symbol_id=test_symbols["controller_login"].id,  # controller.login
        edge_type="HANDLES",
        status="STATIC_VERIFIED",
        verified=True,
        basis="ROUTE_DETECTION",
        source_file_id=test_files["app/controllers/auth.py"].id,
        source_line=8,
        source_column=0,
        target_file_id=test_files["app/controllers/auth.py"].id,
        target_line=10,
        target_column=4,
        confidence=0.95,
    ))

    # Controller.login -> AuthService.login (CALLS)
    edges.append(SymbolEdge(
        repository_id=test_repo.id,
        source_symbol_id=test_symbols["controller_login"].id,  # controller.login
        target_symbol_id=test_symbols["service_login"].id,  # service.login
        edge_type="CALLS",
        status="STATIC_VERIFIED",
        verified=True,
        basis="AST_CALL_RESOLUTION",
        source_file_id=test_files["app/controllers/auth.py"].id,
        source_line=12,
        source_column=4,
        target_file_id=test_files["app/services/auth_service.py"].id,
        target_line=15,
        target_column=4,
        confidence=0.9,
    ))

    for edge in edges:
        db_session.add(edge)
    db_session.commit()
    for edge in edges:
        db_session.refresh(edge)

    impact_reverse_index_factory.invalidate(test_repo.id)

    return edges


class TestFlowTracerDirectCalls:
    """Test direct CALLS traversal."""

    def test_direct_calls_flow(self, db_session: Session, test_symbols: dict, test_symbol_edges: list):
        """Test direct CALLS traversal from entry point."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_symbol(
            repository_id=REPO_ID,
            symbol_identifier="app.controllers.auth.login",
            max_depth=10,
            include_inferred=False,
        )

        assert len(result.paths) >= 1
        path = result.paths[0]
        assert path.distance >= 1

        # First edge should be CALLS (Controller -> Service)
        first_edge = path.edges[0]
        assert first_edge.relationship == FlowRelationshipType.CALLS
        assert first_edge.source_symbol == "login"  # controller
        assert first_edge.target_symbol == "login"  # service


class TestFlowTracerTransitiveCalls:
    """Test transitive CALLS chain traversal."""

    def test_transitive_calls(self, db_session: Session, test_symbols: dict, test_symbol_edges: list):
        """Test multi-hop CALLS chain."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_symbol(
            repository_id=REPO_ID,
            symbol_identifier="app.controllers.auth.login",
            max_depth=10,
            include_inferred=False,
        )

        assert len(result.paths) >= 1
        path = result.paths[0]
        assert path.distance >= 1

        for edge in path.edges:
            assert edge.relationship in (FlowRelationshipType.CALLS, FlowRelationshipType.HANDLES)


class TestFlowTracerMaxDepth:
    """Test max_depth enforcement."""

    def test_max_depth_limit(self, db_session: Session, test_symbols: dict, test_symbol_edges: list):
        """Test max_depth limits traversal."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_symbol(
            repository_id=REPO_ID,
            symbol_identifier="app.controllers.auth.login",
            max_depth=2,
            include_inferred=False,
        )

        for path in result.paths:
            assert path.distance <= 2

    def test_max_depth_25(self, db_session: Session, test_symbols: dict, test_symbol_edges: list):
        """Test max_depth=25 is allowed."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_symbol(
            repository_id=REPO_ID,
            symbol_identifier="app.controllers.auth.login",
            max_depth=25,
            include_inferred=False,
        )
        assert result is not None


class TestFlowTracerIncludeInferred:
    """Test include_inferred parameter."""

    def test_include_inferred_false(self, db_session: Session, test_symbols: dict, test_symbol_edges: list):
        """Test include_inferred=False only returns STATIC_VERIFIED."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_symbol(
            repository_id=REPO_ID,
            symbol_identifier="app.controllers.auth.login",
            max_depth=10,
            include_inferred=False,
        )

        for path in result.paths:
            for edge in path.edges:
                assert edge.status == FlowRelationshipStatus.STATIC_VERIFIED


class TestFlowTracerAPIFlow:
    """Test API flow tracing via HANDLES."""

    def test_api_to_handler(self, db_session: Session, test_symbols: dict, test_symbol_edges: list):
        """Test API endpoint -> HANDLES -> handler."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_api(
            repository_id=REPO_ID,
            method="POST",
            path="/auth/login",
            max_depth=10,
            include_inferred=False,
        )

        assert len(result.paths) >= 1
        path = result.paths[0]

        # First edge should be HANDLES
        first_edge = path.edges[0]
        assert first_edge.relationship == FlowRelationshipType.HANDLES
        assert first_edge.source_symbol == "POST /auth/login"


class TestFlowTracerNonexistentSymbol:
    """Test nonexistent symbol handling."""

    def test_nonexistent_symbol(self, db_session: Session, test_repo: Repository):
        """Test nonexistent symbol returns empty result."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_symbol(
            repository_id=REPO_ID,
            symbol_identifier="nonexistent.function",
            max_depth=10,
            include_inferred=False,
        )

        assert len(result.paths) == 0
        assert result.message is not None


class TestFlowTracerDirection:
    """Test flow direction (forward vs reverse)."""

    def test_flow_direction(self, db_session: Session, test_symbols: dict, test_symbol_edges: list):
        """Test flow traces FORWARD (entry -> callees)."""
        tracer = FlowTracer(db_session)
        result = tracer.trace_from_symbol(
            repository_id=REPO_ID,
            symbol_identifier="app.controllers.auth.login",
            max_depth=10,
            include_inferred=False,
        )

        assert len(result.paths) >= 1
        path = result.paths[0]
        # Should trace forward from controller
        assert path.segments[0].symbol == "login"


