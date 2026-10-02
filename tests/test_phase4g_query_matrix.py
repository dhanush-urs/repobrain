"""
Phase 4G — Query Matrix Validation Tests

Tests the 7 query categories across repository structures using
existing intelligence components with mocked repository data.
"""

import pytest
from unittest.mock import Mock, MagicMock, patch
from types import SimpleNamespace
from typing import Dict, List, Any

from app.graph.symbol_graph import SymbolGraph, SymbolNode, SymbolType, EdgeType, Edge
from app.brain.repository_brain import RepositoryBrain
from app.workflow.workflow_extractor import WorkflowExtractor, Workflow, WorkflowType
from app.router.query_router import QueryRouter, QueryIntent
from app.evidence.evidence_engine import EvidenceEngine, EvidenceSet
from app.evidence.confidence_calculator import ConfidenceCalculator
from app.intelligence.symbol_intelligence import SymbolIntelligence
from app.rag.graph_rag import GraphRAG
from app.followup.followup_generator import FollowUpGenerator


class TestPhase4GQueryMatrix:
    """Phase 4G query matrix validation tests."""
    
    @pytest.fixture
    def fastapi_repo_brain(self):
        """Create a RepositoryBrain simulating FastAPI repository."""
        return self._create_fastapi_brain()
    
    @pytest.fixture
    def spring_petclinic_repo_brain(self):
        """Create a RepositoryBrain simulating Spring PetClinic repository."""
        return self._create_spring_petclinic_brain()
    
    @pytest.fixture
    def express_repo_brain(self):
        """Create a RepositoryBrain simulating Express.js repository."""
        return self._create_express_brain()
    
    @pytest.fixture
    def fastapi_symbol_graph(self):
        """Create SymbolGraph for FastAPI-like structure."""
        return self._create_fastapi_symbol_graph()
    
    @pytest.fixture
    def spring_petclinic_symbol_graph(self):
        """Create SymbolGraph for Spring PetClinic-like structure."""
        return self._create_spring_petclinic_symbol_graph()
    
    @pytest.fixture
    def express_symbol_graph(self):
        """Create SymbolGraph for Express.js-like structure."""
        return self._create_express_symbol_graph()
    
    @pytest.fixture
    def fastapi_workflows(self, fastapi_symbol_graph):
        """Create workflows for FastAPI."""
        extractor = WorkflowExtractor("fastapi", fastapi_symbol_graph)
        return extractor.extract_all()
    
    @pytest.fixture
    def spring_petclinic_workflows(self, spring_petclinic_symbol_graph):
        """Create workflows for Spring PetClinic."""
        extractor = WorkflowExtractor("spring-petclinic", spring_petclinic_symbol_graph)
        return extractor.extract_all()
    
    @pytest.fixture
    def express_workflows(self, express_symbol_graph):
        """Create workflows for Express."""
        extractor = WorkflowExtractor("express", express_symbol_graph)
        return extractor.extract_all()
    
    def _create_fastapi_brain(self) -> RepositoryBrain:
        """Create RepositoryBrain for FastAPI."""
        # Use Mock for summary objects
        repo_summary = Mock()
        repo_summary.name = "FastAPI"
        repo_summary.description = "FastAPI framework, high performance, easy to learn, fast to code, ready for production"
        repo_summary.primary_language = "Python"
        repo_summary.technologies = ["FastAPI", "Pydantic", "Starlette", "Uvicorn", "SQLAlchemy", "Alembic"]
        repo_summary.total_files = 3139
        repo_summary.total_symbols = 5686
        repo_summary.main_directories = ["fastapi", "tests", "docs", "scripts"]
        repo_summary.entry_points = ["fastapi/main.py", "fastapi/cli.py"]
        repo_summary.confidence = 0.98
        repo_summary.evidence = ["Found FastAPI imports", "Found Pydantic models", "Found Starlette routing"]
        
        arch_summary = Mock()
        arch_summary.primary_architecture = "Layered"
        arch_summary.architecture_patterns = ["Layered", "Plugin"]
        arch_summary.layer_structure = {
            "api": ["fastapi/routing.py", "fastapi/endpoints.py"],
            "core": ["fastapi/application.py", "fastapi/dependencies.py"],
            "middleware": ["fastapi/middleware.py"],
            "openapi": ["fastapi/openapi.py"]
        }
        arch_summary.key_components = ["FastAPI", "APIRouter", "Depends", "FastAPIApp"]
        arch_summary.data_flow = ["Request → Router → Endpoint → Dependency → Response"]
        arch_summary.confidence = 0.95
        arch_summary.evidence = ["Layered directory structure", "Clear separation of concerns"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 1184
        api_summary.frameworks = ["FastAPI", "Starlette"]
        api_summary.endpoint_categories = {"core": 200, "routing": 300, "dependencies": 150, "openapi": 100, "test": 434}
        api_summary.authentication_methods = ["OAuth2", "APIKey", "HTTPBasic", "HTTPDigest"]
        api_summary.base_paths = ["/"]
        api_summary.key_endpoints = []
        api_summary.confidence = 0.97
        api_summary.evidence = ["Route decorators detected", "APIRouter usage"]
        
        db_summary = SimpleNamespace()
        db_summary.database_type = "PostgreSQL"
        db_summary.total_tables = 12
        db_summary.tables = [
            {"name": "users", "file": "fastapi/models/user.py"},
            {"name": "items", "file": "fastapi/models/item.py"},
        ]
        db_summary.relationships = []
        db_summary.orm_framework = "SQLAlchemy"
        db_summary.migration_system = "Alembic"
        db_summary.confidence = 0.90
        db_summary.evidence = ["SQLAlchemy models", "Alembic migrations"]
        
        # Repository summary for database reasoning
        repo_summary_detail = SimpleNamespace()
        repo_summary_detail.repositories = [
            {"name": "UserRepository", "entity": "User", "methods": ["findAll", "save", "findById"]},
            {"name": "ItemRepository", "entity": "Item", "methods": ["findAll", "save"]},
        ]
        db_summary.repositories = repo_summary_detail.repositories
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 25
        workflow_summary.workflow_types = ["Request", "Background", "CLI"]
        workflow_summary.key_workflows = []
        workflow_summary.async_patterns = ["async/await", "BackgroundTasks"]
        workflow_summary.event_systems = []
        workflow_summary.confidence = 0.85
        workflow_summary.evidence = ["BackgroundTasks usage", "CLI commands"]
        
        domain_summary = Mock()
        domain_summary.primary_domain = "Web Framework"
        domain_summary.domains = [
            {"name": "Routing", "folder": "fastapi/routing"},
            {"name": "Dependencies", "folder": "fastapi/dependencies"},
            {"name": "OpenAPI", "folder": "fastapi/openapi"},
            {"name": "Middleware", "folder": "fastapi/middleware"}
        ]
        domain_summary.domain_boundaries = {}
        domain_summary.business_entities = ["Request", "Response", "Router", "Dependency", "Model"]
        domain_summary.confidence = 0.92
        domain_summary.evidence = ["Domain-driven folder structure"]
        
        security_summary = Mock()
        security_summary.authentication_methods = ["OAuth2", "JWT", "APIKey"]
        security_summary.authorization_patterns = ["Role-Based", "Scope-Based"]
        security_summary.security_middleware = ["CORS", "TrustedHost"]
        security_summary.encryption_used = ["Passlib", "bcrypt"]
        security_summary.security_libraries = ["python-jose", "passlib"]
        security_summary.vulnerabilities_detected = []
        security_summary.confidence = 0.88
        security_summary.evidence = ["Security utilities", "OAuth2 implementation"]
        
        deploy_summary = Mock()
        deploy_summary.deployment_methods = ["Docker", "Uvicorn", "Gunicorn"]
        deploy_summary.containerization = ["Docker", "Docker Compose"]
        deploy_summary.cloud_platforms = ["AWS", "GCP", "Azure", "Heroku"]
        deploy_summary.ci_cd_systems = ["GitHub Actions"]
        deploy_summary.configuration_management = ["Environment variables", "Pydantic Settings"]
        deploy_summary.monitoring = ["Prometheus", "OpenTelemetry"]
        deploy_summary.confidence = 0.85
        deploy_summary.evidence = ["Dockerfile", "GitHub Actions workflows"]
        
        return RepositoryBrain(
            repository_id="fastapi",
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
    
    def _create_spring_petclinic_brain(self) -> RepositoryBrain:
        """Create RepositoryBrain for Spring PetClinic."""
        from types import SimpleNamespace
        
        repo_summary = Mock()
        repo_summary.name = "Spring PetClinic"
        repo_summary.description = "A sample Spring Boot application for a pet clinic"
        repo_summary.primary_language = "Java"
        repo_summary.technologies = ["Spring Boot", "Spring MVC", "Spring Data JPA", "Hibernate", "H2", "MySQL", "Thymeleaf", "Maven"]
        repo_summary.total_files = 132
        repo_summary.total_symbols = 413
        repo_summary.main_directories = ["src/main/java/org/springframework/samples/petclinic"]
        repo_summary.entry_points = ["src/main/java/org/springframework/samples/petclinic/PetClinicApplication.java"]
        repo_summary.confidence = 0.95
        repo_summary.evidence = ["Spring Boot annotations", "Maven pom.xml"]
        
        arch_summary = Mock()
        arch_summary.primary_architecture = "Layered"
        arch_summary.architecture_patterns = ["Layered", "MVC"]
        arch_summary.layer_structure = {
            "controller": ["owner", "pet", "vet", "visit"],
            "service": ["OwnerService", "PetService", "VetService", "VisitService"],
            "repository": ["OwnerRepository", "PetRepository", "VetRepository", "VisitRepository"],
            "model": ["Owner", "Pet", "Vet", "Visit", "BaseEntity"]
        }
        arch_summary.key_components = ["OwnerController", "PetController", "OwnerService", "PetService", "OwnerRepository"]
        arch_summary.data_flow = ["Controller → Service → Repository → Database"]
        arch_summary.confidence = 0.93
        arch_summary.evidence = ["Spring annotations", "Package structure"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 5
        api_summary.frameworks = ["Spring MVC", "Spring Boot"]
        api_summary.endpoint_categories = {"owner": 2, "pet": 1, "vet": 1, "visit": 1}
        api_summary.authentication_methods = ["None (sample app)"]
        api_summary.base_paths = ["/owners", "/pets", "/vets", "/visits"]
        api_summary.key_endpoints = []
        api_summary.confidence = 0.90
        api_summary.evidence = ["@GetMapping, @PostMapping annotations"]
        
        db_summary = SimpleNamespace()
        db_summary.database_type = "H2/MySQL"
        db_summary.total_tables = 8
        db_summary.tables = [
            {"name": "owners", "file": "src/main/java/org/springframework/samples/petclinic/model/Owner.java"},
            {"name": "pets", "file": "src/main/java/org/springframework/samples/petclinic/model/Pet.java"},
            {"name": "vets", "file": "src/main/java/org/springframework/samples/petclinic/model/Vet.java"},
            {"name": "visits", "file": "src/main/java/org/springframework/samples/petclinic/model/Visit.java"},
            {"name": "pet_types", "file": "src/main/java/org/springframework/samples/petclinic/model/PetType.java"},
            {"name": "specialties", "file": "src/main/java/org/springframework/samples/petclinic/model/Specialty.java"},
            {"name": "vet_specialties", "file": "src/main/java/org/springframework/samples/petclinic/model/VetSpecialty.java"},
        ]
        db_summary.relationships = [{"from": "owners", "to": "pets", "type": "one_to_many"}, {"from": "owners", "to": "visits", "type": "one_to_many"}]
        db_summary.orm_framework = "Spring Data JPA / Hibernate"
        db_summary.migration_system = "Flyway"
        db_summary.confidence = 0.92
        db_summary.evidence = ["@Entity annotations", "JpaRepository interfaces"]
        
        # Repository summary for database reasoning
        repo_summary_detail = SimpleNamespace()
        repo_summary_detail.repositories = [
            {"name": "OwnerRepository", "entity": "Owner", "methods": ["findAll", "save", "findById"]},
            {"name": "PetRepository", "entity": "Pet", "methods": ["findAll", "save"]},
            {"name": "VetRepository", "entity": "Vet", "methods": ["findAll", "save"]},
            {"name": "VisitRepository", "entity": "Visit", "methods": ["findAll", "save"]},
        ]
        db_summary.repositories = repo_summary_detail.repositories
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 8
        workflow_summary.workflow_types = ["Request", "Transaction"]
        workflow_summary.key_workflows = []
        workflow_summary.async_patterns = ["@Async", "@Transactional"]
        workflow_summary.event_systems = ["Spring Events"]
        workflow_summary.confidence = 0.85
        workflow_summary.evidence = ["@Transactional annotations", "Service layer"]
        
        domain_summary = Mock()
        domain_summary.primary_domain = "Pet Clinic Management"
        domain_summary.domains = [
            {"name": "Owner Management", "folder": "owner"},
            {"name": "Pet Management", "folder": "pet"},
            {"name": "Vet Management", "folder": "vet"},
            {"name": "Visit Management", "folder": "visit"}
        ]
        domain_summary.domain_boundaries = {}
        domain_summary.business_entities = ["Owner", "Pet", "Vet", "Visit", "PetType", "Specialty"]
        domain_summary.confidence = 0.90
        domain_summary.evidence = ["Domain-driven package structure"]
        
        security_summary = Mock()
        security_summary.authentication_methods = ["None (sample app)"]
        security_summary.authorization_patterns = ["None"]
        security_summary.security_middleware = ["Spring Security (not configured)"]
        security_summary.encryption_used = ["None"]
        security_summary.security_libraries = ["Spring Security"]
        security_summary.vulnerabilities_detected = []
        security_summary.confidence = 0.70
        security_summary.evidence = ["Spring Security dependency"]
        
        deploy_summary = Mock()
        deploy_summary.deployment_methods = ["JAR", "Docker"]
        deploy_summary.containerization = ["Docker", "Docker Compose"]
        deploy_summary.cloud_platforms = []
        deploy_summary.ci_cd_systems = ["GitHub Actions"]
        deploy_summary.configuration_management = ["application.properties", "Environment variables"]
        deploy_summary.monitoring = ["Spring Boot Actuator"]
        deploy_summary.confidence = 0.80
        deploy_summary.evidence = ["Dockerfile", "Maven build"]
        
        return RepositoryBrain(
            repository_id="spring-petclinic",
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
    
    def _create_express_brain(self) -> RepositoryBrain:
        """Create RepositoryBrain for Express.js."""
        repo_summary = Mock()
        repo_summary.name = "Express"
        repo_summary.description = "Fast, unopinionated, minimalist web framework for Node.js"
        repo_summary.primary_language = "JavaScript"
        repo_summary.technologies = ["Express.js", "Node.js", "JavaScript", "npm"]
        repo_summary.total_files = 214
        repo_summary.total_symbols = 123
        repo_summary.main_directories = ["lib", "test", "examples"]
        repo_summary.entry_points = ["lib/express.js", "bin/express"]
        repo_summary.confidence = 0.90
        repo_summary.evidence = ["Express.js core", "Middleware pattern"]
        
        arch_summary = Mock()
        arch_summary.primary_architecture = "Middleware Chain"
        arch_summary.architecture_patterns = ["Middleware", "Pipeline"]
        arch_summary.layer_structure = {
            "core": ["lib/express.js", "lib/application.js", "lib/request.js", "lib/response.js"],
            "router": ["lib/router/"],
            "middleware": ["lib/middleware/"]
        }
        arch_summary.key_components = ["Application", "Request", "Response", "Router", "Middleware"]
        arch_summary.data_flow = ["Request → Middleware Chain → Router → Handler → Response"]
        arch_summary.confidence = 0.85
        arch_summary.evidence = ["Middleware pattern", "Router separation"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 0  # Known limitation: HANDLES not implemented for JS
        api_summary.frameworks = ["Express.js"]
        api_summary.endpoint_categories = {}
        api_summary.authentication_methods = ["Custom middleware"]
        api_summary.base_paths = ["/"]
        api_summary.key_endpoints = []
        api_summary.confidence = 0.60  # Lower due to known limitation
        api_summary.evidence = ["app.use, app.get, app.post patterns (HANDLES not detected)"]
        
        db_summary = Mock()
        db_summary.database_type = "None (framework only)"
        db_summary.total_tables = 0
        db_summary.tables = []
        db_summary.relationships = []
        db_summary.orm_framework = "None"
        db_summary.migration_system = "None"
        db_summary.confidence = 0.95
        db_summary.evidence = ["No ORM in core framework"]
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 12
        workflow_summary.workflow_types = ["Request", "Middleware"]
        workflow_summary.key_workflows = []
        workflow_summary.async_patterns = ["Callbacks", "Promises", "async/await"]
        workflow_summary.event_systems = ["EventEmitter"]
        workflow_summary.confidence = 0.80
        workflow_summary.evidence = ["Middleware chain", "Error handling"]
        
        domain_summary = Mock()
        domain_summary.primary_domain = "Web Framework"
        domain_summary.domains = [
            {"name": "Core", "folder": "lib"},
            {"name": "Routing", "folder": "lib/router"},
            {"name": "Middleware", "folder": "lib/middleware"}
        ]
        domain_summary.domain_boundaries = {}
        domain_summary.business_entities = ["Application", "Request", "Response", "Router", "Middleware"]
        domain_summary.confidence = 0.85
        domain_summary.evidence = ["Framework structure"]
        
        security_summary = Mock()
        security_summary.authentication_methods = ["Custom"]
        security_summary.authorization_patterns = ["Custom"]
        security_summary.security_middleware = ["helmet (external)", "cors (external)"]
        security_summary.encryption_used = ["None (framework)"]
        security_summary.security_libraries = []
        security_summary.vulnerabilities_detected = []
        security_summary.confidence = 0.65
        security_summary.evidence = ["External middleware ecosystem"]
        
        deploy_summary = Mock()
        deploy_summary.deployment_methods = ["Node.js", "PM2", "Docker"]
        deploy_summary.containerization = ["Docker"]
        deploy_summary.cloud_platforms = ["Any Node.js platform"]
        deploy_summary.ci_cd_systems = ["GitHub Actions"]
        deploy_summary.configuration_management = ["Environment variables", "package.json"]
        deploy_summary.monitoring = ["Custom"]
        deploy_summary.confidence = 0.85
        deploy_summary.evidence = ["npm scripts", "Dockerfile"]
        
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
    
    def _create_fastapi_symbol_graph(self) -> SymbolGraph:
        """Create SymbolGraph simulating FastAPI structure."""
        graph = SymbolGraph("fastapi")
        
        # Core FastAPI components
        graph.add_node(SymbolNode(
            id="fastapi:class:fastapi.FastAPI",
            repository_id="fastapi", name="FastAPI", qualified_name="fastapi.FastAPI",
            type=SymbolType.CLASS, language="Python", file_path="fastapi/applications.py",
            line_start=1, line_end=200, documentation="FastAPI application class"
        ))
        
        graph.add_node(SymbolNode(
            id="fastapi:class:fastapi.routing.APIRouter",
            repository_id="fastapi", name="APIRouter", qualified_name="fastapi.routing.APIRouter",
            type=SymbolType.CLASS, language="Python", file_path="fastapi/routing.py",
            line_start=1, line_end=500, documentation="API Router class"
        ))
        
        graph.add_node(SymbolNode(
            id="fastapi:function:fastapi.routing.get",
            repository_id="fastapi", name="get", qualified_name="fastapi.routing.get",
            type=SymbolType.ROUTE, language="Python", file_path="fastapi/routing.py",
            line_start=100, line_end=150, signature="get(path, ...)", documentation="GET route decorator"
        ))
        
        graph.add_node(SymbolNode(
            id="fastapi:function:fastapi.routing.post",
            repository_id="fastapi", name="post", qualified_name="fastapi.routing.post",
            type=SymbolType.ROUTE, language="Python", file_path="fastapi/routing.py",
            line_start=150, line_end=200, signature="post(path, ...)", documentation="POST route decorator"
        ))
        
        # Controller
        graph.add_node(SymbolNode(
            id="fastapi:class:tests.test_items.ItemsController",
            repository_id="fastapi", name="ItemsController", qualified_name="tests.test_items.ItemsController",
            type=SymbolType.CONTROLLER, language="Python", file_path="tests/test_items.py",
            line_start=1, line_end=50, documentation="Items test controller"
        ))
        
        # Test endpoints
        graph.add_node(SymbolNode(
            id="fastapi:function:tests.test_items.read_items",
            repository_id="fastapi", name="read_items", qualified_name="tests.test_items.read_items",
            type=SymbolType.FUNCTION, language="Python", file_path="tests/test_items.py",
            line_start=10, line_end=20, signature="read_items()", documentation="Test endpoint"
        ))
        
        graph.add_node(SymbolNode(
            id="fastapi:function:tests.test_items.create_item",
            repository_id="fastapi", name="create_item", qualified_name="tests.test_items.create_item",
            type=SymbolType.FUNCTION, language="Python", file_path="tests/test_items.py",
            line_start=25, line_end=35, signature="create_item()", documentation="Create item endpoint"
        ))
        
        # HANDLES edges (API → Handler)
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:function:fastapi.routing.get",
            target_id="fastapi:function:tests.test_items.read_items",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES edge from route decorator to handler"}
        ))
        
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:function:fastapi.routing.post",
            target_id="fastapi:function:tests.test_items.create_item",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES edge from route decorator to handler"}
        ))
        
        # IMPORTS edges (FastAPI imports APIRouter)
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:fastapi.FastAPI",
            target_id="fastapi:class:fastapi.routing.APIRouter",
            edge_type=EdgeType.IMPORTS,
            metadata={"basis": "FastAPI imports APIRouter"}
        ))
        
        # Controller imports route decorators
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:tests.test_items.ItemsController",
            target_id="fastapi:function:fastapi.routing.get",
            edge_type=EdgeType.IMPORTS,
            metadata={"basis": "Controller imports route decorators"}
        ))
        
        # CALLS edges
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:fastapi.FastAPI",
            target_id="fastapi:class:fastapi.routing.APIRouter",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "FastAPI uses APIRouter"}
        ))
        
        # Controller calls service methods
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:tests.test_items.ItemsController",
            target_id="fastapi:function:tests.test_items.read_items",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Controller calls handler"}
        ))
        
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:tests.test_items.ItemsController",
            target_id="fastapi:function:tests.test_items.create_item",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Controller calls handler"}
        ))
        
        return graph
    
    def _create_spring_petclinic_symbol_graph(self) -> SymbolGraph:
        """Create SymbolGraph simulating Spring PetClinic structure."""
        graph = SymbolGraph("spring-petclinic")
        
        # Controller
        graph.add_node(SymbolNode(
            id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerController",
            repository_id="spring-petclinic", name="OwnerController", 
            qualified_name="org.springframework.samples.petclinic.owner.OwnerController",
            type=SymbolType.CONTROLLER, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java",
            line_start=1, line_end=50, documentation="Owner REST controller"
        ))
        
        # Controller methods
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerController.findOwners",
            repository_id="spring-petclinic", name="findOwners", qualified_name="org.springframework.samples.petclinic.owner.OwnerController.findOwners",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java",
            line_start=10, line_end=20, signature="findOwners()", documentation="Find owners endpoint"
        ))
        
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerController.processFindForm",
            repository_id="spring-petclinic", name="processFindForm", qualified_name="org.springframework.samples.petclinic.owner.OwnerController.processFindForm",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java",
            line_start=25, line_end=35, signature="processFindForm()", documentation="Process find form"
        ))
        
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerController.createOwner",
            repository_id="spring-petclinic", name="createOwner", qualified_name="org.springframework.samples.petclinic.owner.OwnerController.createOwner",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java",
            line_start=40, line_end=50, signature="createOwner()", documentation="Create owner endpoint"
        ))
        
        # Service
        graph.add_node(SymbolNode(
            id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            repository_id="spring-petclinic", name="OwnerService",
            qualified_name="org.springframework.samples.petclinic.owner.OwnerService",
            type=SymbolType.SERVICE, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerService.java",
            line_start=1, line_end=60, documentation="Owner business logic service"
        ))
        
        # Service methods
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerService.findAll",
            repository_id="spring-petclinic", name="findAll", qualified_name="org.springframework.samples.petclinic.owner.OwnerService.findAll",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerService.java",
            line_start=10, line_end=20, signature="findAll()", documentation="Find all owners"
        ))
        
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerService.save",
            repository_id="spring-petclinic", name="save", qualified_name="org.springframework.samples.petclinic.owner.OwnerService.save",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerService.java",
            line_start=25, line_end=35, signature="save(Owner)", documentation="Save owner"
        ))
        
        # Repository
        graph.add_node(SymbolNode(
            id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            repository_id="spring-petclinic", name="OwnerRepository",
            qualified_name="org.springframework.samples.petclinic.owner.OwnerRepository",
            type=SymbolType.REPOSITORY, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerRepository.java",
            line_start=1, line_end=20, documentation="Owner data access"
        ))
        
        # Repository methods
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerRepository.findAll",
            repository_id="spring-petclinic", name="findAll", qualified_name="org.springframework.samples.petclinic.owner.OwnerRepository.findAll",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerRepository.java",
            line_start=10, line_end=15, signature="findAll()", documentation="Find all owners"
        ))
        
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerRepository.save",
            repository_id="spring-petclinic", name="save", qualified_name="org.springframework.samples.petclinic.owner.OwnerRepository.save",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerRepository.java",
            line_start=20, line_end=25, signature="save(Owner)", documentation="Save owner"
        ))
        
        # Model
        graph.add_node(SymbolNode(
            id="spring-petclinic:class:org.springframework.samples.petclinic.model.Owner",
            repository_id="spring-petclinic", name="Owner",
            qualified_name="org.springframework.samples.petclinic.model.Owner",
            type=SymbolType.DATABASE_MODEL, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/model/Owner.java",
            line_start=1, line_end=80, documentation="Owner entity"
        ))
        
        # HANDLES edges (Controller methods → Handler) - using CALLS with HANDLES metadata for testing
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:method:OwnerController.findOwners",
            target_id="spring-petclinic:method:OwnerController.processFindForm",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES edge from @GetMapping to handler method"}
        ))
        
        # IMPORTS edges (Controller imports Service, Service imports Repository)
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerController",
            target_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            edge_type=EdgeType.IMPORTS,
            metadata={"basis": "Controller imports Service"}
        ))
        
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            target_id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            edge_type=EdgeType.IMPORTS,
            metadata={"basis": "Service imports Repository"}
        ))
        
        # CALLS edges (Controller → Service → Repository)
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerController",
            target_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Controller calls Service"}
        ))
        
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            target_id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Service calls Repository"}
        ))
        
        # Method-level CALLS edges
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:method:OwnerController.findOwners",
            target_id="spring-petclinic:method:OwnerService.findAll",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Controller method calls Service method"}
        ))
        
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:method:OwnerController.createOwner",
            target_id="spring-petclinic:method:OwnerService.save",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Controller method calls Service method"}
        ))
        
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:method:OwnerService.findAll",
            target_id="spring-petclinic:method:OwnerRepository.findAll",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Service method calls Repository method"}
        ))
        
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:method:OwnerService.save",
            target_id="spring-petclinic:method:OwnerRepository.save",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Service method calls Repository method"}
        ))
        
        # READS/WRITES edges (Repository → Model)
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            target_id="spring-petclinic:class:org.springframework.samples.petclinic.model.Owner",
            edge_type=EdgeType.READS,
            metadata={"basis": "Repository reads Owner entity"}
        ))
        
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            target_id="spring-petclinic:class:org.springframework.samples.petclinic.model.Owner",
            edge_type=EdgeType.WRITES,
            metadata={"basis": "Repository writes Owner entity"}
        ))
        
        return graph
    
    def _create_express_symbol_graph(self) -> SymbolGraph:
        """Create SymbolGraph simulating Express.js structure."""
        graph = SymbolGraph("express")
        
        # Core Express components
        graph.add_node(SymbolNode(
            id="express:class:express.Application",
            repository_id="express", name="Application", qualified_name="express.Application",
            type=SymbolType.CLASS, language="JavaScript", file_path="lib/application.js",
            line_start=1, line_end=300, documentation="Express Application"
        ))
        
        graph.add_node(SymbolNode(
            id="express:class:express.Router",
            repository_id="express", name="Router", qualified_name="express.Router",
            type=SymbolType.CLASS, language="JavaScript", file_path="lib/router/index.js",
            line_start=1, line_end=200, documentation="Express Router"
        ))
        
        graph.add_node(SymbolNode(
            id="express:function:express.Application.use",
            repository_id="express", name="use", qualified_name="express.Application.use",
            type=SymbolType.ROUTE, language="JavaScript", file_path="lib/application.js",
            line_start=50, line_end=100, signature="use(path, middleware)", documentation="Middleware registration"
        ))
        
        graph.add_node(SymbolNode(
            id="express:function:express.Application.get",
            repository_id="express", name="get", qualified_name="express.Application.get",
            type=SymbolType.ROUTE, language="JavaScript", file_path="lib/application.js",
            line_start=100, line_end=150, signature="get(path, handler)", documentation="GET route registration"
        ))
        
        graph.add_node(SymbolNode(
            id="express:function:express.Application.post",
            repository_id="express", name="post", qualified_name="express.Application.post",
            type=SymbolType.ROUTE, language="JavaScript", file_path="lib/application.js",
            line_start=150, line_end=200, signature="post(path, handler)", documentation="POST route registration"
        ))
        
        # Controller
        graph.add_node(SymbolNode(
            id="express:class:routes.users.UsersRouter",
            repository_id="express", name="UsersRouter", qualified_name="routes.users.UsersRouter",
            type=SymbolType.CONTROLLER, language="JavaScript", file_path="routes/users.js",
            line_start=1, line_end=100, documentation="Users route handler"
        ))
        
        # Route handlers
        graph.add_node(SymbolNode(
            id="express:function:routes.users.getUsers",
            repository_id="express", name="getUsers", qualified_name="routes.users.getUsers",
            type=SymbolType.FUNCTION, language="JavaScript", file_path="routes/users.js",
            line_start=10, line_end=20, signature="getUsers(req, res)", documentation="Get all users"
        ))
        
        graph.add_node(SymbolNode(
            id="express:function:routes.users.createUser",
            repository_id="express", name="createUser", qualified_name="routes.users.createUser",
            type=SymbolType.FUNCTION, language="JavaScript", file_path="routes/users.js",
            line_start=25, line_end=35, signature="createUser(req, res)", documentation="Create user"
        ))
        
        # NOTE: No HANDLES edges for Express - known limitation
        # IMPORTS edges (Application imports Router, Router imports routes)
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Application",
            target_id="express:class:express.Router",
            edge_type=EdgeType.IMPORTS,
            metadata={"basis": "Application imports Router"}
        ))
        
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Router",
            target_id="express:class:routes.users.UsersRouter",
            edge_type=EdgeType.IMPORTS,
            metadata={"basis": "Router imports user routes"}
        ))
        
        # CALLS edges
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Application",
            target_id="express:class:express.Router",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Application uses Router"}
        ))
        
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Router",
            target_id="express:class:routes.users.UsersRouter",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "Router uses user routes"}
        ))
        
        # Route handler CALLS
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:function:express.Application.get",
            target_id="express:function:routes.users.getUsers",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "GET route calls handler"}
        ))
        
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:function:express.Application.post",
            target_id="express:function:routes.users.createUser",
            edge_type=EdgeType.CALLS,
            metadata={"basis": "POST route calls handler"}
        ))
        
        return graph
    
    # =========================================================================
    # CATEGORY A: Repository Understanding
    # =========================================================================
    
    def test_category_a_fastapi_understanding(self, fastapi_repo_brain, fastapi_symbol_graph, fastapi_workflows):
        """Test repository understanding for FastAPI."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_repo_brain,
            symbol_graph=fastapi_symbol_graph,
            workflows=fastapi_workflows
        )
        
        # Test: What type of system is this?
        result = graph_rag.query("What type of system is this?")
        assert result.answer != ""
        assert result.confidence > 0.5
        assert "framework" in result.answer.lower() or "web" in result.answer.lower()
        assert result.evidence.total_evidence_count > 0
        
        # Test: What are the major domains?
        result = graph_rag.query("What are the major domains?")
        assert result.answer != ""
        assert "routing" in result.answer.lower() or "dependencies" in result.answer.lower()
        
        # Test: What architecture does it use?
        result = graph_rag.query("What architecture does it use?")
        assert result.answer != ""
        assert "layered" in result.answer.lower()
        
        # Test: What are the major modules?
        result = graph_rag.query("What are the major modules?")
        assert result.answer != ""
        
        # Test: What technologies are detected?
        result = graph_rag.query("What technologies are detected?")
        assert result.answer != ""
        assert "fastapi" in result.answer.lower()
    
    def test_category_a_spring_petclinic_understanding(self, spring_petclinic_repo_brain, spring_petclinic_symbol_graph, spring_petclinic_workflows):
        """Test repository understanding for Spring PetClinic."""
        graph_rag = GraphRAG(
            repository_brain=spring_petclinic_repo_brain,
            symbol_graph=spring_petclinic_symbol_graph,
            workflows=spring_petclinic_workflows
        )
        
        result = graph_rag.query("What type of system is this?")
        assert result.answer != ""
        assert "spring" in result.answer.lower() or "pet clinic" in result.answer.lower()
        
        result = graph_rag.query("What architecture does it use?")
        assert result.answer != ""
        assert "layered" in result.answer.lower() or "mvc" in result.answer.lower()
        
        result = graph_rag.query("What technologies are detected?")
        assert result.answer != ""
        assert "spring" in result.answer.lower()
    
    def test_category_a_express_understanding(self, express_repo_brain, express_symbol_graph, express_workflows):
        """Test repository understanding for Express.js."""
        graph_rag = GraphRAG(
            repository_brain=express_repo_brain,
            symbol_graph=express_symbol_graph,
            workflows=express_workflows
        )
        
        result = graph_rag.query("What type of system is this?")
        assert result.answer != ""
        assert "express" in result.answer.lower() or "web framework" in result.answer.lower()
        
        result = graph_rag.query("What architecture does it use?")
        assert result.answer != ""
        assert "middleware" in result.answer.lower() or "pipeline" in result.answer.lower()
    
    # =========================================================================
    # CATEGORY B: Symbol Reasoning
    # =========================================================================
    
    def test_category_b_fastapi_symbol_reasoning(self, fastapi_symbol_graph):
        """Test symbol reasoning for FastAPI."""
        symbol_intel = SymbolIntelligence(fastapi_symbol_graph)
        
        # Where is read_items implemented?
        definition = symbol_intel.find_definition("read_items")
        assert definition is not None
        assert definition.name == "read_items"
        assert "test_items.py" in definition.file_path
        
        # Who calls read_items? (HANDLES from route decorator)
        callers = symbol_intel.find_called_by("read_items")
        # Should find the route decorator that HANDLES it
        # Note: In our graph, HANDLES goes from decorator TO handler
        # So find_called_by on handler should find decorators
        
        # What depends on APIRouter? (incoming DEPENDS_ON/IMPORTS/USES edges)
        deps = symbol_intel.find_dependents("APIRouter")
        assert len(deps) > 0  # FastAPI class depends on APIRouter
    
    def test_category_b_spring_petclinic_symbol_reasoning(self, spring_petclinic_symbol_graph):
        """Test symbol reasoning for Spring PetClinic."""
        symbol_intel = SymbolIntelligence(spring_petclinic_symbol_graph)
        
        # Where is OwnerController implemented?
        definition = symbol_intel.find_definition("OwnerController")
        assert definition is not None
        assert "OwnerController" in definition.name
        
        # Who calls OwnerService? (Controller)
        callers = symbol_intel.find_called_by("OwnerService")
        assert len(callers) > 0  # OwnerController calls OwnerService
        
        # What depends on OwnerRepository? (incoming DEPENDS_ON/IMPORTS/USES edges)
        deps = symbol_intel.find_dependents("OwnerRepository")
        assert len(deps) > 0  # OwnerService depends on OwnerRepository
    
    def test_category_b_express_symbol_reasoning(self, express_symbol_graph):
        """Test symbol reasoning for Express.js."""
        symbol_intel = SymbolIntelligence(express_symbol_graph)
        
        # Where is Application implemented?
        definition = symbol_intel.find_definition("Application")
        assert definition is not None
        assert "application.js" in definition.file_path
        
        # What depends on Router? (incoming DEPENDS_ON/IMPORTS/USES edges)
        deps = symbol_intel.find_dependents("Router")
        assert len(deps) > 0  # Application depends on Router
    
    # =========================================================================
    # CATEGORY C: API Reasoning
    # =========================================================================
    
    def test_category_c_fastapi_api_reasoning(self, fastapi_repo_brain, fastapi_symbol_graph, fastapi_workflows):
        """Test API reasoning for FastAPI."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_repo_brain,
            symbol_graph=fastapi_symbol_graph,
            workflows=fastapi_workflows
        )
        
        # Which endpoint handles item reading?
        result = graph_rag.query("Which endpoint handles GET /items/")
        assert result.answer != ""
        # Should mention read_items or test_items
        
        # Where is POST /items/ implemented?
        result = graph_rag.query("Where is POST /items/ implemented?")
        assert result.answer != ""
        
        # Which handler processes item creation?
        result = graph_rag.query("Which handler processes item creation?")
        assert result.answer != ""
    
    def test_category_c_spring_petclinic_api_reasoning(self, spring_petclinic_repo_brain, spring_petclinic_symbol_graph, spring_petclinic_workflows):
        """Test API reasoning for Spring PetClinic."""
        graph_rag = GraphRAG(
            repository_brain=spring_petclinic_repo_brain,
            symbol_graph=spring_petclinic_symbol_graph,
            workflows=spring_petclinic_workflows
        )
        
        # Which endpoint handles owner creation?
        result = graph_rag.query("Which endpoint handles owner creation?")
        assert result.answer != ""
        
        # Where is GET /owners/{id} implemented?
        result = graph_rag.query("Where is GET /owners/{id} implemented?")
        assert result.answer != ""
    
    def test_category_c_express_api_reasoning(self, express_repo_brain, express_symbol_graph, express_workflows):
        """Test API reasoning for Express.js - workflow extraction now works."""
        graph_rag = GraphRAG(
            repository_brain=express_repo_brain,
            symbol_graph=express_symbol_graph,
            workflows=express_workflows
        )
        
        # Express workflow extraction now works
        result = graph_rag.query("Which endpoint handles GET /users")
        assert result.answer != ""
        # Should return workflow info or indicate no matching endpoint
        # (the mock doesn't have a /users endpoint, so it may return no match)
    
    # =========================================================================
    # CATEGORY D: Execution Flow
    # =========================================================================
    
    def test_category_d_fastapi_execution_flow(self, fastapi_symbol_graph, fastapi_workflows):
        """Test execution flow tracing for FastAPI."""
        from app.visualization.flow_visualizer import FlowVisualizer
        
        visualizer = FlowVisualizer(fastapi_symbol_graph)
        
        # Trace from route decorator to handler
        flow = visualizer.visualize_symbol_path("get", "read_items")
        assert flow is not None
        assert len(flow.nodes) >= 2
        
        # Verify correct ordering
        node_names = [n.id for n in flow.nodes]
        # get decorator should come before read_items handler
        get_idx = next((i for i, n in enumerate(node_names) if "get" in n and "routing" in n), -1)
        read_idx = next((i for i, n in enumerate(node_names) if "read_items" in n), -1)
        if get_idx >= 0 and read_idx >= 0:
            assert get_idx < read_idx  # Correct ordering
    
    def test_category_d_spring_petclinic_execution_flow(self, spring_petclinic_symbol_graph, spring_petclinic_workflows):
        """Test execution flow for Spring PetClinic."""
        from app.visualization.flow_visualizer import FlowVisualizer
        
        visualizer = FlowVisualizer(spring_petclinic_symbol_graph)
        
        # Trace Controller → Service → Repository → Model
        flow = visualizer.visualize_symbol_path("OwnerController", "Owner")
        assert flow is not None
        assert len(flow.nodes) >= 3  # Controller, Service, Repository, Model
        
        # Verify no cycles
        visited = set()
        for node in flow.nodes:
            assert node.id not in visited, f"Cycle detected: {node.id}"
            visited.add(node.id)
    
    # =========================================================================
    # CATEGORY E: Database Reasoning
    # =========================================================================
    
    def test_category_e_fastapi_database_reasoning(self, fastapi_repo_brain, fastapi_symbol_graph, fastapi_workflows):
        """Test database reasoning for FastAPI."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_repo_brain,
            symbol_graph=fastapi_symbol_graph,
            workflows=fastapi_workflows
        )
        
        # Which ORM is used?
        result = graph_rag.query("Which ORM is used?")
        assert result.answer != ""
        assert "sqlalchemy" in result.answer.lower()
        
        # Which model is involved in user operations?
        result = graph_rag.query("Which model is involved in item operations?")
        assert result.answer != ""
        
        # Which repository accesses the model?
        result = graph_rag.query("Which repository accesses the item model?")
        assert result.answer != ""
    
    def test_category_e_spring_petclinic_database_reasoning(self, spring_petclinic_repo_brain, spring_petclinic_symbol_graph, spring_petclinic_workflows):
        """Test database reasoning for Spring PetClinic."""
        graph_rag = GraphRAG(
            repository_brain=spring_petclinic_repo_brain,
            symbol_graph=spring_petclinic_symbol_graph,
            workflows=spring_petclinic_workflows
        )
        
        # Which ORM is used?
        result = graph_rag.query("Which ORM is used?")
        assert result.answer != ""
        assert "jpa" in result.answer.lower() or "hibernate" in result.answer.lower()
        
        # Which repository accesses the Owner model?
        result = graph_rag.query("Which repository accesses the Owner model?")
        assert result.answer != ""
        assert "OwnerRepository" in result.answer
    
    # =========================================================================
    # CATEGORY F: Workflow Reasoning
    # =========================================================================
    
    def test_category_f_fastapi_workflow_reasoning(self, fastapi_repo_brain, fastapi_symbol_graph, fastapi_workflows):
        """Test workflow reasoning for FastAPI."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_repo_brain,
            symbol_graph=fastapi_symbol_graph,
            workflows=fastapi_workflows
        )
        
        # Trace authentication flow
        result = graph_rag.query("Trace the authentication flow")
        assert result.answer != ""
        
        # How does a request flow?
        result = graph_rag.query("How does a request flow through the system?")
        assert result.answer != ""
        # Workflow extraction now works - should return request lifecycle workflows
        assert "workflow" in result.answer.lower() or "request" in result.answer.lower() or "controller" in result.answer.lower()
    
    def test_category_f_spring_petclinic_workflow_reasoning(self, spring_petclinic_repo_brain, spring_petclinic_symbol_graph, spring_petclinic_workflows):
        """Test workflow reasoning for Spring PetClinic."""
        graph_rag = GraphRAG(
            repository_brain=spring_petclinic_repo_brain,
            symbol_graph=spring_petclinic_symbol_graph,
            workflows=spring_petclinic_workflows
        )
        
        # Trace authentication flow (not present in sample app)
        result = graph_rag.query("Trace the authentication flow")
        assert result.answer != ""
        # Should return workflow info or indicate no auth flow found
        
        # How does owner creation flow?
        result = graph_rag.query("How does owner creation flow?")
        assert result.answer != ""
        # Workflow extraction now works - should trace Controller → Service → Repository
        assert "owner" in result.answer.lower() or "controller" in result.answer.lower() or "service" in result.answer.lower() or "repository" in result.answer.lower()
        assert "service" in result.answer.lower()
    
    # =========================================================================
    # CATEGORY G: Impact Analysis
    # =========================================================================
    
    def test_category_g_fastapi_impact_analysis(self, fastapi_symbol_graph):
        """Test impact analysis for FastAPI."""
        symbol_intel = SymbolIntelligence(fastapi_symbol_graph)
        
        # What does FastAPI depend on? (outgoing IMPORTS/DEPENDS_ON)
        deps = symbol_intel.find_dependencies("FastAPI")
        assert len(deps) > 0  # FastAPI class depends on APIRouter
        
        # What depends on APIRouter? (incoming IMPORTS/DEPENDS_ON)
        deps = symbol_intel.find_dependents("APIRouter")
        assert len(deps) > 0  # FastAPI imports APIRouter
        
        # What depends on FastAPI class? (incoming - should be empty in mock)
        deps = symbol_intel.find_dependents("FastAPI")
        # In mock, nothing imports FastAPI
    
    def test_category_g_spring_petclinic_impact_analysis(self, spring_petclinic_symbol_graph):
        """Test impact analysis for Spring PetClinic."""
        symbol_intel = SymbolIntelligence(spring_petclinic_symbol_graph)
        
        # What does OwnerService depend on? (outgoing)
        deps = symbol_intel.find_dependencies("OwnerService")
        assert len(deps) > 0  # OwnerService imports OwnerRepository
        
        # What depends on OwnerRepository? (incoming)
        deps = symbol_intel.find_dependents("OwnerRepository")
        assert len(deps) > 0  # OwnerService imports OwnerRepository
        
        # What does OwnerController depend on? (outgoing)
        deps = symbol_intel.find_dependencies("OwnerController")
        assert len(deps) > 0  # OwnerController imports OwnerService
        
        # Which APIs would be affected by changing Owner model?
        # This requires graph traversal from model up to controllers
        # Verify path exists: OwnerController → OwnerService → OwnerRepository → Owner (downstream)
        # Reverse path: Owner ← OwnerRepository ← OwnerService ← OwnerController
        path = spring_petclinic_symbol_graph.find_path(
            "spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerController",
            "spring-petclinic:class:org.springframework.samples.petclinic.model.Owner"
        )
        assert path is not None
        assert len(path) >= 3  # Controller → Service → Repository → Model


if __name__ == "__main__":
    pytest.main([__file__, "-v"])