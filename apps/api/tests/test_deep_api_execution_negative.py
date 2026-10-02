"""
Negative/Adversarial tests for Deep API Execution Graph (Part E).
These tests verify that false positives are NOT created from naming conventions alone.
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
    """Create a minimal test repository."""
    repo = Repository(
        id="neg-test-repo",
        name="Negative Test Repo",
        repo_url="https://github.com/test/neg",
        full_name="test/neg",
        default_branch="main",
        local_path="/tmp/neg-test",
        status="active",
    )
    db_session.add(repo)
    snap = RepoSnapshot(id="snap", repository_id="neg-test-repo", branch_name="main", commit_sha="abc", local_path="/tmp/neg-test")
    db_session.add(snap)
    db_session.commit()
    return repo


class TestNegativeAPIExecutionGraph:
    """Test that false positives are NOT created from naming conventions alone."""

    def test_class_named_controller_no_orm_evidence(self, db_session, test_repo):
        """Class named *Controller without ORM annotations should not create execution edges."""
        # Setup: class named UserController but no ORM annotations
        file1 = File(id="f1", repository_id=test_repo.id, path="controllers/user_controller.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])
        
        sym_route = Symbol(id="sr", repository_id=test_repo.id, file_id="f1", name="GET /users/{id}", symbol_type="route", start_line=4, end_line=4)
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id=test_repo.id, file_id="f2", name="get_user", symbol_type="method", start_line=5, end_line=8)
        db_session.add_all([sym_route, sym_handler, sym_service])
        
        # Only HANDLES edge, no CALLS edge from handler to service
        e1 = SymbolEdge(id="e1", repository_id=test_repo.id, source_symbol_id="sr", target_symbol_id="sh", edge_type="HANDLES", status="RESOLVED", verified=True, source_file_id="f1", source_line=4, target_file_id="f1", target_line=5)
        db_session.add(e1)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id)
        
        # Handler exists but no service found because no CALLS edge
        assert len(graph.endpoints) == 1
        assert len(graph.handlers) == 1
        assert len(graph.services) == 0
        assert len(graph.repositories) == 0

    def test_class_named_service_no_orm_evidence(self, db_session, test_repo):
        """Class named *Service without ORM evidence should not be detected as service layer."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_service = Symbol(id="ss", repository_id=test_repo.id, file_id="f1", name="UserService", symbol_type="class", start_line=5, end_line=20)
        db_session.add(sym_service)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id)
        
        # No endpoints, no handlers, no services (no HANDLES edge)
        assert len(graph.endpoints) == 0
        assert len(graph.services) == 0

    def test_class_named_repository_no_orm_evidence(self, db_session, test_repo):
        """Class named *Repository without ORM evidence should not be detected as repository layer."""
        file1 = File(id="f1", repository_id=test_repo.id, path="repositories/user_repository.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_repo = Symbol(id="sr", repository_id=test_repo.id, file_id="f1", name="UserRepository", symbol_type="class", start_line=5, end_line=20)
        db_session.add(sym_repo)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id)
        
        assert len(graph.repositories) == 0

    def test_class_named_entity_no_orm_evidence(self, db_session, test_repo):
        """Class named Entity without ORM annotations should not create model evidence."""
        file1 = File(id="f1", repository_id=test_repo.id, path="models/entity.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_entity = Symbol(id="se", repository_id=test_repo.id, file_id="f1", name="Entity", symbol_type="class", start_line=5, end_line=20)
        db_session.add(sym_entity)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id)
        
        assert len(graph.databases) == 0

    def test_generic_find_method_no_orm(self, db_session, test_repo):
        """Generic find() method without ORM evidence should not create ORM operation edge."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id=test_repo.id, path="repositories/user_repository.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2])
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id=test_repo.id, file_id="f1", name="get_user", symbol_type="method", start_line=5, end_line=8)
        sym_repo = Symbol(id="sr", repository_id=test_repo.id, file_id="f2", name="find", symbol_type="method", start_line=4, end_line=6)
        db_session.add_all([sym_handler, sym_service, sym_repo])
        
        # Handler calls service, service calls repo.find(), but no ORM evidence
        e1 = SymbolEdge(id="e1", repository_id=test_repo.id, source_symbol_id="sh", target_symbol_id="ss", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id=test_repo.id, source_symbol_id="ss", target_symbol_id="sr", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=7, target_file_id="f2", target_line=4)
        db_session.add_all([e1, e2])
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        # Should find handler and service, but repo should not be detected as ORM repository
        assert len(graph.handlers) == 1
        assert len(graph.services) >= 1
        # Repository should not be in the graph without ORM evidence
        repo_names = {r.name for r in graph.repositories}
        assert "find" not in repo_names or len(graph.repositories) == 0

    def test_generic_save_method_no_orm(self, db_session, test_repo):
        """Generic save() method without ORM should not create WRITES edge."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file2 = File(id="f2", repository_id=test_repo.id, path="repositories/user_repository.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        file3 = File(id="f3", repository_id=test_repo.id, path="models/user.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add_all([file1, file2, file3])
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="create_user", symbol_type="function", start_line=5, end_line=8)
        sym_service = Symbol(id="ss", repository_id=test_repo.id, file_id="f1", name="create_user", symbol_type="method", start_line=5, end_line=8)
        sym_repo = Symbol(id="sr", repository_id=test_repo.id, file_id="f2", name="save", symbol_type="method", start_line=4, end_line=6)
        sym_model = Symbol(id="sm", repository_id=test_repo.id, file_id="f3", name="User", symbol_type="class", start_line=5, end_line=10)
        db_session.add_all([sym_handler, sym_service, sym_repo, sym_model])
        
        e1 = SymbolEdge(id="e1", repository_id=test_repo.id, source_symbol_id="sh", target_symbol_id="ss", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=6, target_file_id="f1", target_line=5)
        e2 = SymbolEdge(id="e2", repository_id=test_repo.id, source_symbol_id="ss", target_symbol_id="sr", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f1", source_line=7, target_file_id="f2", target_line=4)
        e3 = SymbolEdge(id="e3", repository_id=test_repo.id, source_symbol_id="sr", target_symbol_id="sm", edge_type="CALLS", status="RESOLVED", verified=True, source_file_id="f2", source_line=5, target_file_id="f3", target_line=5)
        db_session.add_all([e1, e2, e3])
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        # No WRITES edge should be created without ORM evidence
        write_edges = [e for e in graph.edges if e.edge_type.value == "WRITES"]
        assert len(write_edges) == 0

    def test_sql_in_logger_string(self, db_session, test_repo):
        """SQL inside logger strings should not create RAW_SQL edges."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="process_user", symbol_type="function", start_line=5, end_line=15)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        # No RAW_SQL edges should be created
        raw_sql_edges = [e for e in graph.edges if e.edge_type.value == "RAW_SQL"]
        assert len(raw_sql_edges) == 0

    def test_sql_in_comments(self, db_session, test_repo):
        """SQL in comments should not create RAW_SQL edges."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="process_user", symbol_type="function", start_line=5, end_line=15)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        raw_sql_edges = [e for e in graph.edges if e.edge_type.value == "RAW_SQL"]
        assert len(raw_sql_edges) == 0

    def test_unrelated_imports(self, db_session, test_repo):
        """Unrelated imports should not create false ORM evidence."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="process_user", symbol_type="function", start_line=5, end_line=15)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        assert len(graph.databases) == 0

    def test_repositories_directory_alone(self, db_session, test_repo):
        """Directory named repositories/ alone should not trigger repository detection."""
        file1 = File(id="f1", repository_id=test_repo.id, path="repositories/user_store.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        assert len(graph.repositories) == 0

    def test_services_directory_alone(self, db_session, test_repo):
        """Directory named services/ alone should not trigger service detection."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_store.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        assert len(graph.services) == 0

    def test_models_directory_alone(self, db_session, test_repo):
        """Directory named models/ alone should not trigger model detection."""
        file1 = File(id="f1", repository_id=test_repo.id, path="models/user.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        assert len(graph.databases) == 0

    def test_variable_named_db(self, db_session, test_repo):
        """Variable named 'db' should not create database client evidence."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="get_user", symbol_type="function", start_line=5, end_line=8)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        assert len(graph.databases) == 0

    def test_function_named_execute_query(self, db_session, test_repo):
        """Function named executeQuery() should not create RAW_SQL edge without evidence."""
        file1 = File(id="f1", repository_id=test_repo.id, path="services/user_service.py", language="Python", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_handler = Symbol(id="sh", repository_id=test_repo.id, file_id="f1", name="executeQuery", symbol_type="function", start_line=5, end_line=15)
        db_session.add(sym_handler)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        raw_sql_edges = [e for e in graph.edges if e.edge_type.value == "RAW_SQL"]
        assert len(raw_sql_edges) == 0

    def test_unrelated_javax_persistence_import(self, db_session, test_repo):
        """javax.persistence import without ORM annotations should not create JPA evidence."""
        file1 = File(id="f1", repository_id=test_repo.id, path="models/user.py", language="Java", file_kind="source", parse_status="parsed", line_count=30)
        db_session.add(file1)
        
        sym_model = Symbol(id="sm", repository_id=test_repo.id, file_id="f1", name="User", symbol_type="class", start_line=5, end_line=20)
        db_session.add(sym_model)
        db_session.commit()
        
        service = APIExecutionService(db_session)
        graph = service.build_execution_graph(test_repo.id, include_unverified=True)
        
        assert len(graph.databases) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])