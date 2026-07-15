"""
repository_brain.py — Repository Brain for persistent intelligence summaries.

Generates and stores comprehensive repository summaries during indexing:
- Repository Summary
- Architecture Summary
- API Summary
- Database Summary
- Workflow Summary
- Domain Summary
- Security Summary
- Deployment Summary

Each summary is generated from structured data (Symbol Graph, folder hierarchy,
import graph, dependency graph, database schema, API graph, configuration files)
rather than README alone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from pathlib import Path
import json

from app.graph.symbol_graph import SymbolGraph, SymbolType, EdgeType

logger = __import__("logging").getLogger(__name__)


@dataclass
class RepositorySummary:
    """High-level repository summary."""
    repository_id: str
    name: str
    description: str
    primary_language: str
    technologies: List[str]
    total_files: int
    total_symbols: int
    main_directories: List[str]
    entry_points: List[str]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "name": self.name,
            "description": self.description,
            "primary_language": self.primary_language,
            "technologies": self.technologies,
            "total_files": self.total_files,
            "total_symbols": self.total_symbols,
            "main_directories": self.main_directories,
            "entry_points": self.entry_points,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class ArchitectureSummary:
    """Architecture pattern and structure summary."""
    repository_id: str
    primary_architecture: str
    architecture_patterns: List[str]
    layer_structure: Dict[str, List[str]]
    key_components: List[str]
    data_flow: List[str]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "primary_architecture": self.primary_architecture,
            "architecture_patterns": self.architecture_patterns,
            "layer_structure": self.layer_structure,
            "key_components": self.key_components,
            "data_flow": self.data_flow,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class APISummary:
    """API endpoints and structure summary."""
    repository_id: str
    total_endpoints: int
    frameworks: List[str]
    endpoint_categories: Dict[str, int]
    authentication_methods: List[str]
    base_paths: List[str]
    key_endpoints: List[Dict[str, Any]]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "total_endpoints": self.total_endpoints,
            "frameworks": self.frameworks,
            "endpoint_categories": self.endpoint_categories,
            "authentication_methods": self.authentication_methods,
            "base_paths": self.base_paths,
            "key_endpoints": self.key_endpoints,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class DatabaseSummary:
    """Database schema and structure summary."""
    repository_id: str
    database_type: str
    total_tables: int
    tables: List[Dict[str, Any]]
    relationships: List[Dict[str, Any]]
    orm_framework: Optional[str]
    migration_system: Optional[str]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "database_type": self.database_type,
            "total_tables": self.total_tables,
            "tables": self.tables,
            "relationships": self.relationships,
            "orm_framework": self.orm_framework,
            "migration_system": self.migration_system,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class WorkflowSummary:
    """Execution flows and workflows summary."""
    repository_id: str
    total_workflows: int
    workflow_types: List[str]
    key_workflows: List[Dict[str, Any]]
    async_patterns: List[str]
    event_systems: List[str]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "total_workflows": self.total_workflows,
            "workflow_types": self.workflow_types,
            "key_workflows": self.key_workflows,
            "async_patterns": self.async_patterns,
            "event_systems": self.event_systems,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class DomainSummary:
    """Business domain summary."""
    repository_id: str
    primary_domain: str
    domains: List[Dict[str, Any]]
    domain_boundaries: Dict[str, List[str]]
    business_entities: List[str]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "primary_domain": self.primary_domain,
            "domains": self.domains,
            "domain_boundaries": self.domain_boundaries,
            "business_entities": self.business_entities,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class SecuritySummary:
    """Security mechanisms summary."""
    repository_id: str
    authentication_methods: List[str]
    authorization_patterns: List[str]
    security_middleware: List[str]
    encryption_used: List[str]
    security_libraries: List[str]
    vulnerabilities_detected: List[str]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "authentication_methods": self.authentication_methods,
            "authorization_patterns": self.authorization_patterns,
            "security_middleware": self.security_middleware,
            "encryption_used": self.encryption_used,
            "security_libraries": self.security_libraries,
            "vulnerabilities_detected": self.vulnerabilities_detected,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class DeploymentSummary:
    """Deployment and infrastructure summary."""
    repository_id: str
    deployment_methods: List[str]
    containerization: List[str]
    cloud_platforms: List[str]
    ci_cd_systems: List[str]
    configuration_management: List[str]
    monitoring: List[str]
    confidence: float
    evidence: List[str]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "deployment_methods": self.deployment_methods,
            "containerization": self.containerization,
            "cloud_platforms": self.cloud_platforms,
            "ci_cd_systems": self.ci_cd_systems,
            "configuration_management": self.configuration_management,
            "monitoring": self.monitoring,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass
class RepositoryBrain:
    """Complete repository brain containing all summaries."""
    repository_id: str
    repository_summary: RepositorySummary
    architecture_summary: ArchitectureSummary
    api_summary: APISummary
    database_summary: DatabaseSummary
    workflow_summary: WorkflowSummary
    domain_summary: DomainSummary
    security_summary: SecuritySummary
    deployment_summary: DeploymentSummary
    generated_at: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "repository_summary": self.repository_summary.to_dict(),
            "architecture_summary": self.architecture_summary.to_dict(),
            "api_summary": self.api_summary.to_dict(),
            "database_summary": self.database_summary.to_dict(),
            "workflow_summary": self.workflow_summary.to_dict(),
            "domain_summary": self.domain_summary.to_dict(),
            "security_summary": self.security_summary.to_dict(),
            "deployment_summary": self.deployment_summary.to_dict(),
            "generated_at": self.generated_at,
        }


class RepositoryBrainGenerator:
    """
    Generates Repository Brain from Symbol Graph and repository structure.
    
    Uses multiple data sources:
    - Symbol Graph (symbols, relationships)
    - Folder hierarchy
    - Import graph
    - Dependency graph
    - Database schema
    - API graph
    - Configuration files
    - README
    """
    
    def __init__(self, repository_id: str, repository_path: Path):
        self.repository_id = repository_id
        self.repository_path = repository_path
        self.symbol_graph: Optional[SymbolGraph] = None
        self.folder_structure: Dict[str, List[str]] = {}
        self.config_files: Dict[str, str] = {}
        self.evidence: List[str] = []
    
    def generate(
        self,
        symbol_graph: SymbolGraph,
        folder_structure: Dict[str, List[str]],
        config_files: Dict[str, str]
    ) -> RepositoryBrain:
        """Generate complete Repository Brain."""
        self.symbol_graph = symbol_graph
        self.folder_structure = folder_structure
        self.config_files = config_files
        self.evidence = []
        
        # Generate all summaries
        repository_summary = self._generate_repository_summary()
        architecture_summary = self._generate_architecture_summary()
        api_summary = self._generate_api_summary()
        database_summary = self._generate_database_summary()
        workflow_summary = self._generate_workflow_summary()
        domain_summary = self._generate_domain_summary()
        security_summary = self._generate_security_summary()
        deployment_summary = self._generate_deployment_summary()
        
        brain = RepositoryBrain(
            repository_id=self.repository_id,
            repository_summary=repository_summary,
            architecture_summary=architecture_summary,
            api_summary=api_summary,
            database_summary=database_summary,
            workflow_summary=workflow_summary,
            domain_summary=domain_summary,
            security_summary=security_summary,
            deployment_summary=deployment_summary,
            generated_at=self._get_timestamp(),
        )
        
        return brain
    
    def _generate_repository_summary(self) -> RepositorySummary:
        """Generate high-level repository summary."""
        stats = self.symbol_graph.get_statistics()
        
        # Extract technologies from config files
        technologies = self._extract_technologies()
        
        # Find entry points
        entry_points = self._find_entry_points()
        
        # Get main directories
        main_directories = list(self.folder_structure.keys())
        
        return RepositorySummary(
            repository_id=self.repository_id,
            name=self.repository_path.name,
            description=self._extract_description(),
            primary_language=self._get_primary_language(stats),
            technologies=technologies,
            total_files=self._count_total_files(),
            total_symbols=stats["total_nodes"],
            main_directories=main_directories,
            entry_points=entry_points,
            confidence=self._calculate_confidence([len(technologies), len(entry_points)]),
            evidence=self.evidence.copy(),
        )
    
    def _generate_architecture_summary(self) -> ArchitectureSummary:
        """Generate architecture pattern summary."""
        # Detect architecture from folder structure
        architecture_patterns = self._detect_architecture_patterns()
        primary_architecture = architecture_patterns[0] if architecture_patterns else "Unknown"
        
        # Build layer structure
        layer_structure = self._build_layer_structure()
        
        # Identify key components
        key_components = self._identify_key_components()
        
        # Trace data flow
        data_flow = self._trace_data_flow()
        
        return ArchitectureSummary(
            repository_id=self.repository_id,
            primary_architecture=primary_architecture,
            architecture_patterns=architecture_patterns,
            layer_structure=layer_structure,
            key_components=key_components,
            data_flow=data_flow,
            confidence=self._calculate_confidence([len(architecture_patterns), len(layer_structure)]),
            evidence=self.evidence.copy(),
        )
    
    def _generate_api_summary(self) -> APISummary:
        """Generate API endpoints summary."""
        # Extract route symbols
        route_nodes = self.symbol_graph.get_nodes_by_type(SymbolType.ROUTE)
        
        # Group by framework
        frameworks = self._extract_api_frameworks()
        
        # Categorize endpoints
        endpoint_categories = self._categorize_endpoints(route_nodes)
        
        # Find authentication
        authentication_methods = self._find_authentication_methods()
        
        # Get base paths
        base_paths = self._extract_base_paths()
        
        # Key endpoints
        key_endpoints = self._extract_key_endpoints(route_nodes)
        
        return APISummary(
            repository_id=self.repository_id,
            total_endpoints=len(route_nodes),
            frameworks=frameworks,
            endpoint_categories=endpoint_categories,
            authentication_methods=authentication_methods,
            base_paths=base_paths,
            key_endpoints=key_endpoints,
            confidence=self._calculate_confidence([len(route_nodes), len(frameworks)]),
            evidence=self.evidence.copy(),
        )
    
    def _generate_database_summary(self) -> DatabaseSummary:
        """Generate database schema summary."""
        # Extract database model symbols
        model_nodes = self.symbol_graph.get_nodes_by_type(SymbolType.DATABASE_MODEL)
        
        # Detect database type
        database_type = self._detect_database_type()
        
        # Extract table information
        tables = self._extract_table_info(model_nodes)
        
        # Extract relationships
        relationships = self._extract_relationships()
        
        # Detect ORM
        orm_framework = self._detect_orm_framework()
        
        # Detect migration system
        migration_system = self._detect_migration_system()
        
        return DatabaseSummary(
            repository_id=self.repository_id,
            database_type=database_type,
            total_tables=len(tables),
            tables=tables,
            relationships=relationships,
            orm_framework=orm_framework,
            migration_system=migration_system,
            confidence=self._calculate_confidence([len(tables), database_type != "Unknown"]),
            evidence=self.evidence.copy(),
        )
    
    def _generate_workflow_summary(self) -> WorkflowSummary:
        """Generate execution flows summary."""
        # Extract workflow patterns from symbol graph
        workflow_types = self._detect_workflow_types()
        
        # Extract key workflows
        key_workflows = self._extract_key_workflows()
        
        # Detect async patterns
        async_patterns = self._detect_async_patterns()
        
        # Detect event systems
        event_systems = self._detect_event_systems()
        
        return WorkflowSummary(
            repository_id=self.repository_id,
            total_workflows=len(key_workflows),
            workflow_types=workflow_types,
            key_workflows=key_workflows,
            async_patterns=async_patterns,
            event_systems=event_systems,
            confidence=self._calculate_confidence([len(key_workflows), len(workflow_types)]),
            evidence=self.evidence.copy(),
        )
    
    def _generate_domain_summary(self) -> DomainSummary:
        """Generate business domain summary."""
        # Detect domains from folder structure and symbols
        domains = self._detect_domains()
        primary_domain = domains[0]["name"] if domains else "Unknown"
        
        # Build domain boundaries
        domain_boundaries = self._build_domain_boundaries()
        
        # Extract business entities
        business_entities = self._extract_business_entities()
        
        return DomainSummary(
            repository_id=self.repository_id,
            primary_domain=primary_domain,
            domains=domains,
            domain_boundaries=domain_boundaries,
            business_entities=business_entities,
            confidence=self._calculate_confidence([len(domains), len(business_entities)]),
            evidence=self.evidence.copy(),
        )
    
    def _generate_security_summary(self) -> SecuritySummary:
        """Generate security mechanisms summary."""
        # Detect authentication methods
        authentication_methods = self._detect_authentication_methods()
        
        # Detect authorization patterns
        authorization_patterns = self._detect_authorization_patterns()
        
        # Detect security middleware
        security_middleware = self._detect_security_middleware()
        
        # Detect encryption
        encryption_used = self._detect_encryption()
        
        # Detect security libraries
        security_libraries = self._detect_security_libraries()
        
        return SecuritySummary(
            repository_id=self.repository_id,
            authentication_methods=authentication_methods,
            authorization_patterns=authorization_patterns,
            security_middleware=security_middleware,
            encryption_used=encryption_used,
            security_libraries=security_libraries,
            vulnerabilities_detected=[],  # Would be filled by security scanner
            confidence=self._calculate_confidence([len(authentication_methods), len(security_libraries)]),
            evidence=self.evidence.copy(),
        )
    
    def _generate_deployment_summary(self) -> DeploymentSummary:
        """Generate deployment and infrastructure summary."""
        # Detect deployment methods
        deployment_methods = self._detect_deployment_methods()
        
        # Detect containerization
        containerization = self._detect_containerization()
        
        # Detect cloud platforms
        cloud_platforms = self._detect_cloud_platforms()
        
        # Detect CI/CD systems
        ci_cd_systems = self._detect_ci_cd_systems()
        
        # Detect configuration management
        configuration_management = self._detect_configuration_management()
        
        # Detect monitoring
        monitoring = self._detect_monitoring()
        
        return DeploymentSummary(
            repository_id=self.repository_id,
            deployment_methods=deployment_methods,
            containerization=containerization,
            cloud_platforms=cloud_platforms,
            ci_cd_systems=ci_cd_systems,
            configuration_management=configuration_management,
            monitoring=monitoring,
            confidence=self._calculate_confidence([len(deployment_methods), len(containerization)]),
            evidence=self.evidence.copy(),
        )
    
    # Helper methods for extraction
    
    def _extract_technologies(self) -> List[str]:
        """Extract technologies from config files and symbol graph."""
        technologies = []
        
        # Check package.json
        if "package.json" in self.config_files:
            self.evidence.append("Found package.json")
            try:
                data = json.loads(self.config_files["package.json"])
                deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
                for dep in deps:
                    if dep in ["react", "next", "vue", "angular", "express", "fastify"]:
                        technologies.append(dep.capitalize())
            except:
                pass
        
        # Check requirements.txt
        if "requirements.txt" in self.config_files:
            self.evidence.append("Found requirements.txt")
            content = self.config_files["requirements.txt"]
            if "django" in content.lower():
                technologies.append("Django")
            if "fastapi" in content.lower():
                technologies.append("FastAPI")
            if "flask" in content.lower():
                technologies.append("Flask")
        
        # Check go.mod
        if "go.mod" in self.config_files:
            self.evidence.append("Found go.mod")
            technologies.append("Go")
        
        return technologies
    
    def _extract_description(self) -> str:
        """Extract repository description from README."""
        readme_path = self.repository_path / "README.md"
        if readme_path.exists():
            try:
                content = readme_path.read_text()
                first_line = content.split("\n")[0]
                return first_line if first_line and not first_line.startswith("#") else "No description available"
            except:
                pass
        return "No description available"
    
    def _get_primary_language(self, stats: Dict[str, Any]) -> str:
        """Get primary language from symbol graph statistics."""
        lang_dist = stats.get("languages", {})
        if lang_dist:
            return max(lang_dist.items(), key=lambda x: x[1])[0]
        return "Unknown"
    
    def _find_entry_points(self) -> List[str]:
        """Find application entry points."""
        entry_points = []
        
        # Common entry point files
        common_entries = ["main.py", "main.go", "index.js", "app.py", "server.py"]
        for entry in common_entries:
            if (self.repository_path / entry).exists():
                entry_points.append(entry)
                self.evidence.append(f"Found entry point: {entry}")
        
        # Check for route symbols
        route_nodes = self.symbol_graph.get_nodes_by_type(SymbolType.ROUTE)
        if route_nodes:
            entry_points.extend([node.name for node in route_nodes[:5]])
        
        return entry_points
    
    def _count_total_files(self) -> int:
        """Count total source files."""
        count = 0
        for files in self.folder_structure.values():
            count += len(files)
        return count
    
    def _detect_architecture_patterns(self) -> List[str]:
        """Detect architecture patterns from folder structure."""
        patterns = []
        
        folders = list(self.folder_structure.keys())
        
        # Layered architecture
        if any(folder in folders for folder in ["controllers", "services", "repositories", "models"]):
            patterns.append("Layered")
            self.evidence.append("Detected layered architecture from folder structure")
        
        # Hexagonal/Clean architecture
        if any(folder in folders for folder in ["domain", "application", "infrastructure", "interfaces"]):
            patterns.append("Hexagonal")
            self.evidence.append("Detected hexagonal architecture from folder structure")
        
        # Microservices
        if any("service" in folder.lower() for folder in folders):
            patterns.append("Microservices")
            self.evidence.append("Detected microservices architecture from folder structure")
        
        return patterns if patterns else ["Unknown"]
    
    def _build_layer_structure(self) -> Dict[str, List[str]]:
        """Build layer structure from folder hierarchy."""
        layers = {}
        
        for folder, files in self.folder_structure.items():
            if "controller" in folder.lower():
                layers.setdefault("controllers", []).append(folder)
            elif "service" in folder.lower():
                layers.setdefault("services", []).append(folder)
            elif "repository" in folder.lower() or "model" in folder.lower():
                layers.setdefault("data", []).append(folder)
            elif "util" in folder.lower() or "helper" in folder.lower():
                layers.setdefault("utils", []).append(folder)
        
        return layers
    
    def _identify_key_components(self) -> List[str]:
        """Identify key components from symbol graph."""
        components = []
        
        # Get controllers
        controllers = self.symbol_graph.get_nodes_by_type(SymbolType.CONTROLLER)
        components.extend([c.name for c in controllers[:5]])
        
        # Get services
        services = self.symbol_graph.get_nodes_by_type(SymbolType.SERVICE)
        components.extend([s.name for s in services[:5]])
        
        return components
    
    def _trace_data_flow(self) -> List[str]:
        """Trace typical data flow from symbol graph."""
        flow = []
        
        # Look for Controller -> Service -> Repository pattern
        controllers = self.symbol_graph.get_nodes_by_type(SymbolType.CONTROLLER)
        if controllers:
            flow.append("Controllers handle HTTP requests")
            
            services = self.symbol_graph.get_nodes_by_type(SymbolType.SERVICE)
            if services:
                flow.append("Services contain business logic")
                
                repositories = self.symbol_graph.get_nodes_by_type(SymbolType.REPOSITORY)
                if repositories:
                    flow.append("Repositories handle data access")
        
        return flow if flow else ["Data flow not detected"]
    
    def _extract_api_frameworks(self) -> List[str]:
        """Extract API frameworks from config and symbols."""
        frameworks = []
        
        # Check package.json
        if "package.json" in self.config_files:
            content = self.config_files["package.json"]
            if "express" in content:
                frameworks.append("Express")
            if "fastify" in content:
                frameworks.append("Fastify")
            if "nestjs" in content:
                frameworks.append("NestJS")
        
        # Check requirements.txt
        if "requirements.txt" in self.config_files:
            content = self.config_files["requirements.txt"]
            if "fastapi" in content:
                frameworks.append("FastAPI")
            if "django" in content:
                frameworks.append("Django")
            if "flask" in content:
                frameworks.append("Flask")
        
        return frameworks
    
    def _categorize_endpoints(self, route_nodes: List) -> Dict[str, int]:
        """Categorize endpoints by type."""
        categories = {}
        
        for node in route_nodes:
            # Simple categorization based on path
            path = node.name.lower()
            if "auth" in path or "login" in path:
                categories["authentication"] = categories.get("authentication", 0) + 1
            elif "user" in path:
                categories["users"] = categories.get("users", 0) + 1
            elif "admin" in path:
                categories["admin"] = categories.get("admin", 0) + 1
            else:
                categories["other"] = categories.get("other", 0) + 1
        
        return categories
    
    def _find_authentication_methods(self) -> List[str]:
        """Find authentication methods."""
        methods = []
        
        # Check for JWT
        for node in self.symbol_graph.nodes.values():
            if "jwt" in node.name.lower() or "token" in node.name.lower():
                methods.append("JWT")
                break
        
        # Check for OAuth
        if "oauth" in str(self.config_files).lower():
            methods.append("OAuth")
        
        # Check for session
        if "session" in str(self.config_files).lower():
            methods.append("Session")
        
        return methods if methods else ["Unknown"]
    
    def _extract_base_paths(self) -> List[str]:
        """Extract API base paths."""
        paths = []
        
        route_nodes = self.symbol_graph.get_nodes_by_type(SymbolType.ROUTE)
        for node in route_nodes[:10]:
            # Extract base path from route
            path_parts = node.name.split("/")
            if len(path_parts) > 1:
                base_path = f"/{path_parts[1]}"
                if base_path not in paths:
                    paths.append(base_path)
        
        return paths
    
    def _extract_key_endpoints(self, route_nodes: List) -> List[Dict[str, Any]]:
        """Extract key endpoints."""
        key_endpoints = []
        
        for node in route_nodes[:10]:
            key_endpoints.append({
                "name": node.name,
                "file": node.file_path,
                "line": node.line_start,
            })
        
        return key_endpoints
    
    def _detect_database_type(self) -> str:
        """Detect database type from config files."""
        if "requirements.txt" in self.config_files:
            content = self.config_files["requirements.txt"].lower()
            if "postgresql" in content or "psycopg2" in content:
                return "PostgreSQL"
            if "mysql" in content:
                return "MySQL"
            if "sqlite" in content:
                return "SQLite"
            if "mongodb" in content or "pymongo" in content:
                return "MongoDB"
        
        if "package.json" in self.config_files:
            content = self.config_files["package.json"].lower()
            if "postgresql" in content or "pg" in content:
                return "PostgreSQL"
            if "mysql" in content:
                return "MySQL"
            if "mongodb" in content or "mongoose" in content:
                return "MongoDB"
        
        return "Unknown"
    
    def _extract_table_info(self, model_nodes: List) -> List[Dict[str, Any]]:
        """Extract table information from model nodes."""
        tables = []
        
        for node in model_nodes:
            tables.append({
                "name": node.name,
                "file": node.file_path,
                "line": node.line_start,
            })
        
        return tables
    
    def _extract_relationships(self) -> List[Dict[str, Any]]:
        """Extract relationships from symbol graph edges."""
        relationships = []
        
        for edge in self.symbol_graph.edges:
            if edge.edge_type in [EdgeType.IMPLEMENTS, EdgeType.EXTENDS, EdgeType.DEPENDS_ON]:
                source = self.symbol_graph.get_node(edge.source_id)
                target = self.symbol_graph.get_node(edge.target_id)
                if source and target:
                    relationships.append({
                        "source": source.name,
                        "target": target.name,
                        "type": edge.edge_type.value,
                    })
        
        return relationships[:20]  # Limit to 20 relationships
    
    def _detect_orm_framework(self) -> Optional[str]:
        """Detect ORM framework."""
        if "requirements.txt" in self.config_files:
            content = self.config_files["requirements.txt"].lower()
            if "sqlalchemy" in content:
                return "SQLAlchemy"
            if "django" in content:
                return "Django ORM"
            if "pony" in content:
                return "PonyORM"
        
        if "package.json" in self.config_files:
            content = self.config_files["package.json"].lower()
            if "sequelize" in content:
                return "Sequelize"
            if "typeorm" in content:
                return "TypeORM"
            if "mongoose" in content:
                return "Mongoose"
        
        return None
    
    def _detect_migration_system(self) -> Optional[str]:
        """Detect migration system."""
        if "alembic" in str(self.config_files).lower():
            return "Alembic"
        if "migrate" in str(self.config_files).lower():
            return "Django Migrations"
        if "knex" in str(self.config_files).lower():
            return "Knex"
        
        return None
    
    def _detect_workflow_types(self) -> List[str]:
        """Detect workflow types."""
        types = []
        
        # Check for async patterns
        for node in self.symbol_graph.nodes.values():
            if "async" in node.name.lower():
                types.append("Async")
                break
        
        # Check for event patterns
        if "event" in str(self.config_files).lower():
            types.append("Event-Driven")
        
        # Check for queue patterns
        if "queue" in str(self.config_files).lower() or "celery" in str(self.config_files).lower():
            types.append("Queue-Based")
        
        return types if types else ["Sync"]
    
    def _extract_key_workflows(self) -> List[Dict[str, Any]]:
        """Extract key workflows from symbol graph."""
        workflows = []
        
        # Find common patterns like Controller -> Service -> Repository
        controllers = self.symbol_graph.get_nodes_by_type(SymbolType.CONTROLLER)
        
        for controller in controllers[:5]:
            workflow = {
                "name": f"{controller.name} flow",
                "steps": [controller.name],
            }
            
            # Find called services
            neighbors = self.symbol_graph.get_neighbors(controller.id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                neighbor = self.symbol_graph.get_node(neighbor_id)
                if neighbor:
                    workflow["steps"].append(neighbor.name)
            
            if len(workflow["steps"]) > 1:
                workflows.append(workflow)
        
        return workflows
    
    def _detect_async_patterns(self) -> List[str]:
        """Detect async patterns."""
        patterns = []
        
        for node in self.symbol_graph.nodes.values():
            if "async" in node.name.lower() or "await" in str(node.metadata).lower():
                patterns.append("Async/Await")
                break
        
        return patterns
    
    def _detect_event_systems(self) -> List[str]:
        """Detect event systems."""
        systems = []
        
        if "event" in str(self.config_files).lower():
            systems.append("Custom Events")
        
        if "redis" in str(self.config_files).lower():
            systems.append("Redis Pub/Sub")
        
        if "rabbitmq" in str(self.config_files).lower():
            systems.append("RabbitMQ")
        
        return systems
    
    def _detect_domains(self) -> List[Dict[str, Any]]:
        """Detect business domains from folder structure and symbols."""
        domains = []
        
        folder_names = list(self.folder_structure.keys())
        
        # Common domain patterns
        domain_keywords = {
            "auth": "Authentication",
            "user": "Users",
            "payment": "Payments",
            "order": "Orders",
            "product": "Products",
            "inventory": "Inventory",
            "notification": "Notifications",
            "analytics": "Analytics",
            "admin": "Administration",
            "api": "API",
        }
        
        for folder in folder_names:
            folder_lower = folder.lower()
            for keyword, domain_name in domain_keywords.items():
                if keyword in folder_lower:
                    domains.append({
                        "name": domain_name,
                        "folder": folder,
                        "confidence": 0.8,
                    })
                    break
        
        return domains if domains else [{"name": "General", "folder": "root", "confidence": 0.5}]
    
    def _build_domain_boundaries(self) -> Dict[str, List[str]]:
        """Build domain boundaries from folder structure."""
        boundaries = {}
        
        for folder, files in self.folder_structure.items():
            boundaries[folder] = files
        
        return boundaries
    
    def _extract_business_entities(self) -> List[str]:
        """Extract business entities from model symbols."""
        entities = []
        
        model_nodes = self.symbol_graph.get_nodes_by_type(SymbolType.DATABASE_MODEL)
        entities.extend([node.name for node in model_nodes])
        
        class_nodes = self.symbol_graph.get_nodes_by_type(SymbolType.CLASS)
        entities.extend([node.name for node in class_nodes[:10]])
        
        return entities
    
    def _detect_authorization_patterns(self) -> List[str]:
        """Detect authorization patterns."""
        patterns = []
        
        if "role" in str(self.config_files).lower():
            patterns.append("Role-Based")
        
        if "permission" in str(self.config_files).lower():
            patterns.append("Permission-Based")
        
        if "acl" in str(self.config_files).lower():
            patterns.append("ACL")
        
        return patterns if patterns else ["Unknown"]
    
    def _detect_security_middleware(self) -> List[str]:
        """Detect security middleware."""
        middleware = []
        
        for node in self.symbol_graph.nodes.values():
            if "middleware" in node.name.lower():
                middleware.append(node.name)
        
        return middleware[:5]
    
    def _detect_encryption(self) -> List[str]:
        """Detect encryption methods."""
        encryption = []
        
        if "bcrypt" in str(self.config_files).lower():
            encryption.append("Bcrypt")
        
        if "aes" in str(self.config_files).lower():
            encryption.append("AES")
        
        if "ssl" in str(self.config_files).lower() or "tls" in str(self.config_files).lower():
            encryption.append("SSL/TLS")
        
        return encryption
    
    def _detect_security_libraries(self) -> List[str]:
        """Detect security libraries."""
        libraries = []
        
        if "passport" in str(self.config_files).lower():
            libraries.append("Passport")
        
        if "helmet" in str(self.config_files).lower():
            libraries.append("Helmet")
        
        if "cors" in str(self.config_files).lower():
            libraries.append("CORS")
        
        return libraries
    
    def _detect_deployment_methods(self) -> List[str]:
        """Detect deployment methods."""
        methods = []
        
        if "dockerfile" in str(self.config_files).lower():
            methods.append("Docker")
        
        if "kubernetes" in str(self.config_files).lower() or "k8s" in str(self.config_files).lower():
            methods.append("Kubernetes")
        
        if "heroku" in str(self.config_files).lower():
            methods.append("Heroku")
        
        return methods if methods else ["Manual"]
    
    def _detect_containerization(self) -> List[str]:
        """Detect containerization technologies."""
        containerization = []
        
        if "dockerfile" in str(self.config_files).lower():
            containerization.append("Docker")
        
        if "docker-compose" in str(self.config_files).lower():
            containerization.append("Docker Compose")
        
        return containerization
    
    def _detect_cloud_platforms(self) -> List[str]:
        """Detect cloud platforms."""
        platforms = []
        
        if "aws" in str(self.config_files).lower():
            platforms.append("AWS")
        
        if "gcp" in str(self.config_files).lower() or "google" in str(self.config_files).lower():
            platforms.append("GCP")
        
        if "azure" in str(self.config_files).lower():
            platforms.append("Azure")
        
        return platforms
    
    def _detect_ci_cd_systems(self) -> List[str]:
        """Detect CI/CD systems."""
        systems = []
        
        if "github" in str(self.config_files).lower() and "action" in str(self.config_files).lower():
            systems.append("GitHub Actions")
        
        if "gitlab" in str(self.config_files).lower():
            systems.append("GitLab CI")
        
        if "jenkins" in str(self.config_files).lower():
            systems.append("Jenkins")
        
        if "circleci" in str(self.config_files).lower():
            systems.append("CircleCI")
        
        return systems
    
    def _detect_configuration_management(self) -> List[str]:
        """Detect configuration management."""
        config_mgmt = []
        
        if "terraform" in str(self.config_files).lower():
            config_mgmt.append("Terraform")
        
        if "ansible" in str(self.config_files).lower():
            config_mgmt.append("Ansible")
        
        if "kubernetes" in str(self.config_files).lower():
            config_mgmt.append("Kubernetes manifests")
        
        return config_mgmt
    
    def _detect_monitoring(self) -> List[str]:
        """Detect monitoring solutions."""
        monitoring = []
        
        if "prometheus" in str(self.config_files).lower():
            monitoring.append("Prometheus")
        
        if "grafana" in str(self.config_files).lower():
            monitoring.append("Grafana")
        
        if "datadog" in str(self.config_files).lower():
            monitoring.append("Datadog")
        
        if "sentry" in str(self.config_files).lower():
            monitoring.append("Sentry")
        
        return monitoring
    
    def _calculate_confidence(self, factors: List[float]) -> float:
        """Calculate confidence score from factors."""
        if not factors:
            return 0.5
        
        # Simple average of boolean factors converted to 0-1
        values = [1.0 if f > 0 else 0.0 for f in factors]
        return sum(values) / len(values)
    
    def _get_timestamp(self) -> str:
        """Get current timestamp."""
        from datetime import datetime
        return datetime.utcnow().isoformat()
