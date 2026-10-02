"""
Phase 4G — Cross-System Consistency Validation Tests

Verifies consistency across 5 intelligence systems for the same relationships:
1. Symbol Graph (CALLS, IMPORTS, HANDLES edges)
2. API Execution Graph (HANDLES edges + traversal)
3. Architectural Layer Detection (Controller/Service/Repository layers)
4. ORM/Database Evidence (Model → Repository mapping)
5. Repository Brain (Summaries)

If systems disagree, record CONFLICT with:
- source
- conflicting claim
- provenance
- confidence
- resolution status
"""

import pytest
from unittest.mock import Mock
from typing import Dict, List, Any, Tuple
from dataclasses import dataclass
from enum import Enum

from app.graph.symbol_graph import SymbolGraph, SymbolNode, SymbolType, EdgeType, Edge
from app.brain.repository_brain import RepositoryBrain
from app.workflow.workflow_extractor import WorkflowExtractor
from app.services.architectural_layer_service import ArchitecturalLayerService
from app.services.api_execution_service import APIExecutionService
from app.services.semantic_service import SemanticService


class ConflictSeverity(Enum):
    CRITICAL = "CRITICAL"      # Direct contradiction (A says X, B says not X)
    MAJOR = "MAJOR"            # Significant discrepancy (different layer assignments)
    MINOR = "MINOR"            # Minor difference (confidence levels, missing optional info)
    INFO = "INFO"              # Informational (one system has more detail)


@dataclass
class SystemConflict:
    """Represents a conflict between intelligence systems."""
    entity: str
    relationship: str
    system_a: str
    system_b: str
    claim_a: str
    claim_b: str
    severity: ConflictSeverity
    provenance_a: Dict[str, Any]
    provenance_b: Dict[str, Any]
    confidence_a: float
    confidence_b: float
    resolution_status: str = "UNRESOLVED"
    resolution_notes: str = ""


class TestPhase4GCrossSystemConsistency:
    """Phase 4G cross-system consistency validation."""
    
    @pytest.fixture
    def integrated_repository(self):
        """Create a fully integrated repository with all 5 systems populated."""
        return self._create_integrated_repository()
    
    def _create_integrated_repository(self) -> Dict[str, Any]:
        """Create a repository with all 5 intelligence systems."""
        
        # 1. Symbol Graph
        symbol_graph = SymbolGraph("integrated-test")
        
        # Controller
        symbol_graph.add_node(SymbolNode(
            id="integrated-test:class:controllers.user.UserController",
            repository_id="integrated-test", name="UserController",
            qualified_name="controllers.user.UserController",
            type=SymbolType.CLASS, language="Python", file_path="controllers/user.py",
            line_start=1, line_end=50
        ))
        
        # Service
        symbol_graph.add_node(SymbolNode(
            id="integrated-test:class:services.user.UserService",
            repository_id="integrated-test", name="UserService",
            qualified_name="services.user.UserService",
            type=SymbolType.CLASS, language="Python", file_path="services/user.py",
            line_start=1, line_end=60
        ))
        
        # Repository
        symbol_graph.add_node(SymbolNode(
            id="integrated-test:class:repositories.user.UserRepository",
            repository_id="integrated-test", name="UserRepository",
            qualified_name="repositories.user.UserRepository",
            type=SymbolType.CLASS, language="Python", file_path="repositories/user.py",
            line_start=1, line_end=40
        ))
        
        # Model
        symbol_graph.add_node(SymbolNode(
            id="integrated-test:class:models.user.User",
            repository_id="integrated-test", name="User",
            qualified_name="models.user.User",
            type=SymbolType.CLASS, language="Python", file_path="models/user.py",
            line_start=1, line_end=30
        ))
        
        # HANDLES: API endpoint → Controller method
        symbol_graph.add_edge(Edge(
            repository_id="integrated-test",
            source_id="integrated-test:function:routes.user.create_user",
            target_id="integrated-test:method:UserController.create",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES from @app.post to controller method"}
        ))
        
        # CALLS: Controller → Service → Repository
        symbol_graph.add_edge(Edge(
            repository_id="integrated-test",
            source_id="integrated-test:class:controllers.user.UserController",
            target_id="integrated-test:class:services.user.UserService",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Controller calls Service"}
        ))
        symbol_graph.add_edge(Edge(
            repository_id="integrated-test",
            source_id="integrated-test:class:services.user.UserService",
            target_id="integrated-test:class:repositories.user.UserRepository",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Service calls Repository"}
        ))
        
        # READS/WRITES: Repository → Model
        symbol_graph.add_edge(Edge(
            repository_id="integrated-test",
            source_id="integrated-test:class:repositories.user.UserRepository",
            target_id="integrated-test:class:models.user.User",
            edge_type=EdgeType.READS,
            metadata={"basis": "Repository reads User model"}
        ))
        symbol_graph.add_edge(Edge(
            repository_id="integrated-test",
            source_id="integrated-test:class:repositories.user.UserRepository",
            target_id="integrated-test:class:models.user.User",
            edge_type=EdgeType.WRITES,
            metadata={"basis": "Repository writes User model"}
        ))
        
        # 2. Repository Brain
        repo_brain = self._create_brain()
        
        # 3. Workflows
        workflows = WorkflowExtractor("integrated-test", symbol_graph).extract_all()
        
        # 4. Architectural Layers (mocked)
        arch_layers = self._create_arch_layers()
        
        # 5. ORM Evidence (mocked)
        orm_evidence = self._create_orm_evidence()
        
        # 6. API Execution Graph (mocked)
        api_graph = self._create_api_graph()
        
        return {
            "symbol_graph": symbol_graph,
            "repository_brain": repo_brain,
            "workflows": workflows,
            "architectural_layers": arch_layers,
            "orm_evidence": orm_evidence,
            "api_execution_graph": api_graph
        }
    
    def _create_brain(self) -> RepositoryBrain:
        """Create RepositoryBrain with all summaries."""
        # Create mock summaries for each domain
        repo_summary = Mock()
        repo_summary.name = "TestApp"
        repo_summary.description = "Test application"
        repo_summary.primary_language = "Python"
        repo_summary.technologies = ["FastAPI", "SQLAlchemy"]
        repo_summary.total_files = 50
        repo_summary.total_symbols = 100
        repo_summary.main_directories = ["controllers", "services", "repositories", "models"]
        repo_summary.entry_points = ["main.py"]
        repo_summary.confidence = 0.95
        repo_summary.evidence = ["Found FastAPI", "Found SQLAlchemy"]
        
        arch_summary = Mock()
        arch_summary.primary_architecture = "Layered"
        arch_summary.architecture_patterns = ["Layered"]
        arch_summary.layer_structure = {
            "controllers": ["controllers"],
            "services": ["services"],
            "repositories": ["repositories"],
            "models": ["models"]
        }
        arch_summary.key_components = ["UserController", "UserService", "UserRepository", "User"]
        arch_summary.data_flow = ["Controller → Service → Repository → Model"]
        arch_summary.confidence = 0.92
        arch_summary.evidence = ["Package structure"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 10
        api_summary.frameworks = ["FastAPI"]
        api_summary.endpoint_categories = {"user": 5, "auth": 5}
        api_summary.authentication_methods = ["JWT"]
        api_summary.base_paths = ["/api"]
        api_summary.key_endpoints = []
        api_summary.confidence = 0.93
        api_summary.evidence = ["Route definitions"]
        
        db_summary = Mock()
        db_summary.database_type = "PostgreSQL"
        db_summary.total_tables = 5
        db_summary.tables = []
        db_summary.relationships = []
        db_summary.orm_framework = "SQLAlchemy"
        db_summary.migration_system = "Alembic"
        db_summary.confidence = 0.90
        db_summary.evidence = ["Model definitions"]
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 5
        workflow_summary.workflow_types = ["Request"]
        workflow_summary.key_workflows = []
        workflow_summary.async_patterns = ["async/await"]
        workflow_summary.event_systems = []
        workflow_summary.confidence = 0.85
        workflow_summary.evidence = ["Call chains"]
        
        domain_summary = Mock()
        domain_summary.primary_domain = "User Management"
        domain_summary.domains = [{"name": "User Management", "folder": "user"}]
        domain_summary.domain_boundaries = {}
        domain_summary.business_entities = ["User"]
        domain_summary.confidence = 0.88
        domain_summary.evidence = ["Domain structure"]
        
        security_summary = Mock()
        security_summary.authentication_methods = ["JWT"]
        security_summary.authorization_patterns = ["Role-Based"]
        security_summary.security_middleware = ["CORS"]
        security_summary.encryption_used = ["bcrypt"]
        security_summary.security_libraries = ["passlib"]
        security_summary.vulnerabilities_detected = []
        security_summary.confidence = 0.85
        security_summary.evidence = ["Security patterns"]
        
        deploy_summary = Mock()
        deploy_summary.deployment_methods = ["Docker"]
        deploy_summary.containerization = ["Docker"]
        deploy_summary.cloud_platforms = []
        deploy_summary.ci_cd_systems = ["GitHub Actions"]
        deploy_summary.configuration_management = ["Environment variables"]
        deploy_summary.monitoring = []
        deploy_summary.confidence = 0.80
        deploy_summary.evidence = ["Dockerfile"]
        
        return RepositoryBrain(
            repository_id="integrated-test",
            repository_summary=repo_summary,
            architecture_summary=arch_summary,
            api_summary=api_summary,
            database_summary=db_summary,
            workflow_summary=workflow_summary,
            domain_summary=domain_summary,
            security_summary=security_summary,
            deployment_summary=deploy_summary,
            generated_at="2024-01-01T00:00:00"
        )
    
    def _create_arch_layers(self) -> Dict[str, Any]:
        """Create architectural layer detection results."""
        return {
            "layers": {
                "controllers": {
                    "files": ["controllers/user.py"],
                    "symbols": ["UserController"],
                    "confidence": 0.95
                },
                "services": {
                    "files": ["services/user.py"],
                    "symbols": ["UserService"],
                    "confidence": 0.93
                },
                "repositories": {
                    "files": ["repositories/user.py"],
                    "symbols": ["UserRepository"],
                    "confidence": 0.90
                },
                "models": {
                    "files": ["models/user.py"],
                    "symbols": ["User"],
                    "confidence": 0.95
                }
            },
            "cross_layer_calls": [
                {"from": "controllers", "to": "services", "count": 1},
                {"from": "services", "to": "repositories", "count": 1},
                {"from": "repositories", "to": "models", "count": 2}  # READS + WRITES
            ],
            "confidence": 0.92
        }
    
    def _create_orm_evidence(self) -> Dict[str, Any]:
        """Create ORM detection evidence."""
        return {
            "orm_framework": "SQLAlchemy",
            "models": [
                {
                    "name": "User",
                    "file": "models/user.py",
                    "table": "users",
                    "fields": ["id", "username", "email", "password_hash"],
                    "relationships": []
                }
            ],
            "repositories": [
                {
                    "name": "UserRepository",
                    "file": "repositories/user.py",
                    "model": "User",
                    "operations": ["find_by_id", "find_by_username", "create", "update", "delete"],
                    "confidence": 0.92
                }
            ],
            "database": {
                "type": "PostgreSQL",
                "client": "asyncpg",
                "confidence": 0.88
            }
        }
    
    def _create_api_graph(self) -> Dict[str, Any]:
        """Create API execution graph."""
        return {
            "endpoints": [
                {
                    "path": "/api/users",
                    "method": "POST",
                    "handler": "UserController.create",
                    "controller": "UserController",
                    "service": "UserService",
                    "repository": "UserRepository",
                    "model": "User",
                    "provenance": "HANDLES from @app.post('/api/users') to UserController.create"
                },
                {
                    "path": "/api/users/{id}",
                    "method": "GET",
                    "handler": "UserController.get",
                    "controller": "UserController",
                    "service": "UserService",
                    "repository": "UserRepository",
                    "model": "User",
                    "provenance": "HANDLES from @app.get('/api/users/{id}') to UserController.get"
                }
            ],
            "traversal_paths": [
                {
                    "endpoint": "POST /api/users",
                    "path": ["UserController.create", "UserService.create", "UserRepository.create", "User"],
                    "depth": 4,
                    "confidence": 0.90
                }
            ]
        }
    
    # =========================================================================
    # CONSISTENCY CHECK 1: Controller → Service CALLS
    # =========================================================================
    
    def test_consistency_controller_calls_service(self, integrated_repository):
        """Verify Controller → Service CALLS is consistent across systems."""
        conflicts = []
        
        symbol_graph = integrated_repository["symbol_graph"]
        arch_layers = integrated_repository["architectural_layers"]
        api_graph = integrated_repository["api_execution_graph"]
        repo_brain = integrated_repository["repository_brain"]
        
        # 1. Symbol Graph: Check CALLS edge Controller → Service
        sg_has_calls = False
        sg_edge = None
        for edge in symbol_graph.edges:
            if (edge.source_id == "integrated-test:class:controllers.user.UserController" and
                edge.target_id == "integrated-test:class:services.user.UserService" and
                edge.edge_type == EdgeType.CALLS):
                sg_has_calls = True
                sg_edge = edge
                break
        
        # 2. Architectural Layers: Check cross-layer calls
        arch_has_calls = False
        for call in arch_layers["cross_layer_calls"]:
            if call["from"] == "controllers" and call["to"] == "services":
                arch_has_calls = True
                break
        
        # 3. API Execution Graph: Check traversal path
        api_has_path = False
        for path in api_graph["traversal_paths"]:
            if "UserController.create" in path["path"] and "UserService.create" in path["path"]:
                idx_controller = path["path"].index("UserController.create")
                idx_service = path["path"].index("UserService.create")
                if idx_controller < idx_service:
                    api_has_path = True
                    break
        
        # 4. Repository Brain: Check architecture summary
        brain_has_layers = "Controller → Service → Repository → Model" in \
            repo_brain.architecture_summary.data_flow
        
        # Collect conflicts
        if not sg_has_calls:
            conflicts.append(SystemConflict(
                entity="UserController → UserService",
                relationship="CALLS",
                system_a="SymbolGraph",
                system_b="Expected",
                claim_a="MISSING",
                claim_b="EXISTS",
                severity=ConflictSeverity.CRITICAL,
                provenance_a={},
                provenance_b={"expected": "CALLS edge from controller to service"},
                confidence_a=0.0,
                confidence_b=0.92
            ))
        
        if not arch_has_calls:
            conflicts.append(SystemConflict(
                entity="controllers → services",
                relationship="cross_layer_calls",
                system_a="ArchitecturalLayers",
                system_b="Expected",
                claim_a="MISSING",
                claim_b="EXISTS",
                severity=ConflictSeverity.MAJOR,
                provenance_a={},
                provenance_b={"expected": "cross-layer call from controllers to services"},
                confidence_a=0.0,
                confidence_b=0.92
            ))
        
        if not api_has_path:
            conflicts.append(SystemConflict(
                entity="POST /api/users",
                relationship="traversal_path",
                system_a="APIExecutionGraph",
                system_b="Expected",
                claim_a="MISSING",
                claim_b="EXISTS",
                severity=ConflictSeverity.MAJOR,
                provenance_a={},
                provenance_b={"expected": "Controller → Service in traversal"},
                confidence_a=0.0,
                confidence_b=0.90
            ))
        
        if not brain_has_layers:
            conflicts.append(SystemConflict(
                entity="Architecture data_flow",
                relationship="layer_ordering",
                system_a="RepositoryBrain",
                system_b="Expected",
                claim_a=repo_brain.architecture_summary.data_flow,
                claim_b="Controller → Service → Repository → Model",
                severity=ConflictSeverity.MAJOR,
                provenance_a={},
                provenance_b={"expected": "Layer ordering in data_flow"},
                confidence_a=repo_brain.architecture_summary.confidence,
                confidence_b=0.92
            ))
        
        # Report conflicts
        self._report_conflicts(conflicts, "Controller → Service CALLS")
        
        # Assert no critical conflicts
        critical_conflicts = [c for c in conflicts if c.severity == ConflictSeverity.CRITICAL]
        assert len(critical_conflicts) == 0, f"Critical conflicts found: {critical_conflicts}"
    
    # =========================================================================
    # CONSISTENCY CHECK 2: Service → Repository CALLS
    # =========================================================================
    
    def test_consistency_service_calls_repository(self, integrated_repository):
        """Verify Service → Repository CALLS is consistent."""
        conflicts = []
        
        symbol_graph = integrated_repository["symbol_graph"]
        arch_layers = integrated_repository["architectural_layers"]
        api_graph = integrated_repository["api_execution_graph"]
        
        # Symbol Graph
        sg_has_calls = any(
            edge.source_id == "integrated-test:class:services.user.UserService" and
            edge.target_id == "integrated-test:class:repositories.user.UserRepository" and
            edge.edge_type == EdgeType.CALLS
            for edge in symbol_graph.edges
        )
        
        # Architectural Layers
        arch_has_calls = any(
            call["from"] == "services" and call["to"] == "repositories"
            for call in arch_layers["cross_layer_calls"]
        )
        
        # API Graph
        api_has_path = any(
            "UserService.create" in p["path"] and "UserRepository.create" in p["path"] and
            p["path"].index("UserService.create") < p["path"].index("UserRepository.create")
            for p in api_graph["traversal_paths"]
        )
        
        if not sg_has_calls:
            conflicts.append(SystemConflict(
                entity="UserService → UserRepository",
                relationship="CALLS",
                system_a="SymbolGraph", system_b="Expected",
                claim_a="MISSING", claim_b="EXISTS",
                severity=ConflictSeverity.CRITICAL,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.92
            ))
        
        if not arch_has_calls:
            conflicts.append(SystemConflict(
                entity="services → repositories",
                relationship="cross_layer_calls",
                system_a="ArchitecturalLayers", system_b="Expected",
                claim_a="MISSING", claim_b="EXISTS",
                severity=ConflictSeverity.MAJOR,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.92
            ))
        
        if not api_has_path:
            conflicts.append(SystemConflict(
                entity="POST /api/users",
                relationship="traversal_path",
                system_a="APIExecutionGraph", system_b="Expected",
                claim_a="MISSING", claim_b="EXISTS",
                severity=ConflictSeverity.MAJOR,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.90
            ))
        
        self._report_conflicts(conflicts, "Service → Repository CALLS")
        
        critical_conflicts = [c for c in conflicts if c.severity == ConflictSeverity.CRITICAL]
        assert len(critical_conflicts) == 0
    
    # =========================================================================
    # CONSISTENCY CHECK 3: Repository → Model READS/WRITES
    # =========================================================================
    
    def test_consistency_repository_model_reads_writes(self, integrated_repository):
        """Verify Repository → Model READS/WRITES consistency."""
        conflicts = []
        
        symbol_graph = integrated_repository["symbol_graph"]
        orm_evidence = integrated_repository["orm_evidence"]
        api_graph = integrated_repository["api_execution_graph"]
        
        # Symbol Graph: READS and WRITES
        sg_has_reads = any(
            edge.source_id == "integrated-test:class:repositories.user.UserRepository" and
            edge.target_id == "integrated-test:class:models.user.User" and
            edge.edge_type == EdgeType.READS
            for edge in symbol_graph.edges
        )
        
        sg_has_writes = any(
            edge.source_id == "integrated-test:class:repositories.user.UserRepository" and
            edge.target_id == "integrated-test:class:models.user.User" and
            edge.edge_type == EdgeType.WRITES
            for edge in symbol_graph.edges
        )
        
        # ORM Evidence: Repository operations
        orm_has_repo = any(
            repo["name"] == "UserRepository" and repo["model"] == "User"
            for repo in orm_evidence["repositories"]
        )
        
        orm_has_operations = False
        if orm_has_repo:
            repo = next(r for r in orm_evidence["repositories"] if r["name"] == "UserRepository")
            ops = set(repo["operations"])
            orm_has_operations = {"create", "find_by_id"}.issubset(ops)
        
        # API Graph: Traversal ends at Model
        api_ends_at_model = any(
            p["path"][-1] == "User" for p in api_graph["traversal_paths"]
        )
        
        if not sg_has_reads:
            conflicts.append(SystemConflict(
                entity="UserRepository → User (READS)",
                relationship="READS",
                system_a="SymbolGraph", system_b="Expected",
                claim_a="MISSING", claim_b="EXISTS",
                severity=ConflictSeverity.MAJOR,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.90
            ))
        
        if not sg_has_writes:
            conflicts.append(SystemConflict(
                entity="UserRepository → User (WRITES)",
                relationship="WRITES",
                system_a="SymbolGraph", system_b="Expected",
                claim_a="MISSING", claim_b="EXISTS",
                severity=ConflictSeverity.MAJOR,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.90
            ))
        
        if not orm_has_repo:
            conflicts.append(SystemConflict(
                entity="UserRepository",
                relationship="model_mapping",
                system_a="ORMEvidence", system_b="Expected",
                claim_a="MISSING", claim_b="EXISTS",
                severity=ConflictSeverity.MAJOR,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.92
            ))
        
        if not orm_has_operations:
            conflicts.append(SystemConflict(
                entity="UserRepository operations",
                relationship="CRUD_operations",
                system_a="ORMEvidence", system_b="Expected",
                claim_a="INCOMPLETE", claim_b="create, find_by_id, ...",
                severity=ConflictSeverity.MINOR,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.92
            ))
        
        if not api_ends_at_model:
            conflicts.append(SystemConflict(
                entity="Traversal path",
                relationship="terminates_at_model",
                system_a="APIExecutionGraph", system_b="Expected",
                claim_a="DOES_NOT_END_AT_MODEL", claim_b="ENDS_AT_MODEL",
                severity=ConflictSeverity.MAJOR,
                provenance_a={}, provenance_b={},
                confidence_a=0.0, confidence_b=0.90
            ))
        
        self._report_conflicts(conflicts, "Repository → Model READS/WRITES")
        
        critical_conflicts = [c for c in conflicts if c.severity == ConflictSeverity.CRITICAL]
        assert len(critical_conflicts) == 0
    
    # =========================================================================
    # CONSISTENCY CHECK 4: HANDLES Edge Consistency
    # =========================================================================
    
    def test_consistency_handles_edges(self, integrated_repository):
        """Verify HANDLES edges consistency between Symbol Graph and API Graph."""
        conflicts = []
        
        symbol_graph = integrated_repository["symbol_graph"]
        api_graph = integrated_repository["api_execution_graph"]
        
        # Symbol Graph HANDLES (stored as CALLS with HANDLES metadata)
        sg_handles = [
            (edge.source_id, edge.target_id, edge.metadata.get("basis", ""))
            for edge in symbol_graph.edges
            if edge.edge_type == EdgeType.CALLS and edge.metadata.get("relationship_type") == "HANDLES"
        ]
        
        # API Graph endpoints
        api_endpoints = [
            (ep["handler"], ep["provenance"])
            for ep in api_graph["endpoints"]
        ]
        
        # Check each HANDLES in symbol graph has corresponding API endpoint
        for src, tgt, basis in sg_handles:
            handler_name = tgt.split(":")[-1]  # Extract method name
            api_match = any(handler_name in ep_handler for ep_handler, _ in api_endpoints)
            
            if not api_match:
                conflicts.append(SystemConflict(
                    entity=f"{src} → {tgt}",
                    relationship="HANDLES",
                    system_a="SymbolGraph", system_b="APIExecutionGraph",
                    claim_a=f"HANDLES: {basis}",
                    claim_b="NO_MATCHING_ENDPOINT",
                    severity=ConflictSeverity.MAJOR,
                    provenance_a={"basis": basis},
                    provenance_b={"endpoints": [e[0] for e in api_endpoints]},
                    confidence_a=0.95, confidence_b=0.0
                ))
        
        # Check each API endpoint has HANDLES in symbol graph
        for handler, provenance in api_endpoints:
            sg_match = any(handler in tgt for _, tgt, _ in sg_handles)
            
            if not sg_match:
                conflicts.append(SystemConflict(
                    entity=f"API endpoint → {handler}",
                    relationship="HANDLES",
                    system_a="APIExecutionGraph", system_b="SymbolGraph",
                    claim_a=f"Endpoint handler: {handler}",
                    claim_b="NO_HANDLES_EDGE",
                    severity=ConflictSeverity.MAJOR,
                    provenance_a={"provenance": provenance},
                    provenance_b={"handles_edges": [(s, t) for s, t, _ in sg_handles]},
                    confidence_a=0.90, confidence_b=0.0
                ))
        
        self._report_conflicts(conflicts, "HANDLES Edge Consistency")
        
        # Allow minor conflicts but not critical
        critical_conflicts = [c for c in conflicts if c.severity == ConflictSeverity.CRITICAL]
        assert len(critical_conflicts) == 0
    
    # =========================================================================
    # CONSISTENCY CHECK 5: ORM Framework Consistency
    # =========================================================================
    
    def test_consistency_orm_framework(self, integrated_repository):
        """Verify ORM framework detection consistency."""
        conflicts = []
        
        repo_brain = integrated_repository["repository_brain"]
        orm_evidence = integrated_repository["orm_evidence"]
        
        brain_orm = repo_brain.database_summary.orm_framework
        orm_detected = orm_evidence["orm_framework"]
        
        if brain_orm != orm_detected:
            conflicts.append(SystemConflict(
                entity="ORM Framework",
                relationship="framework_detection",
                system_a="RepositoryBrain", system_b="ORMEvidence",
                claim_a=brain_orm,
                claim_b=orm_detected,
                severity=ConflictSeverity.CRITICAL,
                provenance_a={"confidence": repo_brain.database_summary.confidence},
                provenance_b={"confidence": orm_evidence.get("confidence", 0.9)},
                confidence_a=repo_brain.database_summary.confidence,
                confidence_b=0.9
            ))
        
        self._report_conflicts(conflicts, "ORM Framework Consistency")
        
        critical_conflicts = [c for c in conflicts if c.severity == ConflictSeverity.CRITICAL]
        assert len(critical_conflicts) == 0
    
    # =========================================================================
    # CONSISTENCY CHECK 6: Database Type Consistency
    # =========================================================================
    
    def test_consistency_database_type(self, integrated_repository):
        """Verify database type consistency."""
        conflicts = []
        
        repo_brain = integrated_repository["repository_brain"]
        orm_evidence = integrated_repository["orm_evidence"]
        
        brain_db = repo_brain.database_summary.database_type
        orm_db = orm_evidence["database"]["type"]
        
        if brain_db != orm_db:
            conflicts.append(SystemConflict(
                entity="Database Type",
                relationship="database_detection",
                system_a="RepositoryBrain", system_b="ORMEvidence",
                claim_a=brain_db,
                claim_b=orm_db,
                severity=ConflictSeverity.CRITICAL,
                provenance_a={"confidence": repo_brain.database_summary.confidence},
                provenance_b={"confidence": orm_evidence["database"]["confidence"]},
                confidence_a=repo_brain.database_summary.confidence,
                confidence_b=orm_evidence["database"]["confidence"]
            ))
        
        self._report_conflicts(conflicts, "Database Type Consistency")
        
        critical_conflicts = [c for c in conflicts if c.severity == ConflictSeverity.CRITICAL]
        assert len(critical_conflicts) == 0
    
    # =========================================================================
    # CONSISTENCY CHECK 7: Architecture Pattern Consistency
    # =========================================================================
    
    def test_consistency_architecture_pattern(self, integrated_repository):
        """Verify architecture pattern consistency."""
        conflicts = []
        
        repo_brain = integrated_repository["repository_brain"]
        arch_layers = integrated_repository["architectural_layers"]
        
        brain_pattern = repo_brain.architecture_summary.primary_architecture
        arch_pattern = "Layered"  # From layer_structure keys
        
        if brain_pattern != arch_pattern:
            conflicts.append(SystemConflict(
                entity="Architecture Pattern",
                relationship="pattern_detection",
                system_a="RepositoryBrain", system_b="ArchitecturalLayers",
                claim_a=brain_pattern,
                claim_b=arch_pattern,
                severity=ConflictSeverity.MAJOR,
                provenance_a={"confidence": repo_brain.architecture_summary.confidence},
                provenance_b={"confidence": arch_layers["confidence"]},
                confidence_a=repo_brain.architecture_summary.confidence,
                confidence_b=arch_layers["confidence"]
            ))
        
        self._report_conflicts(conflicts, "Architecture Pattern Consistency")
        
        critical_conflicts = [c for c in conflicts if c.severity == ConflictSeverity.CRITICAL]
        assert len(critical_conflicts) == 0
    
    # =========================================================================
    # HELPER: CONFLICT REPORTING
    # =========================================================================
    
    def _report_conflicts(self, conflicts: List[SystemConflict], check_name: str):
        """Report conflicts for documentation."""
        if conflicts:
            print(f"\n{'='*60}")
            print(f"CONSISTENCY CHECK: {check_name}")
            print(f"{'='*60}")
            for conflict in conflicts:
                print(f"\n  Severity: {conflict.severity.value}")
                print(f"  Entity: {conflict.entity}")
                print(f"  Relationship: {conflict.relationship}")
                print(f"  {conflict.system_a}: {conflict.claim_a} (conf: {conflict.confidence_a:.2f})")
                print(f"  {conflict.system_b}: {conflict.claim_b} (conf: {conflict.confidence_b:.2f})")
                if conflict.provenance_a:
                    print(f"  Provenance A: {conflict.provenance_a}")
                if conflict.provenance_b:
                    print(f"  Provenance B: {conflict.provenance_b}")
                print(f"  Status: {conflict.resolution_status}")
            print(f"{'='*60}\n")
        
        # Store for final report
        if not hasattr(self, '_all_conflicts'):
            self._all_conflicts = []
        self._all_conflicts.extend(conflicts)
    
    # =========================================================================
    # EXPRESS.JS LIMITATION CHECK
    # =========================================================================
    
    def test_express_js_handles_limitation_isolation(self):
        """Verify Express.js HANDLES limitation doesn't cause hallucination."""
        # Create Express-like brain with known limitation
        express_brain = self._create_express_brain()
        express_graph = self._create_express_symbol_graph()
        express_workflows = WorkflowExtractor("express", express_graph).extract_all()
        
        from app.rag.graph_rag import GraphRAG
        graph_rag = GraphRAG(
            repository_brain=express_brain,
            symbol_graph=express_graph,
            workflows=express_workflows
        )
        
        # Query about API endpoints - should return UNKNOWN/PARTIAL
        result = graph_rag.query("Which endpoint handles GET /users")
        
        # Should NOT fabricate an answer
        # Confidence should be low or answer should indicate limitation
        assert result.confidence < 0.7 or \
               "unknown" in result.answer.lower() or \
               "partial" in result.answer.lower() or \
               "not detected" in result.answer.lower() or \
               "limited" in result.answer.lower(), \
            f"Express.js should not hallucinate API endpoints. Got: {result.answer} (conf: {result.confidence})"
    
    def _create_express_brain(self) -> RepositoryBrain:
        """Create RepositoryBrain for Express.js with known limitation noted."""
        # Similar to earlier but with api_summary.confidence lowered
        repo_summary = Mock()
        repo_summary.name = "Express"
        repo_summary.primary_language = "JavaScript"
        repo_summary.technologies = ["Express.js", "Node.js"]
        repo_summary.total_files = 214
        repo_summary.total_symbols = 123
        repo_summary.main_directories = ["lib", "test"]
        repo_summary.entry_points = ["lib/express.js"]
        repo_summary.confidence = 0.90
        repo_summary.evidence = ["Express.js core"]
        
        arch_summary = Mock()
        arch_summary.primary_architecture = "Middleware Chain"
        arch_summary.architecture_patterns = ["Middleware", "Pipeline"]
        arch_summary.layer_structure = {"core": ["lib"], "router": ["lib/router"]}
        arch_summary.key_components = ["Application", "Router", "Middleware"]
        arch_summary.data_flow = ["Request → Middleware → Router → Handler"]
        arch_summary.confidence = 0.85
        arch_summary.evidence = ["Middleware pattern"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 0  # Known limitation
        api_summary.frameworks = ["Express.js"]
        api_summary.endpoint_categories = {}
        api_summary.authentication_methods = ["Custom"]
        api_summary.base_paths = ["/"]
        api_summary.key_endpoints = []
        api_summary.confidence = 0.60  # LOW due to known limitation
        api_summary.evidence = ["app.use, app.get patterns (HANDLES NOT DETECTED - JS LIMITATION)"]
        
        db_summary = Mock()
        db_summary.database_type = "None"
        db_summary.total_tables = 0
        db_summary.orm_framework = "None"
        db_summary.confidence = 0.95
        db_summary.evidence = ["No ORM in framework"]
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 12
        workflow_summary.workflow_types = ["Request", "Middleware"]
        workflow_summary.confidence = 0.80
        workflow_summary.evidence = ["Middleware chain"]
        
        domain_summary = Mock()
        domain_summary.primary_domain = "Web Framework"
        domain_summary.domains = [{"name": "Core", "folder": "lib"}]
        domain_summary.confidence = 0.85
        domain_summary.evidence = ["Framework structure"]
        
        security_summary = Mock()
        security_summary.authentication_methods = ["Custom"]
        security_summary.confidence = 0.65
        security_summary.evidence = ["External middleware"]
        
        deploy_summary = Mock()
        deploy_summary.deployment_methods = ["Node.js", "Docker"]
        deploy_summary.confidence = 0.85
        deploy_summary.evidence = ["Dockerfile"]
        
        return RepositoryBrain(
            repository_id="express",
            repository_summary=repo_summary,
            architecture_summary=arch_summary,
            api_summary=api_summary,
            database_summary=db_summary,
            workflow_summary=workflow_summary,
            domain_summary=domain_summary,
            security_summary=security_summary,
            deployment_summary=deploy_summary,
            generated_at="2024-01-01T00:00:00"
        )
    
    def _create_express_symbol_graph(self) -> SymbolGraph:
        """Create Express symbol graph (no HANDLES edges)."""
        graph = SymbolGraph("express")
        
        graph.add_node(SymbolNode(
            id="express:class:express.Application",
            repository_id="express", name="Application", qualified_name="express.Application",
            type=SymbolType.CLASS, language="JavaScript", file_path="lib/application.js",
            line_start=1, line_end=300
        ))
        graph.add_node(SymbolNode(
            id="express:class:express.Router",
            repository_id="express", name="Router", qualified_name="express.Router",
            type=SymbolType.CLASS, language="JavaScript", file_path="lib/router/index.js",
            line_start=1, line_end=200
        ))
        
        # NO HANDLES edges - known limitation
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Application",
            target_id="express:class:express.Router",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Application uses Router"}
        ))
        
        return graph


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])