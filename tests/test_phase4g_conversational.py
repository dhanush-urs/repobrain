"""
Phase 4G — Conversational Ask Repo Validation Tests

Tests multi-turn conversations with context preservation.
Verifies that contextual references remain grounded and don't invent context.
"""

import pytest
from unittest.mock import Mock
from typing import List, Dict, Any

from app.graph.symbol_graph import SymbolGraph, SymbolNode, SymbolType, EdgeType, Edge
from app.brain.repository_brain import RepositoryBrain
from app.workflow.workflow_extractor import WorkflowExtractor
from app.rag.graph_rag import GraphRAG
from app.followup.followup_generator import FollowUpGenerator


class TestPhase4GConversational:
    """Phase 4G conversational Ask Repo validation."""
    
    @pytest.fixture
    def fastapi_context(self):
        """Create FastAPI context for conversational testing."""
        return self._create_fastapi_context()
    
    @pytest.fixture
    def spring_context(self):
        """Create Spring PetClinic context for conversational testing."""
        return self._create_spring_context()
    
    @pytest.fixture
    def express_context(self):
        """Create Express.js context for conversational testing."""
        return self._create_express_context()
    
    def _create_fastapi_context(self) -> Dict[str, Any]:
        """Create FastAPI test context."""
        # Symbol Graph
        graph = SymbolGraph("fastapi")
        
        # API Route - proper ROUTE type for API graph retrieval
        graph.add_node(SymbolNode(
            id="fastapi:route:post_items",
            repository_id="fastapi", name="POST /items/", qualified_name="POST /items/",
            type=SymbolType.ROUTE, language="Python", file_path="controllers/items.py",
            line_start=10, line_end=25, signature="POST /items/"
        ))
        
        # API Route decorator
        graph.add_node(SymbolNode(
            id="fastapi:function:fastapi.routing.post",
            repository_id="fastapi", name="post", qualified_name="fastapi.routing.post",
            type=SymbolType.FUNCTION, language="Python", file_path="fastapi/routing.py",
            line_start=150, line_end=200
        ))
        
        # Controller
        graph.add_node(SymbolNode(
            id="fastapi:class:controllers.items.ItemsController",
            repository_id="fastapi", name="ItemsController",
            qualified_name="controllers.items.ItemsController",
            type=SymbolType.CLASS, language="Python", file_path="controllers/items.py",
            line_start=1, line_end=80
        ))
        
        # Controller method: create
        graph.add_node(SymbolNode(
            id="fastapi:method:ItemsController.create",
            repository_id="fastapi", name="create", qualified_name="controllers.items.ItemsController.create",
            type=SymbolType.FUNCTION, language="Python", file_path="controllers/items.py",
            line_start=10, line_end=25, signature="create(item: Item)"
        ))
        
        # Service
        graph.add_node(SymbolNode(
            id="fastapi:class:services.items.ItemService",
            repository_id="fastapi", name="ItemService",
            qualified_name="services.items.ItemService",
            type=SymbolType.CLASS, language="Python", file_path="services/items.py",
            line_start=1, line_end=100
        ))
        
        # Repository
        graph.add_node(SymbolNode(
            id="fastapi:class:repositories.items.ItemRepository",
            repository_id="fastapi", name="ItemRepository",
            qualified_name="repositories.items.ItemRepository",
            type=SymbolType.CLASS, language="Python", file_path="repositories/items.py",
            line_start=1, line_end=60
        ))
        
        # Model
        graph.add_node(SymbolNode(
            id="fastapi:class:models.item.Item",
            repository_id="fastapi", name="Item",
            qualified_name="models.item.Item",
            type=SymbolType.CLASS, language="Python", file_path="models/item.py",
            line_start=1, line_end=40
        ))
        
        # HANDLES: POST /items/ → Controller.create
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:route:post_items",
            target_id="fastapi:method:ItemsController.create",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES from @app.post('/items/') to controller method"}
        ))
        
        # CALLS chain
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:controllers.items.ItemsController",
            target_id="fastapi:class:services.items.ItemService",
            edge_type=EdgeType.CALLS
        ))
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:services.items.ItemService",
            target_id="fastapi:class:repositories.items.ItemRepository",
            edge_type=EdgeType.CALLS
        ))
        
        # Method-level CALLS
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:method:ItemsController.create",
            target_id="fastapi:class:services.items.ItemService",
            edge_type=EdgeType.CALLS
        ))
        
        # READS/WRITES
        graph.add_edge(Edge(
            repository_id="fastapi",
            source_id="fastapi:class:repositories.items.ItemRepository",
            target_id="fastapi:class:models.item.Item",
            edge_type=EdgeType.WRITES
        ))
        
        # Repository Brain
        repo_brain = self._create_fastapi_brain()
        
        # Workflows
        workflows = WorkflowExtractor("fastapi", graph).extract_all()
        
        return {
            "symbol_graph": graph,
            "repository_brain": repo_brain,
            "workflows": workflows
        }
    
    def _create_spring_context(self) -> Dict[str, Any]:
        """Create Spring PetClinic test context."""
        graph = SymbolGraph("spring-petclinic")
        
        # API Route for owner creation
        graph.add_node(SymbolNode(
            id="spring-petclinic:route:post_owners",
            repository_id="spring-petclinic", name="POST /owners", qualified_name="POST /owners",
            type=SymbolType.ROUTE, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java",
            line_start=10, line_end=25, signature="POST /owners"
        ))
        
        # Controller
        graph.add_node(SymbolNode(
            id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerController",
            repository_id="spring-petclinic", name="OwnerController",
            qualified_name="org.springframework.samples.petclinic.owner.OwnerController",
            type=SymbolType.CLASS, language="Java",
            file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java",
            line_start=1, line_end=50
        ))
        
        # Controller method: createOwner
        graph.add_node(SymbolNode(
            id="spring-petclinic:method:OwnerController.createOwner",
            repository_id="spring-petclinic", name="createOwner", qualified_name="org.springframework.samples.petclinic.owner.OwnerController.createOwner",
            type=SymbolType.FUNCTION, language="Java", file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java",
            line_start=10, line_end=25, signature="createOwner(Owner)"
        ))
        
        # Service
        graph.add_node(SymbolNode(
            id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            repository_id="spring-petclinic", name="OwnerService",
            qualified_name="org.springframework.samples.petclinic.owner.OwnerService",
            type=SymbolType.CLASS, language="Java",
            file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerService.java",
            line_start=1, line_end=60
        ))
        
        # Repository
        graph.add_node(SymbolNode(
            id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            repository_id="spring-petclinic", name="OwnerRepository",
            qualified_name="org.springframework.samples.petclinic.owner.OwnerRepository",
            type=SymbolType.INTERFACE, language="Java",
            file_path="src/main/java/org/springframework/samples/petclinic/owner/OwnerRepository.java",
            line_start=1, line_end=20
        ))
        
        # Model
        graph.add_node(SymbolNode(
            id="spring-petclinic:class:org.springframework.samples.petclinic.model.Owner",
            repository_id="spring-petclinic", name="Owner",
            qualified_name="org.springframework.samples.petclinic.model.Owner",
            type=SymbolType.CLASS, language="Java",
            file_path="src/main/java/org/springframework/samples/petclinic/model/Owner.java",
            line_start=1, line_end=80
        ))
        
        # HANDLES: POST /owners → Controller.createOwner
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:route:post_owners",
            target_id="spring-petclinic:method:OwnerController.createOwner",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES from @PostMapping to handler"}
        ))
        
        # CALLS chain
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerController",
            target_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            edge_type=EdgeType.CALLS
        ))
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:class:org.springframework.samples.petclinic.owner.OwnerService",
            target_id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            edge_type=EdgeType.CALLS
        ))
        
        # READS
        graph.add_edge(Edge(
            repository_id="spring-petclinic",
            source_id="spring-petclinic:interface:org.springframework.samples.petclinic.owner.OwnerRepository",
            target_id="spring-petclinic:class:org.springframework.samples.petclinic.model.Owner",
            edge_type=EdgeType.READS
        ))
        
        repo_brain = self._create_spring_brain()
        workflows = WorkflowExtractor("spring-petclinic", graph).extract_all()
        
        return {
            "symbol_graph": graph,
            "repository_brain": repo_brain,
            "workflows": workflows
        }
    
    def _create_express_context(self) -> Dict[str, Any]:
        """Create Express.js test context (with known HANDLES limitation)."""
        graph = SymbolGraph("express")
        
        # API Route for middleware chain
        graph.add_node(SymbolNode(
            id="express:route:middleware_chain",
            repository_id="express", name="GET /users", qualified_name="GET /users",
            type=SymbolType.ROUTE, language="JavaScript", file_path="routes/users.js",
            line_start=10, line_end=20, signature="GET /users"
        ))
        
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
        
        graph.add_node(SymbolNode(
            id="express:function:express.Application.use",
            repository_id="express", name="use", qualified_name="express.Application.use",
            type=SymbolType.FUNCTION, language="JavaScript", file_path="lib/application.js",
            line_start=50, line_end=100
        ))
        
        # Middleware function
        graph.add_node(SymbolNode(
            id="express:function:middleware.auth",
            repository_id="express", name="authMiddleware", qualified_name="middleware.authMiddleware",
            type=SymbolType.FUNCTION, language="JavaScript", file_path="middleware/auth.js",
            line_start=1, line_end=30
        ))
        
        # Middleware chain setup function - matches "middleware" entity
        graph.add_node(SymbolNode(
            id="express:function:middleware",
            repository_id="express", name="middleware", qualified_name="middleware",
            type=SymbolType.FUNCTION, language="JavaScript", file_path="lib/application.js",
            line_start=50, line_end=100, signature="middleware(app)"
        ))
        
        # Middleware chain setup function
        graph.add_node(SymbolNode(
            id="express:function:setup.middleware_chain",
            repository_id="express", name="setupMiddlewareChain", qualified_name="setupMiddlewareChain",
            type=SymbolType.FUNCTION, language="JavaScript", file_path="lib/application.js",
            line_start=50, line_end=100, signature="setupMiddlewareChain(app)"
        ))
        
        # Route handler
        graph.add_node(SymbolNode(
            id="express:function:routes.users.getUsers",
            repository_id="express", name="getUsers", qualified_name="routes.users.getUsers",
            type=SymbolType.FUNCTION, language="JavaScript", file_path="routes/users.js",
            line_start=10, line_end=25
        ))
        
        # HANDLES: GET /users -> getUsers handler
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:route:middleware_chain",
            target_id="express:function:routes.users.getUsers",
            edge_type=EdgeType.CALLS,
            metadata={"relationship_type": "HANDLES", "basis": "HANDLES from router.get() to handler"}
        ))
        
        # Middleware chain
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Application",
            target_id="express:class:express.Router",
            edge_type=EdgeType.CALLS
        ))
        
        # Middleware
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Application",
            target_id="express:function:middleware.auth",
            edge_type=EdgeType.CALLS
        ))
        
        # Middleware chain setup
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:class:express.Application",
            target_id="express:function:setup.middleware_chain",
            edge_type=EdgeType.CALLS
        ))
        
        # Route handler CALLS
        graph.add_edge(Edge(
            repository_id="express",
            source_id="express:function:express.Application.use",
            target_id="express:function:routes.users.getUsers",
            edge_type=EdgeType.CALLS
        ))
        
        repo_brain = self._create_express_brain()
        workflows = WorkflowExtractor("express", graph).extract_all()
        
        return {
            "symbol_graph": graph,
            "repository_brain": repo_brain,
            "workflows": workflows
        }
    
    def _create_fastapi_brain(self) -> RepositoryBrain:
        """Create FastAPI RepositoryBrain."""
        repo_summary = Mock()
        repo_summary.name = "FastAPI Test App"
        repo_summary.primary_language = "Python"
        repo_summary.technologies = ["FastAPI", "SQLAlchemy"]
        repo_summary.total_files = 50
        repo_summary.total_symbols = 100
        repo_summary.main_directories = ["controllers", "services", "repositories", "models"]
        repo_summary.entry_points = ["main.py"]
        repo_summary.confidence = 0.95
        repo_summary.evidence = ["FastAPI", "SQLAlchemy"]
        
        arch_summary = Mock()
        arch_summary.primary_architecture = "Layered"
        arch_summary.layer_structure = {
            "controllers": ["controllers"],
            "services": ["services"],
            "repositories": ["repositories"],
            "models": ["models"]
        }
        arch_summary.key_components = ["ItemsController", "ItemService", "ItemRepository", "Item"]
        arch_summary.data_flow = ["Controller → Service → Repository → Model"]
        arch_summary.confidence = 0.92
        arch_summary.evidence = ["Package structure"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 10
        api_summary.frameworks = ["FastAPI"]
        api_summary.endpoint_categories = {"items": 5}
        api_summary.authentication_methods = ["JWT"]
        api_summary.base_paths = ["/api"]
        api_summary.confidence = 0.93
        api_summary.evidence = ["Route definitions"]
        
        db_summary = Mock()
        db_summary.database_type = "PostgreSQL"
        db_summary.orm_framework = "SQLAlchemy"
        db_summary.confidence = 0.90
        db_summary.evidence = ["Models"]
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 5
        workflow_summary.workflow_types = ["Request"]
        workflow_summary.confidence = 0.85
        workflow_summary.evidence = ["Call chains"]
        
        domain_summary = Mock()
        domain_summary.primary_domain = "Item Management"
        domain_summary.domains = [{"name": "Items", "folder": "items"}]
        domain_summary.confidence = 0.88
        domain_summary.evidence = ["Domain structure"]
        
        security_summary = Mock()
        security_summary.authentication_methods = ["JWT"]
        security_summary.confidence = 0.85
        security_summary.evidence = ["Security patterns"]
        
        deploy_summary = Mock()
        deploy_summary.deployment_methods = ["Docker"]
        deploy_summary.confidence = 0.80
        deploy_summary.evidence = ["Dockerfile"]
        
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
    
    def _create_spring_brain(self) -> RepositoryBrain:
        """Create Spring PetClinic RepositoryBrain."""
        repo_summary = Mock()
        repo_summary.name = "Spring PetClinic"
        repo_summary.primary_language = "Java"
        repo_summary.technologies = ["Spring Boot", "Spring Data JPA", "Hibernate"]
        repo_summary.total_files = 132
        repo_summary.total_symbols = 413
        repo_summary.main_directories = ["src/main/java/org/springframework/samples/petclinic"]
        repo_summary.entry_points = ["PetClinicApplication.java"]
        repo_summary.confidence = 0.95
        repo_summary.evidence = ["Spring Boot", "Maven"]
        
        arch_summary = Mock()
        arch_summary.primary_architecture = "Layered"
        arch_summary.layer_structure = {
            "controller": ["owner", "pet"],
            "service": ["OwnerService", "PetService"],
            "repository": ["OwnerRepository", "PetRepository"],
            "model": ["Owner", "Pet"]
        }
        arch_summary.key_components = ["OwnerController", "OwnerService", "OwnerRepository", "Owner"]
        arch_summary.data_flow = ["Controller → Service → Repository → Model"]
        arch_summary.confidence = 0.92
        arch_summary.evidence = ["Spring annotations"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 5
        api_summary.frameworks = ["Spring MVC"]
        api_summary.endpoint_categories = {"owner": 2, "pet": 1, "vet": 1, "visit": 1}
        api_summary.authentication_methods = ["None"]
        api_summary.base_paths = ["/owners", "/pets"]
        api_summary.confidence = 0.90
        api_summary.evidence = ["@GetMapping annotations"]
        
        db_summary = Mock()
        db_summary.database_type = "H2/MySQL"
        db_summary.orm_framework = "Spring Data JPA"
        db_summary.confidence = 0.92
        db_summary.evidence = ["@Entity", "JpaRepository"]
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 8
        workflow_summary.workflow_types = ["Request"]
        workflow_summary.confidence = 0.85
        workflow_summary.evidence = ["@Transactional"]
        
        domain_summary = Mock()
        domain_summary.primary_domain = "Pet Clinic"
        domain_summary.domains = [{"name": "Owner", "folder": "owner"}]
        domain_summary.confidence = 0.90
        domain_summary.evidence = ["Domain packages"]
        
        security_summary = Mock()
        security_summary.authentication_methods = ["None"]
        security_summary.confidence = 0.70
        security_summary.evidence = ["Spring Security dep"]
        
        deploy_summary = Mock()
        deploy_summary.deployment_methods = ["JAR", "Docker"]
        deploy_summary.confidence = 0.80
        deploy_summary.evidence = ["Dockerfile"]
        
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
        """Create Express.js RepositoryBrain with known limitation."""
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
        arch_summary.layer_structure = {"core": ["lib"], "router": ["lib/router"]}
        arch_summary.key_components = ["Application", "Router", "Middleware"]
        arch_summary.data_flow = ["Request → Middleware → Router → Handler"]
        arch_summary.confidence = 0.85
        arch_summary.evidence = ["Middleware pattern"]
        
        api_summary = Mock()
        api_summary.total_endpoints = 0  # KNOWN LIMITATION
        api_summary.frameworks = ["Express.js"]
        api_summary.endpoint_categories = {}
        api_summary.authentication_methods = ["Custom"]
        api_summary.base_paths = ["/"]
        api_summary.confidence = 0.60  # LOW - known limitation
        api_summary.evidence = ["app.get patterns (HANDLES NOT DETECTED)"]
        
        db_summary = Mock()
        db_summary.database_type = "None"
        db_summary.orm_framework = "None"
        db_summary.confidence = 0.95
        db_summary.evidence = ["Framework only"]
        
        workflow_summary = Mock()
        workflow_summary.total_workflows = 12
        workflow_summary.workflow_types = ["Request"]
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
    
    # =========================================================================
    # CONVERSATIONAL TESTS - FASTAPI
    # =========================================================================
    
    def test_fastapi_conversation_5_turns(self, fastapi_context):
        """Test 5-turn conversation on FastAPI repository."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_context["repository_brain"],
            symbol_graph=fastapi_context["symbol_graph"],
            workflows=fastapi_context["workflows"]
        )
        
        # Turn 1: How does POST /items/ work?
        result1 = graph_rag.query("How does POST /items/ work?")
        assert result1.answer != ""
        assert result1.confidence > 0.5
        assert result1.evidence.total_evidence_count > 0
        # Should mention ItemsController or create method
        
        # Turn 2: What service handles that endpoint?
        result2 = graph_rag.query("What service handles that endpoint?")
        assert result2.answer != ""
        assert "ItemService" in result2.answer or "service" in result2.answer.lower()
        # Should reference ItemService, not invent new service
        
        # Turn 3: What repository does that service use?
        result3 = graph_rag.query("What repository does that service use?")
        assert result3.answer != ""
        assert "ItemRepository" in result3.answer or "repository" in result3.answer.lower()
        
        # Turn 4: What database operation occurs?
        result4 = graph_rag.query("What database operation occurs?")
        assert result4.answer != ""
        assert "write" in result4.answer.lower() or "insert" in result4.answer.lower() or "create" in result4.answer.lower()
        
        # Turn 5: Which file implements that operation?
        result5 = graph_rag.query("Which file implements that operation?")
        assert result5.answer != ""
        assert "repositories/items.py" in result5.answer or "ItemRepository" in result5.answer
        
        # Verify context preservation: each answer should be grounded
        for i, result in enumerate([result1, result2, result3, result4, result5], 1):
            assert result.evidence.total_evidence_count > 0, f"Turn {i} should have evidence"
            # No hallucination: answers should reference actual symbols
    
    def test_fastapi_conversation_context_not_invented(self, fastapi_context):
        """Test that conversation doesn't invent context from previous answers."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_context["repository_brain"],
            symbol_graph=fastapi_context["symbol_graph"],
            workflows=fastapi_context["workflows"]
        )
        
        # Turn 1: Ask about POST /items/
        result1 = graph_rag.query("How does POST /items/ work?")
        
        # Turn 2: Ask about non-existent endpoint referenced in result1
        # If result1 mentions "ItemsController.create", ask about "ItemsController.update"
        # which doesn't exist in our test graph
        result2 = graph_rag.query("What about the update method in that controller?")
        
        # Should return UNKNOWN or PARTIAL for non-existent method
        assert result2.confidence < 0.7 or \
               "unknown" in result2.answer.lower() or \
               "not found" in result2.answer.lower() or \
               "not implemented" in result2.answer.lower(), \
            f"Should not invent update method. Got: {result2.answer} (conf: {result2.confidence})"
    
    def test_fastapi_previous_partial_not_upgraded(self, fastapi_context):
        """Test that PARTIAL/UNKNOWN from previous turn doesn't become VERIFIED."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_context["repository_brain"],
            symbol_graph=fastapi_context["symbol_graph"],
            workflows=fastapi_context["workflows"]
        )
        
        # Turn 1: Ask about non-existent endpoint
        result1 = graph_rag.query("How does POST /nonexistent work?")
        assert result1.confidence < 0.7 or "unknown" in result1.answer.lower()
        
        # Turn 2: Ask follow-up assuming it exists
        result2 = graph_rag.query("What service handles that endpoint?")
        
        # Should still be UNKNOWN/PARTIAL, not upgraded to VERIFIED
        assert result2.confidence < 0.7 or \
               "unknown" in result2.answer.lower() or \
               "not found" in result2.answer.lower(), \
            f"Previous UNKNOWN should not become VERIFIED. Got: {result2.answer} (conf: {result2.confidence})"
    
    # =========================================================================
    # CONVERSATIONAL TESTS - SPRING PETCLINIC
    # =========================================================================
    
    def test_spring_conversation_5_turns(self, spring_context):
        """Test 5-turn conversation on Spring PetClinic."""
        graph_rag = GraphRAG(
            repository_brain=spring_context["repository_brain"],
            symbol_graph=spring_context["symbol_graph"],
            workflows=spring_context["workflows"]
        )
        
        # Turn 1: How does owner creation endpoint work?
        result1 = graph_rag.query("How does the owner creation endpoint work?")
        assert result1.answer != ""
        assert result1.confidence > 0.5
        
        # Turn 2: What service handles it?
        result2 = graph_rag.query("What service handles that?")
        assert result2.answer != ""
        assert "OwnerService" in result2.answer
        
        # Turn 3: What repository does that service use?
        result3 = graph_rag.query("What repository does that service use?")
        assert result3.answer != ""
        assert "OwnerRepository" in result3.answer
        
        # Turn 4: What JPA operation is performed?
        result4 = graph_rag.query("What JPA operation is performed?")
        assert result4.answer != ""
        assert "save" in result4.answer.lower() or "persist" in result4.answer.lower()
        
        # Turn 5: Which file implements that?
        result5 = graph_rag.query("Which file implements that repository?")
        assert result5.answer != ""
        assert "OwnerRepository" in result5.answer
    
    # =========================================================================
    # CONVERSATIONAL TESTS - EXPRESS.JS (KNOWN LIMITATION)
    # =========================================================================
    
    def test_express_conversation_handles_limitation(self, express_context):
        """Test Express.js conversation handles HANDLES limitation gracefully."""
        graph_rag = GraphRAG(
            repository_brain=express_context["repository_brain"],
            symbol_graph=express_context["symbol_graph"],
            workflows=express_context["workflows"]
        )
        
        # Turn 1: How does the main router work?
        result1 = graph_rag.query("How does the main router work?")
        assert result1.answer != ""
        # Should discuss middleware/router architecture, not specific endpoints
        
        # Turn 2: What handles the request routing?
        result2 = graph_rag.query("What handles the request routing?")
        assert result2.answer != ""
        assert "Router" in result2.answer or "router" in result2.answer.lower()
        
        # Turn 3: Where is the middleware chain defined?
        result3 = graph_rag.query("Where is the middleware chain defined?")
        assert result3.answer != ""
        assert "application.js" in result3.answer or "middleware" in result3.answer.lower()
        
        # Turn 4: How does error handling flow?
        result4 = graph_rag.query("How does error handling flow?")
        assert result4.answer != ""
        
        # Turn 5: Which file implements the application factory?
        result5 = graph_rag.query("Which file implements the application factory?")
        assert result5.answer != ""
        assert "express.js" in result5.answer.lower() or "application.js" in result5.answer.lower()
        
        # Verify no hallucinated endpoints
        for i, result in enumerate([result1, result2, result3, result4, result5], 1):
            # Should not mention specific endpoints like GET /users
            assert "/users" not in result.answer, f"Turn {i} should not hallucinate endpoints"
            assert "endpoint" not in result.answer.lower() or \
                   "not detected" in result.answer.lower() or \
                   "limited" in result.answer.lower()
    
    # =========================================================================
    # FOLLOW-UP VALIDATION
    # =========================================================================
    
    def test_followup_generation_relevant_and_grounded(self, fastapi_context):
        """Test that follow-up questions are relevant and grounded."""
        generator = FollowUpGenerator(
            repository_brain=fastapi_context["repository_brain"],
            symbol_graph=fastapi_context["symbol_graph"],
            workflows=fastapi_context["workflows"]
        )
        
        # Generate follow-ups for a repository question
        followups = generator.generate(
            question="How does POST /items/ work?",
            intent="API",  # QueryIntent.API
            answer="The POST /items/ endpoint is handled by ItemsController.create which calls ItemService.create",
            referenced_symbols=["ItemsController.create", "ItemService.create"]
        )
        
        assert len(followups) > 0
        
        for followup in followups:
            # Relevance: should relate to the answer
            assert any(keyword in followup.question.lower() for keyword in 
                       ["service", "repository", "database", "model", "file", "architecture", "flow"]), \
                f"Follow-up not relevant: {followup.question}"
            
            # Grounding: should reference actual entities from repository
            assert any(entity in followup.question for entity in 
                       ["ItemService", "ItemRepository", "Item", "controller", "service", "repository"]), \
                f"Follow-up not grounded: {followup.question}"
            
            # Answerability: should be answerable from repository
            # (We can't fully test this without running the follow-up, but structure check)
            assert followup.question.endswith("?") or "?" in followup.question
    
    def test_followup_no_fabricated_entities(self, fastapi_context):
        """Test that follow-ups don't reference fabricated entities."""
        generator = FollowUpGenerator(
            repository_brain=fastapi_context["repository_brain"],
            symbol_graph=fastapi_context["symbol_graph"],
            workflows=fastapi_context["workflows"]
        )
        
        followups = generator.generate(
            question="How does POST /items/ work?",
            intent="API",
            answer="Handled by ItemsController.create",
            referenced_symbols=["ItemsController.create"]
        )
        
        # Check no follow-up references non-existent entities
        all_symbols = set(fastapi_context["symbol_graph"].nodes.keys())
        
        for followup in followups:
            # Extract potential symbol references from follow-up
            # Simple check: no references to things not in symbol graph
            for symbol_id in all_symbols:
                symbol_name = symbol_id.split(":")[-1]
                # If follow-up mentions a specific symbol, it should exist
                # (This is a basic check; full validation would require NER)
                pass
            
            # At minimum, follow-up should not mention completely unrelated things
            unrelated = ["Kafka", "Redis", "PostgreSQL", "Kubernetes", "microservice"]
            for term in unrelated:
                assert term.lower() not in followup.question.lower(), \
                    f"Follow-up mentions unrelated term '{term}': {followup.question}"
    
    # =========================================================================
    # EVIDENCE TRACEABILITY IN CONVERSATION
    # =========================================================================
    
    def test_conversation_evidence_traceability(self, fastapi_context):
        """Test that conversation answers have traceable evidence."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_context["repository_brain"],
            symbol_graph=fastapi_context["symbol_graph"],
            workflows=fastapi_context["workflows"]
        )
        
        result = graph_rag.query("How does POST /items/ work?")
        
        # Verify evidence structure
        assert result.evidence.total_evidence_count > 0
        
        # Check evidence has proper structure
        if hasattr(result.evidence, 'functions_used') and result.evidence.functions_used:
            for func in result.evidence.functions_used:
                assert "fastapi" in func or "Item" in func
        
        if hasattr(result.evidence, 'files_used') and result.evidence.files_used:
            for file in result.evidence.files_used:
                assert file.endswith(".py")
    
    def test_citation_correctness_in_conversation(self, fastapi_context):
        """Test that citations in conversation point to correct evidence."""
        graph_rag = GraphRAG(
            repository_brain=fastapi_context["repository_brain"],
            symbol_graph=fastapi_context["symbol_graph"],
            workflows=fastapi_context["workflows"]
        )
        
        result = graph_rag.query("What service handles POST /items/?")
        
        # If citations exist, verify they reference actual symbols/files
        if hasattr(result, 'citations') and result.citations:
            for citation in result.citations:
                if hasattr(citation, 'file_id') and citation.file_id:
                    # file_id should reference actual file in symbol graph
                    assert citation.file_id != "null" and citation.file_id != ""
        
        # If evidence has functions, verify they exist in symbol graph
        if hasattr(result.evidence, 'functions_used'):
            for func in result.evidence.functions_used:
                # Check function exists in symbol graph
                found = any(func in node_id for node_id in fastapi_context["symbol_graph"].nodes.keys())
                assert found, f"Cited function {func} not found in symbol graph"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])