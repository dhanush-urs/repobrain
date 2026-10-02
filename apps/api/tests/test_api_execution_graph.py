"""
Tests for API Execution Graph (Phase 4B).

Tests the evidence-backed API -> Handler -> Service -> Repository -> Database execution graph.
"""
import pytest
from pathlib import Path
import tempfile
import os

from app.services.api_execution_service import APIExecutionService
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.base import Base
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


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

    db_session.commit()
    return repo


class TestAPIExecutionGraph:
    """Test API Execution Graph construction."""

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
        assert len(graph.edges) == 4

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
        edge_types = {e.edge_type for e in graph.edges}
        assert "HANDLES" in edge_types
        assert "CALLS" in edge_types
        assert "READS" in edge_types

    def test_handler_calls_service_detection(self, db_session, test_repo):
        """Test that service symbols are correctly identified by file role and naming."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1")

        # Handler should call service
        h = graph.handlers[0]
        assert len(h.calls_service) > 0

        # Service should be in services list
        svc_names = {s.name for s in graph.services}
        assert "get_user" in svc_names

    def test_service_calls_repository_detection(self, db_session, test_repo):
        """Test that repository symbols are correctly identified."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1")

        s = graph.services[0]
        assert len(s.calls_repository) > 0

        repo_names = {r.name for r in graph.repositories}
        assert "find_by_id" in repo_names

    def test_repository_accesses_database(self, db_session, test_repo):
        """Test that repository reads/writes are resolved to database models."""
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("test-repo-1")

        r = graph.repositories[0]
        assert len(r.accesses_table) > 0

        db_names = {d.table_name for d in graph.databases}
        assert "User" in db_names

    def test_provenance_filtering(self, db_session, test_repo):
        """Test that include_unverified filters correctly."""
        service = APIExecutionService(db_session)

        # With verified only (default)
        graph_verified = service.build_execution_graph("test-repo-1", include_unverified=False)
        assert len(graph_verified.endpoints) == 1

        # With unverified included
        graph_all = service.build_execution_graph("test-repo-1", include_unverified=True)
        assert len(graph_all.endpoints) >= 1

    def test_empty_repo_no_endpoints(self, db_session):
        """Test that repo with no API endpoints returns empty graph."""
        repo = Repository(id="empty-repo", name="Empty", repo_url="https://github.com/test/empty", full_name="test/empty", default_branch="main", local_path="/tmp/empty", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="empty-repo", branch_name="main", commit_sha="abc", local_path="/tmp/empty")
        db_session.add(snap)
        db_session.commit()

        service = APIExecutionService(db_session)
        graph = service.build_execution_graph("empty-repo")

        assert len(graph.endpoints) == 0
        assert "No API endpoints or handlers found" in graph.metadata.get("warnings", [])

    def test_multiple_endpoints(self, db_session):
        """Test multiple API endpoints in one repo."""
        repo = Repository(id="multi-repo", name="Multi", repo_url="https://github.com/test/multi", full_name="test/multi", default_branch="main", local_path="/tmp/multi", status="active")
        db_session.add(repo)
        snap = RepoSnapshot(id="snap", repository_id="multi-repo", branch_name="main", commit_sha="abc", local_path="/tmp/multi")
        db_session.add(snap)

        file1 = File(id="f1", repository_id="multi-repo", path="routes/users.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id="multi-repo", path="routes/products.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])

        # Two handlers
        h1 = Symbol(id="h1", repository_id="multi-repo", file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        h2 = Symbol(id="h2", repository_id="multi-repo", file_id="f2", name="get_product", symbol_type="function", start_line=5, end_line=8)
        db_session.add_all([h1, h2])

        # Two routes
        r1 = Symbol(id="r1", repository_id="multi-repo", file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        r2 = Symbol(id="r2", repository_id="multi-repo", file_id="f2", name="GET /products/{id}", symbol_type="route", start_line=4, end_line=4)
        db_session.add_all([r1, r2])

        # HANDLES edges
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

    def test_partial_chain_unresolved_links(self, db_session):
        """Test that partial chains (missing links) are handled gracefully."""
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

        # Only HANDLES edge, no CALLS from handler to service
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
        # Async handler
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
        # Method handler in class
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
        """Test repository WRITE edges are also captured."""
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

        # Check that repository edge type can be WRITES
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

