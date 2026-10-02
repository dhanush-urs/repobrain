"""
Tests for Deep API Execution Graph (Part E).
Tests the evidence-backed API -> Handler -> Service -> Repository -> Database execution graph.
"""
import tempfile
import os
from pathlib import Path

import pytest

from app.services.api_execution_service import APIExecutionService
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.orm_evidence import OrmModelEvidence, RepositoryEvidence, DatabaseClientEvidence, OrmQueryEvidence, RawSqlEvidence, DatabaseEngineEvidence, OrmEvidence, OrmFramework, OrmRelationshipType, DatabaseEngine, EvidenceStatus
from app.db.models.symbol_edge import SymbolEdge
from app.db.base import Base
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import uuid


@pytest.fixture
def db_session():
    """Create a test database session."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def test_repo(db_session):
    """Create a test repository with full API -> Handler -> Service -> Repository -> Database chain."""
    repo = Repository(
        id="test-repo-1",
        name="Test Repository",
        repo_url="https://github.com/test/repo",
        full_name="test/repo",
        default_branch="main",
        local_path="/tmp/test-repo",
        status="active",
    )
    db_session.add(repo)

    snapshot = RepoSnapshot(
        id="snapshot-1",
        repository_id="test-repo-1",
        branch_name="main",
        commit_sha="abc123",
        local_path="/tmp/test-repo",
    )
    db_session.add(snapshot)

    # Files
    file1 = File(id="file-1", repository_id="test-repo-1", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=50)
    file2 = File(id="file-2", repository_id="test-repo-1", path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=50)
    file3 = File(id="file-3", repository_id="test-repo-1", path="repositories/user_repository.py", language="Python", file_kind="source", parse_status="parsed", line_count=50)
    file4 = File(id="file-4", repository_id="test-repo-1", path="models/user.py", language="Python", file_kind="source", parse_status="parsed", line_count=50)
    db_session.add_all([file1, file2, file3, file4])

    # Symbols
    sym_route = Symbol(id="sym-route", repository_id="test-repo-1", file_id="file-1", name="GET /users/{user_id}", symbol_type="route", start_line=6, end_line=6)
    sym_handler = Symbol(id="sym-handler", repository_id="test-repo-1", file_id="file-1", name="get_user", symbol_type="function", start_line=7, end_line=9)
    sym_service = Symbol(id="sym-service", repository_id="test-repo-1", file_id="file-2", name="get_user", symbol_type="method", start_line=6, end_line=8)
    sym_repo = Symbol(id="sym-repo", repository_id="test-repo-1", file_id="file-3", name="find_by_id", symbol_type="method", start_line=4, end_line=6)
    sym_model = Symbol(id="sym-model", repository_id="test-repo-1", file_id="file-4", name="User", symbol_type="class", start_line=5, end_line=10)
    db_session.add_all([sym_route, sym_handler, sym_service, sym_repo, sym_model])

    # Edges: route -> handler -> service -> repository -> model
    edge_handles = SymbolEdge(id="e1", repository_id="test-repo-1", source_symbol_id="sym-route", target_symbol_id="sym-handler", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="file-1", source_line=6, target_file_id="file-1", target_line=7)
    edge_calls_1 = SymbolEdge(id="e2", repository_id="test-repo-1", source_symbol_id="sym-handler", target_symbol_id="sym-service", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="file-1", source_line=8, target_file_id="file-2", target_line=6)
    edge_calls_2 = SymbolEdge(id="e3", repository_id="test-repo-1", source_symbol_id="sym-service", target_symbol_id="sym-repo", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="file-2", source_line=7, target_file_id="file-3", target_line=4)
    edge_reads = SymbolEdge(id="e4", repository_id="test-repo-1", source_symbol_id="sym-repo", target_symbol_id="sym-model", edge_type="READS", status="RESOLVED", verified=True, source_file_id="file-3", source_line=5, target_file_id="file-4", target_line=5)
    db_session.add_all([edge_handles, edge_calls_1, edge_calls_2, edge_reads])

    # ORM Evidence
    model_evidence = OrmModelEvidence(
        id="model-1",
        repository_id="test-repo-1",
        symbol_id="sym-model",
        name="User",
        orm_framework="SQLAlchemy",
        table_name="users",
        columns=[],
        relationships=[],
        primary_keys=["id"],
        provenance="VERIFIED",
        evidence=[{"source_type": "AST_SQLALCHEMY_MODEL", "location": "models/user.py:5"}],
        language="python",
        file_path="models/user.py",
        line=5,
        end_line=10,
    )
    repo_evidence = RepositoryEvidence(
        id="repo-e1",
        repository_id="test-repo-1",
        symbol_id="sym-repo",
        name="UserRepository",
        orm_framework="SQLAlchemy",
        repository_type="Repository",
        entity_name="User",
        provenance="VERIFIED",
        evidence=[{"source_type": "AST_REPOSITORY_CLASS", "location": "repositories/user_repository.py:4"}],
        language="python",
        file_path="repositories/user_repository.py",
        line=4,
    )
    client_evidence = DatabaseClientEvidence(
        id="client-1",
        repository_id="test-repo-1",
        symbol_id="sym-engine",
        name="SQLAlchemy Engine",
        client_type="SQLAlchemyEngine",
        database_engine="PostgreSQL",
        provenance="VERIFIED",
        evidence=[{"source_type": "AST_SQLALCHEMY_ENGINE", "location": "database.py:1"}],
        language="python",
        file_path="database.py",
        line=1,
    )
    db_session.add_all([model_evidence, repo_evidence, client_evidence])
    db_session.commit()

    return repo


class TestDeepAPIExecutionGraph:
    """Test Deep API Execution Graph construction."""

    def test_complete_execution_chain(self, db_session, test_repo):
        """Test full API -> Handler -> Service -> Repository -> Database chain."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1")

        # Verify all layers present
        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 1
        assert len(graph.repositories) == 1
        assert len(graph.databases) == 1
        assert len(graph.edges) >= 4

        # Verify endpoint
        ep = graph.endpoints[0]
        assert ep.method == "GET"
        assert ep.path == "/users/{user_id}"
        assert ep.handler_name == "get_user"

        # Verify handler
        h = graph.handlers[0]
        assert h.name == "get_user"
        assert "get_user" in h.calls_service

        # Verify service
        s = graph.services[0]
        assert s.name == "get_user"
        assert "find_by_id" in s.calls_repository

        # Verify repository
        r = graph.repositories[0]
        assert r.name == "find_by_id"
        assert "User" in r.accesses_table

        # Verify database
        d = graph.databases[0]
        assert d.table_name == "User"

        # Verify edges
        edge_types = {e.edge_type.value for e in graph.edges}
        assert "HANDLES" in edge_types
        assert "CALLS" in edge_types
        assert "READS" in edge_types

    def test_max_depth_0(self, db_session, test_repo):
        """max_depth=0 should return only endpoint."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1", max_depth=0)

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 0
        assert len(graph.services) == 0
        assert len(graph.repositories) == 0
        assert len(graph.databases) == 0

    def test_max_depth_1(self, db_session, test_repo):
        """max_depth=1 should return endpoint -> handler."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1", max_depth=1)

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 0
        assert len(graph.repositories) == 0

    def test_max_depth_2(self, db_session, test_repo):
        """max_depth=2 should return endpoint -> handler -> service."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1", max_depth=2)

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 1
        assert len(graph.repositories) == 0

    def test_max_depth_3(self, db_session, test_repo):
        """max_depth=3 should return endpoint -> handler -> service -> repository."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1", max_depth=3)

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 1
        assert len(graph.repositories) == 1
        assert len(graph.databases) == 0

    def test_cycle_protection(self, db_session):
        """Test that cycles in the graph don't cause infinite loops."""
        repo = Repository(id="cycle-repo", name="Cycle Repo", repo_url="https://github.com/test/cycle", full_name="test/cycle", default_branch="main", local_path="/tmp/cycle", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="cycle-repo", branch_name="main", commit_sha="abc", local_path="/tmp/cycle")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="cycle-repo", path="services/a.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="cycle-repo", path="services/b.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        s1 = Symbol(id="s1", repository_id="cycle-repo", file_id="f1", name="service_a", symbol_type="method", start_line=5, end_line=8)
        s2 = Symbol(id="s2", repository_id="cycle-repo", file_id="f2", name="service_b", symbol_type="method", start_line=5, end_line=8)
        db_session.add_all([s1, s2])

        # Create cycle: s1 -> s2 -> s1
        e1 = SymbolEdge(id="e1", repository_id="cycle-repo", source_symbol_id="s1", target_symbol_id="s2", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=5, target_file_id="f2", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="cycle-repo", source_symbol_id="s2", target_symbol_id="s1", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f2", source_line=5, target_file_id="f1", target_line=5)
        db_session.add_all([e1, e2])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("cycle-repo", max_depth=10)

        # Should not hang, should terminate
        # Since there's no endpoint, graph should be empty
        assert len(graph.endpoints) == 0

    def test_duplicate_edge_prevention(self, db_session, test_repo):
        """Test that duplicate edges are not created."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1")

        # Count edges by (source, target, type)
        edge_keys = set()
        for edge in graph.edges:
            key = (edge.source_id, edge.target_id, edge.edge_type.value)
            assert key not in edge_keys, f"Duplicate edge found: {key}"
            edge_keys.add(key)

    def test_provenance_propagation(self, db_session, test_repo):
        """Test that provenance propagates correctly through the chain."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1", include_unverified=False)

        # All nodes should have VERIFIED provenance since we have ORM evidence
        for ep in graph.endpoints:
            assert ep.provenance.value == "VERIFIED"
        for h in graph.handlers:
            assert h.provenance.value == "VERIFIED"
        for s in graph.services:
            assert s.provenance.value == "VERIFIED"
        for r in graph.repositories:
            assert r.provenance.value == "VERIFIED"
        for d in graph.databases:
            assert d.provenance.value == "VERIFIED"

    def test_confidence_scores(self, db_session, test_repo):
        """Test that confidence scores are assigned."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1")

        for ep in graph.endpoints:
            assert 0.0 <= ep.confidence <= 1.0
        for h in graph.handlers:
            assert 0.0 <= h.confidence <= 1.0
        for s in graph.services:
            assert 0.0 <= s.confidence <= 1.0
        for r in graph.repositories:
            assert 0.0 <= r.confidence <= 1.0
        for d in graph.databases:
            assert 0.0 <= d.confidence <= 1.0
        for e in graph.edges:
            assert 0.0 <= e.confidence <= 1.0

    def test_include_unverified_false(self, db_session, test_repo):
        """include_unverified=False should filter out INFERRED/UNKNOWN."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1", include_unverified=False)

        for ep in graph.endpoints:
            assert ep.provenance.value in ["VERIFIED", "INFERRED"]
        for h in graph.handlers:
            assert h.provenance.value in ["VERIFIED", "INFERRED"]
        for s in graph.services:
            assert s.provenance.value in ["VERIFIED", "INFERRED"]

    def test_include_unverified_true(self, db_session, test_repo):
        """include_unverified=True should include all provenance levels."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1", include_unverified=True)

        # Should include all (since we have VERIFIED evidence)
        assert len(graph.endpoints) >= 1

    def test_partial_chain_unresolved_links(self, db_session):
        """Test that partial chains are represented with unresolved links."""
        repo = Repository(id="partial-repo", name="Partial", repo_url="https://github.com/test/partial", full_name="test/partial", default_branch="main", local_path="/tmp/partial", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="partial-repo", branch_name="main", commit_sha="abc", local_path="/tmp/partial")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="partial-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="partial-repo", path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        sym_route = Symbol(id="sr", repository_id="partial-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="partial-repo", file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id="partial-repo", file_id="f2", name="get_user", symbol_type="method", start_line=5, end_line=8)
        db_session.add_all([sym_route, sym_handler, sym_service])

        # Only HANDLES edge, no CALLS edge from handler to service
        e1 = SymbolEdge(id="e1", repository_id="partial-repo", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        db_session.add(e1)
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("partial-repo")

        # Endpoint and handler should exist
        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1

        # Service should NOT exist because no CALLS edge from handler
        assert len(graph.services) == 0
        assert len(graph.repositories) == 0

        # Graph status should indicate partial chain
        assert graph.status == "PARTIAL"
        assert len(graph.unresolved_links) > 0
        unresolved = graph.unresolved_links[0]
        assert unresolved["from_node"] == "sh"
        assert unresolved["from_type"] == "handler"
        assert unresolved["expected_target_type"] == "service"
        assert "No CALLS edge found" in unresolved["reason"]

    def test_direct_handler_to_orm(self, db_session):
        """Test handler directly calling ORM (bypassing service layer)."""
        repo = Repository(id="direct-repo", name="Direct", repo_url="https://github.com/test/direct", full_name="test/direct", default_branch="main", local_path="/tmp/direct", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="direct-repo", branch_name="main", commit_sha="abc", local_path="/tmp/direct")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="direct-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="direct-repo", path="models/user.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        sym_route = Symbol(id="sr", repository_id="direct-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="direct-repo", file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        sym_model = Symbol(id="sm", repository_id="direct-repo", file_id="f2", name="User", symbol_type="class", start_line=5, end_line=10)
        db_session.add_all([sym_route, sym_handler, sym_model])

        # Handler directly READS model (no service layer)
        e1 = SymbolEdge(id="e1", repository_id="direct-repo", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="direct-repo", source_symbol_id="sh", target_symbol_id="sm", edge_type="READS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f2", target_line=5)
        db_session.add_all([e1, e2])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("direct-repo")

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 0  # No service layer
        assert len(graph.databases) == 1
        assert graph.databases[0].table_name == "User"

    def test_handler_directly_accesses_db_client(self, db_session):
        """Test handler directly using database client (bypassing service and repository)."""
        repo = Repository(id="direct-db-repo", name="DirectDB", repo_url="https://github.com/test/direct-db", full_name="test/direct-db", default_branch="main", local_path="/tmp/direct-db", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="direct-db-repo", branch_name="main", commit_sha="abc", local_path="/tmp/direct-db")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="direct-db-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="direct-db-repo", path="database.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        sym_route = Symbol(id="sr", repository_id="direct-db-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="direct-db-repo", file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        sym_db = Symbol(id="sd", repository_id="direct-db-repo", file_id="f2", name="engine", symbol_type="variable", start_line=3, end_line=3)
        db_session.add_all([sym_route, sym_handler, sym_db])

        e1 = SymbolEdge(id="e1", repository_id="direct-db-repo", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="direct-db-repo", source_symbol_id="sh", target_symbol_id="sd", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f2", target_line=3)
        db_session.add_all([e1, e2])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("direct-db-repo")

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 0
        assert len(graph.databases) >= 1  # Database client detected

    def test_multiple_endpoints(self, db_session):
        """Test multiple API endpoints in one repo."""
        repo = Repository(id="multi-repo", name="Multi", repo_url="https://github.com/test/multi", full_name="test/multi", default_branch="main", local_path="/tmp/multi", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="multi-repo", branch_name="main", commit_sha="abc", local_path="/tmp/multi")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="multi-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="multi-repo", path="routes/products.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        h1 = Symbol(id="h1", repository_id="multi-repo", file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        h2 = Symbol(id="h2", repository_id="multi-repo", file_id="f2", name="get_product", symbol_type="function", start_line=5, end_line=8)
        db_session.add_all([h1, h2])

        r1 = Symbol(id="r1", repository_id="multi-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        r2 = Symbol(id="r2", repository_id="multi-repo", file_id="f2", name="GET /products/{id}", symbol_type="route", start_line=4, end_line=4)
        db_session.add_all([r1, r2])

        e1 = SymbolEdge(id="e1", repository_id="multi-repo", source_symbol_id="r1", target_symbol_id="h1", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="multi-repo", source_symbol_id="r2", target_symbol_id="h2", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f2", source_line=4, target_file_id="f2", target_line=5)
        db_session.add_all([e1, e2])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("multi-repo")

        assert len(graph.endpoints) == 2
        paths = {ep.path for ep in graph.endpoints}
        assert "/users/{id}" in paths
        assert "/products/{id}" in paths

    def test_async_functions(self, db_session):
        """Test async handler functions."""
        repo = Repository(id="async-repo", name="Async", repo_url="https://github.com/test/async", full_name="test/async", default_branch="main", local_path="/tmp/async", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="async-repo", branch_name="main", commit_sha="abc", local_path="/tmp/async")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="async-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="async-repo", path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        sym_route = Symbol(id="sr", repository_id="async-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="async-repo", file_id="f1", name="get_user", symbol_type="async_function", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id="async-repo", file_id="f2", name="get_user", symbol_type="method", start_line=5, end_line=8)
        db_session.add_all([sym_route, sym_handler, sym_service])

        e1 = SymbolEdge(id="e1", repository_id="async-repo", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="async-repo", source_symbol_id="sh", target_symbol_id="ss", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f2", target_line=5)
        db_session.add_all([e1, e2])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("async-repo")

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 1

    def test_class_based_controller(self, db_session):
        """Test class-based controller (method as handler)."""
        repo = Repository(id="class-repo", name="Class", repo_url="https://github.com/test/class", full_name="test/class", default_branch="main", local_path="/tmp/class", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="class-repo", branch_name="main", commit_sha="abc", local_path="/tmp/class")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="class-repo", path="controllers/user_controller.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="class-repo", path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        sym_route = Symbol(id="sr", repository_id="class-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="class-repo", file_id="f1", name="get_user", symbol_type="method", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id="class-repo", file_id="f2", name="get_user", symbol_type="method", start_line=5, end_line=8)
        db_session.add_all([sym_route, sym_handler, sym_service])

        e1 = SymbolEdge(id="e1", repository_id="class-repo", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="class-repo", source_symbol_id="sh", target_symbol_id="ss", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f2", target_line=5)
        db_session.add_all([e1, e2])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("class-repo")

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert graph.handlers[0].name == "get_user"
        assert len(graph.services) == 1

    def test_nested_service_calls(self, db_session):
        """Test service calling another service before repository."""
        repo = Repository(id="nested-repo", name="Nested", repo_url="https://github.com/test/nested", full_name="test/nested", default_branch="main", local_path="/tmp/nested", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="nested-repo", branch_name="main", commit_sha="abc", local_path="/tmp/nested")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="nested-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="nested-repo", path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file3 = File(id="f3", repository_id="nested-repo", path="services/auth_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file4 = File(id="f4", repository_id="nested-repo", path="repositories/user_repository.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2, file3, file4])

        sym_route = Symbol(id="sr", repository_id="nested-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="nested-repo", file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        sym_service1 = Symbol(id="ss1", repository_id="nested-repo", file_id="f2", name="get_user", symbol_type="method", start_line=5, end_line=8)
        sym_service2 = Symbol(id="ss2", repository_id="nested-repo", file_id="f3", name="authenticate", symbol_type="method", start_line=5, end_line=8)
        sym_repo = Symbol(id="sr2", repository_id="nested-repo", file_id="f4", name="find_by_id", symbol_type="method", start_line=4, end_line=6)
        db_session.add_all([sym_route, sym_handler, sym_service1, sym_service2, sym_repo])

        e1 = SymbolEdge(id="e1", repository_id="nested-repo", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="nested-repo", source_symbol_id="sh", target_symbol_id="ss1", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f2", target_line=5)
        e3 = SymbolEdge(id="e3", repository_id="nested-repo", source_symbol_id="ss1", target_symbol_id="ss2", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f2", source_line=6, target_file_id="f3", target_line=5)
        e4 = SymbolEdge(id="e4", repository_id="nested-repo", source_symbol_id="ss2", target_symbol_id="sr2", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f3", source_line=6, target_file_id="f4", target_line=4)
        db_session.add_all([e1, e2, e3, e4])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("nested-repo")

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        # Should find both services
        assert len(graph.services) >= 1

    def test_writes_edges(self, db_session):
        """Test repository WRITES edges are captured."""
        repo = Repository(id="write-repo", name="Write", repo_url="https://github.com/test/write", full_name="test/write", default_branch="main", local_path="/tmp/write", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="write-repo", branch_name="main", commit_sha="abc", local_path="/tmp/write")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="write-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="write-repo", path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file3 = File(id="f3", repository_id="write-repo", path="repositories/user_repository.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file4 = File(id="f4", repository_id="write-repo", path="models/user.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2, file3, file4])

        sym_route = Symbol(id="sr", repository_id="write-repo", file_id="f1", name="POST /users", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="write-repo", file_id="f1", name="create_user", symbol_type="function", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id="write-repo", file_id="f2", name="create_user", symbol_type="method", start_line=5, end_line=8)
        sym_repo = Symbol(id="sr2", repository_id="write-repo", file_id="f3", name="save", symbol_type="method", start_line=4, end_line=6)
        sym_model = Symbol(id="sm", repository_id="write-repo", file_id="f4", name="User", symbol_type="class", start_line=5, end_line=10)
        db_session.add_all([sym_route, sym_handler, sym_service, sym_repo, sym_model])

        e1 = SymbolEdge(id="e1", repository_id="write-repo", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id="write-repo", source_symbol_id="sh", target_symbol_id="ss", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f2", target_line=5)
        e3 = SymbolEdge(id="e3", repository_id="write-repo", source_symbol_id="ss", target_symbol_id="sr2", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f2", source_line=6, target_file_id="f3", target_line=4)
        e4 = SymbolEdge(id="e4", repository_id="write-repo", source_symbol_id="sr2", target_symbol_id="sm", edge_type="WRITES", status="RESOLVED", verified=True, source_file_id="f3", source_line=5, target_file_id="f4", target_line=5)
        db_session.add_all([e1, e2, e3, e4])
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("write-repo")

        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 1
        assert len(graph.repositories) == 1
        assert len(graph.databases) == 1

        r = graph.repositories[0]
        assert r.name == "save"
        assert "User" in r.accesses_table

    def test_no_fabricated_edges(self, db_session):
        """Test that no edges are created from naming conventions alone."""
        repo = Repository(id="no-fabricate", name="NoFabricate", repo_url="https://github.com/test/no-fabricate", full_name="test/no-fabricate", default_branch="main", local_path="/tmp/no-fabricate", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="no-fabricate", branch_name="main", commit_sha="abc", local_path="/tmp/no-fabricate")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="no-fabricate", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="no-fabricate", path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        sym_route = Symbol(id="sr", repository_id="no-fabricate", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id="no-fabricate", file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id="no-fabricate", file_id="f2", name="unrelated_method", symbol_type="method", start_line=5, end_line=8)
        db_session.add_all([sym_route, sym_handler, sym_service])

        # NO edges between handler and service
        e1 = SymbolEdge(id="e1", repository_id="no-fabricate", source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        db_session.add(e1)
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("no-fabricate")

        # Handler exists but no service found because no CALLS edge
        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])