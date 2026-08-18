"""Integration tests for Knowledge Storage implementation.

Tests:
- Index repository and verify DB contents
- Restart application and load intelligence
- Verify equality between original and loaded data
- Delete repository and verify cleanup
- Test versioning
- Test rollback on error
- Test cache invalidation
"""
import pytest
from datetime import datetime
from pathlib import Path
import tempfile
import shutil

from sqlalchemy import create_engine, and_
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models.intelligence_symbol_node import IntelligenceSymbolNode
from app.db.models.intelligence_symbol_edge import IntelligenceSymbolEdge
from app.db.models.intelligence_workflow import IntelligenceWorkflow
from app.db.models.intelligence_workflow_step import IntelligenceWorkflowStep
from app.db.models.intelligence_brain_summary import IntelligenceBrainSummary
from app.db.models.intelligence_version import IntelligenceVersion
from app.storage.knowledge_storage import KnowledgeStorage, StorageMetadata

from app.graph.symbol_graph import SymbolGraph, SymbolNode, Edge, SymbolType, Visibility, EdgeType
from app.brain.repository_brain import (
    RepositoryBrain, RepositorySummary, ArchitectureSummary, APISummary,
    DatabaseSummary, WorkflowSummary, DomainSummary, SecuritySummary, DeploymentSummary
)
from app.workflow.workflow_extractor import Workflow, WorkflowStep, WorkflowType


@pytest.fixture
def test_db():
    """Create a test database."""
    # Use in-memory SQLite for testing
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    
    session = TestingSessionLocal()
    
    yield session
    
    session.close()


@pytest.fixture
def sample_symbol_graph():
    """Create a sample symbol graph for testing."""
    graph = SymbolGraph("test-repo-123")
    
    # Add some nodes
    node1 = SymbolNode(
        id="test-repo-123:function:main",
        repository_id="test-repo-123",
        name="main",
        qualified_name="main",
        type=SymbolType.FUNCTION,
        language="Python",
        file_path="app/main.py",
        line_start=10,
        line_end=20,
        signature="def main():",
        documentation="Main entry point",
        visibility=Visibility.PUBLIC,
        annotations=["@app.route"],
        framework="Flask",
        metadata={"key": "value"},
    )
    graph.add_node(node1)
    
    node2 = SymbolNode(
        id="test-repo-123:function:helper",
        repository_id="test-repo-123",
        name="helper",
        qualified_name="helper",
        type=SymbolType.FUNCTION,
        language="Python",
        file_path="app/utils.py",
        line_start=5,
        line_end=15,
        signature="def helper():",
        documentation="Helper function",
        visibility=Visibility.PUBLIC,
    )
    graph.add_node(node2)
    
    # Add an edge
    edge = Edge(
        repository_id="test-repo-123",
        source_id="test-repo-123:function:main",
        target_id="test-repo-123:function:helper",
        edge_type=EdgeType.CALLS,
        confidence=0.9,
    )
    graph.add_edge(edge)
    
    return graph


@pytest.fixture
def sample_repository_brain():
    """Create a sample repository brain for testing."""
    return RepositoryBrain(
        repository_id="test-repo-123",
        repository_summary=RepositorySummary(
            repository_id="test-repo-123",
            name="Test Repo",
            description="Test repository",
            primary_language="Python",
            technologies=["Flask", "SQLAlchemy"],
            total_files=10,
            total_symbols=5,
            main_directories=["app", "tests"],
            entry_points=["main.py"],
            confidence=0.9,
            evidence=["Found Flask"],
        ),
        architecture_summary=ArchitectureSummary(
            repository_id="test-repo-123",
            primary_architecture="Layered",
            architecture_patterns=["Layered"],
            layer_structure={"controllers": ["app/controllers"], "services": ["app/services"]},
            key_components=["UserController", "UserService"],
            data_flow=["Controller -> Service -> Database"],
            confidence=0.85,
            evidence=["Detected layered structure"],
        ),
        api_summary=APISummary(
            repository_id="test-repo-123",
            total_endpoints=5,
            frameworks=["Flask"],
            endpoint_categories={"users": 3, "admin": 2},
            authentication_methods=["JWT"],
            base_paths=["/api"],
            key_endpoints=[{"name": "/api/users", "method": "GET"}],
            confidence=0.8,
            evidence=["Found JWT"],
        ),
        database_summary=DatabaseSummary(
            repository_id="test-repo-123",
            database_type="PostgreSQL",
            total_tables=3,
            tables=[{"name": "users", "columns": 5}],
            relationships=[{"source": "users", "target": "posts", "type": "has_many"}],
            orm_framework="SQLAlchemy",
            migration_system="Alembic",
            confidence=0.9,
            evidence=["Found SQLAlchemy"],
        ),
        workflow_summary=WorkflowSummary(
            repository_id="test-repo-123",
            total_workflows=2,
            workflow_types=["request_lifecycle", "authentication"],
            key_workflows=[{"name": "User Registration", "steps": 5}],
            async_patterns=["async/await"],
            event_systems=["Celery"],
            confidence=0.75,
            evidence=["Found Celery"],
        ),
        domain_summary=DomainSummary(
            repository_id="test-repo-123",
            primary_domain="E-commerce",
            domains=[{"name": "User Management", "entities": ["User", "Profile"]}],
            domain_boundaries={"users": ["app/users"], "orders": ["app/orders"]},
            business_entities=["User", "Order", "Product"],
            confidence=0.8,
            evidence=["E-commerce patterns"],
        ),
        security_summary=SecuritySummary(
            repository_id="test-repo-123",
            authentication_methods=["JWT"],
            authorization_patterns=["RBAC"],
            security_middleware=["Flask-Login"],
            encryption_used=["bcrypt"],
            security_libraries=["Flask-Login", "bcrypt"],
            vulnerabilities_detected=[],
            confidence=0.85,
            evidence=["Found security libraries"],
        ),
        deployment_summary=DeploymentSummary(
            repository_id="test-repo-123",
            deployment_methods=["Docker"],
            containerization=["Docker", "Docker Compose"],
            cloud_platforms=["AWS"],
            ci_cd_systems=["GitHub Actions"],
            configuration_management=["Environment Variables"],
            monitoring=["Prometheus"],
            confidence=0.8,
            evidence=["Found Docker"],
        ),
        generated_at=datetime.utcnow().isoformat(),
    )


@pytest.fixture
def sample_workflows():
    """Create sample workflows for testing."""
    workflow = Workflow(
        id="test-repo-123:workflow:registration",
        repository_id="test-repo-123",
        name="User Registration",
        workflow_type=WorkflowType.REQUEST_LIFECYCLE,
        description="User registration flow",
        steps=[
            WorkflowStep(
                symbol_id="test-repo-123:function:validate_input",
                symbol_name="validate_input",
                symbol_type=SymbolType.FUNCTION,
                file_path="app/validators.py",
                line_number=10,
                step_type="entry",
            ),
            WorkflowStep(
                symbol_id="test-repo-123:function:create_user",
                symbol_name="create_user",
                symbol_type=SymbolType.FUNCTION,
                file_path="app/services.py",
                line_number=20,
                step_type="processing",
            ),
            WorkflowStep(
                symbol_id="test-repo-123:function:send_welcome",
                symbol_name="send_welcome",
                symbol_type=SymbolType.FUNCTION,
                file_path="app/notifications.py",
                line_number=30,
                step_type="exit",
            ),
        ],
        entry_point="validate_input",
        exit_points=["send_welcome"],
        confidence=0.85,
        evidence=["Traced 3 steps"],
    )
    
    return [workflow]


def test_store_and_load_symbol_graph(test_db, sample_symbol_graph):
    """Test storing and loading symbol graph."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store symbol graph
    storage._store_symbol_graph(repository_id, sample_symbol_graph, version=1)
    test_db.commit()
    
    # Verify nodes were stored
    nodes = test_db.query(IntelligenceSymbolNode).filter(
        IntelligenceSymbolNode.repository_id == repository_id
    ).all()
    assert len(nodes) == 2
    assert nodes[0].name == "main"
    assert nodes[1].name == "helper"
    
    # Verify edges were stored
    edges = test_db.query(IntelligenceSymbolEdge).filter(
        IntelligenceSymbolEdge.repository_id == repository_id
    ).all()
    assert len(edges) == 1
    assert edges[0].edge_type == "calls"
    
    # Load symbol graph
    loaded_graph = storage._load_symbol_graph(repository_id, version=1)
    
    # Verify loaded graph matches original
    assert loaded_graph.repository_id == repository_id
    assert len(loaded_graph.nodes) == 2
    assert len(loaded_graph.edges) == 1
    assert "test-repo-123:function:main" in loaded_graph.nodes
    assert loaded_graph.nodes["test-repo-123:function:main"].name == "main"
    assert loaded_graph.nodes["test-repo-123:function:main"].framework == "Flask"
    assert loaded_graph.nodes["test-repo-123:function:main"].metadata == {"key": "value"}


def test_store_and_load_repository_brain(test_db, sample_repository_brain):
    """Test storing and loading repository brain."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store repository brain
    storage._store_repository_brain(repository_id, sample_repository_brain, version=1)
    test_db.commit()
    
    # Verify summaries were stored
    summaries = test_db.query(IntelligenceBrainSummary).filter(
        IntelligenceBrainSummary.repository_id == repository_id
    ).all()
    assert len(summaries) == 8  # 8 summary types
    
    summary_types = {s.summary_type for s in summaries}
    assert "repository" in summary_types
    assert "architecture" in summary_types
    assert "api" in summary_types
    assert "database" in summary_types
    assert "workflow" in summary_types
    assert "domain" in summary_types
    assert "security" in summary_types
    assert "deployment" in summary_types
    
    # Load repository brain
    loaded_brain = storage._load_repository_brain(repository_id, version=1)
    
    # Verify loaded brain matches original
    assert loaded_brain is not None
    assert loaded_brain.repository_id == repository_id
    assert loaded_brain.repository_summary.name == "Test Repo"
    assert loaded_brain.repository_summary.primary_language == "Python"
    assert loaded_brain.architecture_summary.primary_architecture == "Layered"
    assert loaded_brain.api_summary.total_endpoints == 5
    assert loaded_brain.database_summary.database_type == "PostgreSQL"
    assert loaded_brain.workflow_summary.total_workflows == 2
    assert loaded_brain.domain_summary.primary_domain == "E-commerce"
    assert loaded_brain.security_summary.authentication_methods == ["JWT"]
    assert loaded_brain.deployment_summary.deployment_methods == ["Docker"]


def test_store_and_load_workflows(test_db, sample_workflows):
    """Test storing and loading workflows."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store workflows
    storage._store_workflows(repository_id, sample_workflows, version=1)
    test_db.commit()
    
    # Verify workflows were stored
    workflows = test_db.query(IntelligenceWorkflow).filter(
        IntelligenceWorkflow.repository_id == repository_id
    ).all()
    assert len(workflows) == 1
    assert workflows[0].name == "User Registration"
    assert workflows[0].workflow_type == "request_lifecycle"
    
    # Verify steps were stored
    steps = test_db.query(IntelligenceWorkflowStep).filter(
        IntelligenceWorkflowStep.repository_id == repository_id
    ).all()
    assert len(steps) == 3
    assert steps[0].step_type == "entry"
    assert steps[1].step_type == "processing"
    assert steps[2].step_type == "exit"
    
    # Load workflows
    loaded_workflows = storage._load_workflows(repository_id, version=1)
    
    # Verify loaded workflows match original
    assert len(loaded_workflows) == 1
    assert loaded_workflows[0].name == "User Registration"
    assert loaded_workflows[0].workflow_type == WorkflowType.REQUEST_LIFECYCLE
    assert len(loaded_workflows[0].steps) == 3
    assert loaded_workflows[0].steps[0].symbol_name == "validate_input"
    assert loaded_workflows[0].steps[1].symbol_name == "create_user"
    assert loaded_workflows[0].steps[2].symbol_name == "send_welcome"


def test_complete_intelligence_storage(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test complete intelligence storage and loading."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store complete intelligence
    metadata = storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.5
    )
    
    assert metadata.repository_id == repository_id
    assert metadata.version == "1"
    assert "symbol_graph" in metadata.intelligence_components
    assert "repository_brain" in metadata.intelligence_components
    assert "workflows" in metadata.intelligence_components
    
    # Verify version record was created
    version_record = test_db.query(IntelligenceVersion).filter(
        IntelligenceVersion.repository_id == repository_id
    ).first()
    assert version_record is not None
    assert version_record.version_number == 1
    assert version_record.is_active == True
    assert version_record.indexing_duration_seconds == 5.5
    
    # Load complete intelligence
    loaded_intelligence = storage.load_intelligence(repository_id)
    
    # Verify all components loaded
    assert loaded_intelligence["repository_id"] == repository_id
    assert loaded_intelligence["symbol_graph"] is not None
    assert loaded_intelligence["repository_brain"] is not None
    assert loaded_intelligence["workflows"] is not None
    assert loaded_intelligence["metadata"] is not None
    
    # Verify data integrity
    assert len(loaded_intelligence["symbol_graph"].nodes) == 2
    assert len(loaded_intelligence["symbol_graph"].edges) == 1
    assert loaded_intelligence["repository_brain"].repository_summary.name == "Test Repo"
    assert len(loaded_intelligence["workflows"]) == 1
    assert loaded_intelligence["workflows"][0].name == "User Registration"


def test_versioning(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test intelligence versioning."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store version 1
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.0
    )
    
    # Modify the graph
    node3 = SymbolNode(
        id="test-repo-123:function:new_func",
        repository_id="test-repo-123",
        name="new_func",
        qualified_name="new_func",
        type=SymbolType.FUNCTION,
        language="Python",
        file_path="app/new.py",
        line_start=1,
        line_end=10,
        signature="def new_func():",
        documentation="New function",
        visibility=Visibility.PUBLIC,
    )
    sample_symbol_graph.add_node(node3)
    
    # Store version 2
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        6.0
    )
    
    # Verify version 2 is active
    active_version = storage._get_active_version(repository_id)
    assert active_version == 2
    
    # Verify version 1 still exists but is inactive
    version_1 = test_db.query(IntelligenceVersion).filter(
        and_(
            IntelligenceVersion.repository_id == repository_id,
            IntelligenceVersion.version_number == 1
        )
    ).first()
    assert version_1 is not None
    assert version_1.is_active == False
    
    # Verify version 2 has 3 nodes
    nodes_v2 = test_db.query(IntelligenceSymbolNode).filter(
        and_(
            IntelligenceSymbolNode.repository_id == repository_id,
            IntelligenceSymbolNode.intelligence_version == 2
        )
    ).all()
    assert len(nodes_v2) == 3
    
    # Verify version 1 has 2 nodes
    nodes_v1 = test_db.query(IntelligenceSymbolNode).filter(
        and_(
            IntelligenceSymbolNode.repository_id == repository_id,
            IntelligenceSymbolNode.intelligence_version == 1
        )
    ).all()
    assert len(nodes_v1) == 2


def test_delete_intelligence(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test deleting intelligence."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store intelligence
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.0
    )
    
    # Verify data exists
    assert storage.has_intelligence(repository_id) is True
    
    # Delete intelligence
    storage.delete_intelligence(repository_id)
    
    # Verify all data was deleted
    assert storage.has_intelligence(repository_id) is False
    
    # Check tables are empty for this repository
    assert test_db.query(IntelligenceSymbolNode).filter(
        IntelligenceSymbolNode.repository_id == repository_id
    ).count() == 0
    
    assert test_db.query(IntelligenceSymbolEdge).filter(
        IntelligenceSymbolEdge.repository_id == repository_id
    ).count() == 0
    
    assert test_db.query(IntelligenceWorkflow).filter(
        IntelligenceWorkflow.repository_id == repository_id
    ).count() == 0
    
    assert test_db.query(IntelligenceWorkflowStep).filter(
        IntelligenceWorkflowStep.repository_id == repository_id
    ).count() == 0
    
    assert test_db.query(IntelligenceBrainSummary).filter(
        IntelligenceBrainSummary.repository_id == repository_id
    ).count() == 0
    
    assert test_db.query(IntelligenceVersion).filter(
        IntelligenceVersion.repository_id == repository_id
    ).count() == 0


def test_cache_invalidation(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test cache invalidation."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store intelligence
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.0
    )
    
    # Load intelligence (should cache)
    loaded_1 = storage.load_intelligence(repository_id)
    assert loaded_1["symbol_graph"] is not None
    
    # Verify cache is populated
    cache_key = f"intelligence:{repository_id}"
    assert cache_key in storage._cache
    
    # Modify graph
    node3 = SymbolNode(
        id="test-repo-123:function:new_func",
        repository_id="test-repo-123",
        name="new_func",
        qualified_name="new_func",
        type=SymbolType.FUNCTION,
        language="Python",
        file_path="app/new.py",
        line_start=1,
        line_end=10,
        signature="def new_func():",
        documentation="New function",
        visibility=Visibility.PUBLIC,
    )
    sample_symbol_graph.add_node(node3)
    
    # Store new version (should invalidate cache)
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        6.0
    )
    
    # Verify cache was invalidated
    assert cache_key not in storage._cache
    
    # Load again (should load from DB)
    loaded_2 = storage.load_intelligence(repository_id)
    assert loaded_2["symbol_graph"] is not None
    assert len(loaded_2["symbol_graph"].nodes) == 3  # New node added


def test_transaction_rollback_on_error(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test transaction rollback on error."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store initial intelligence
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.0
    )
    
    # Verify initial data exists
    initial_count = test_db.query(IntelligenceSymbolNode).filter(
        IntelligenceSymbolNode.repository_id == repository_id
    ).count()
    assert initial_count == 2
    
    # Try to store with invalid data (will fail)
    invalid_graph = SymbolGraph("test-repo-123")
    # Don't add any nodes - this should still work but let's test rollback
    
    # Simulate an error by setting db_session to None temporarily
    original_session = storage.db_session
    storage.db_session = None
    
    try:
        storage.store_intelligence(
            repository_id,
            invalid_graph,
            sample_repository_brain,
            sample_workflows,
            5.0
        )
        assert False, "Should have raised an error"
    except Exception:
        pass
    finally:
        storage.db_session = original_session
    
    # Verify original data still exists (rollback worked)
    final_count = test_db.query(IntelligenceSymbolNode).filter(
        IntelligenceSymbolNode.repository_id == repository_id
    ).count()
    assert final_count == initial_count


def test_storage_statistics(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test storage statistics."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Store intelligence
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.0
    )
    
    # Get statistics
    stats = storage.get_storage_statistics(repository_id)
    
    assert stats["repository_id"] == repository_id
    assert stats["stored"] is True
    assert stats["version"] == "1"
    assert stats["symbol_nodes"] == 2
    assert stats["symbol_edges"] == 1
    assert stats["workflows"] == 1
    assert "symbol_graph" in stats["components"]
    assert "repository_brain" in stats["components"]
    assert "workflows" in stats["components"]


def test_has_intelligence(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test has_intelligence check."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    non_existent_repo = "non-existent-repo"
    
    # Initially no intelligence
    assert storage.has_intelligence(repository_id) is False
    assert storage.has_intelligence(non_existent_repo) is False
    
    # Store intelligence
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.0
    )
    
    # Now intelligence exists
    assert storage.has_intelligence(repository_id) is True
    assert storage.has_intelligence(non_existent_repo) is False


def test_intelligence_age(test_db, sample_symbol_graph, sample_repository_brain, sample_workflows):
    """Test intelligence age calculation."""
    storage = KnowledgeStorage(test_db)
    repository_id = "test-repo-123"
    
    # Initially no age
    assert storage.get_intelligence_age(repository_id) is None
    
    # Store intelligence
    storage.store_intelligence(
        repository_id,
        sample_symbol_graph,
        sample_repository_brain,
        sample_workflows,
        5.0
    )
    
    # Get age (should be very recent)
    age = storage.get_intelligence_age(repository_id)
    assert age is not None
    assert age < 10  # Should be less than 10 seconds
    
    # Test staleness check
    assert storage.is_intelligence_stale(repository_id, max_age_seconds=3600) is False
    assert storage.is_intelligence_stale(repository_id, max_age_seconds=0.001) is True
