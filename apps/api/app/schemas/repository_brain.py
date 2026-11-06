"""
Repository Brain Schemas

Pydantic models for deterministic, evidence-backed repository understanding.
The graph constructs the brain; the LLM only explains verified flows.
"""
from __future__ import annotations

import uuid
from enum import Enum
from typing import Any, Dict, Literal, Optional, List
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class EvidenceStatus(str, Enum):
    """Confidence level of evidence."""

    VERIFIED = "VERIFIED"
    INFERRED = "INFERRED"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"


class RepoStructure(str, Enum):
    """Repository structure classification category."""

    MONOREPO = "monorepo"
    SINGLE_PACKAGE = "single_package"
    MODULAR = "modular"
    LAYERED = "layered"
    SERVICE = "service"
    UNKNOWN = "unknown"


class EvidenceSourceType(str, Enum):
    """Type of evidence source."""

    MANIFEST = "manifest"
    AST = "ast"
    GRAPH = "graph"
    STRUCTURE = "structure"
    MANIFEST_FILE = "manifest_file"
    METADATA = "metadata"
    API_DETECTION = "api_detection"
    FLOW_TRACE = "flow_trace"
    FLOW_TRACER = "flow_tracer"
    IMPACT_ANALYSIS = "impact_analysis"
    ARCHITECTURE_DETECTOR = "architecture_detector"
    REPO_CLASSIFIER = "repo_classifier"
    OVERVIEW_INSIGHTS = "overview_insights"
    ARCHETYPE_SERVICE = "archetype_service"
    ENTRYPOINT_SERVICE = "entrypoint_service"
    SYMBOL_GRAPH = "symbol_graph"
    GRAPH_SERVICE = "graph_service"
    IMPACT_REVERSE_INDEX = "impact_reverse_index"
    README = "readme"
    METADATA_CHUNK = "metadata_chunk"
    STACK_CLASSIFICATION = "stack_classification"
    FILE_KIND_CONFIG = "file_kind_config"
    FILE_KIND_DOCS = "file_kind_docs"
    CONFIG = "config"
    CONFIG_FILE = "config_file"
    CONFIG_ANALYSIS = "config_analysis"
    DATABASE = "database"
    TEST = "test"
    IMPORT = "import"
    DOCKER_FILE = "docker_file"
    # ORM/Database evidence source types
    AST_JPA_ANNOTATION = "ast_jpa_annotation"
    AST_JPA_QUERY = "ast_jpa_query"
    AST_SQLALCHEMY_MODEL = "ast_sqlalchemy_model"
    AST_SQLALCHEMY_COLUMN = "ast_sqlalchemy_column"
    AST_SQLALCHEMY_RELATIONSHIP = "ast_sqlalchemy_relationship"
    AST_SQLALCHEMY_QUERY = "ast_sqlalchemy_query"
    AST_SQLALCHEMY_ENGINE = "ast_sqlalchemy_engine"
    AST_SQLALCHEMY_SESSION = "ast_sqlalchemy_session"
    AST_DJANGO_MODEL = "ast_django_model"
    AST_DJANGO_FIELD = "ast_django_field"
    AST_DJANGO_QUERY = "ast_django_query"
    AST_DJANGO_CONNECTION = "ast_django_connection"
    AST_PRISMA_MODEL = "ast_prisma_model"
    AST_PRISMA_RELATION = "ast_prisma_relation"
    AST_PRISMA_QUERY = "ast_prisma_query"
    AST_PRISMA_CLIENT = "ast_prisma_client"
    AST_TYPEORM_ENTITY = "ast_typeorm_entity"
    AST_TYPEORM_COLUMN = "ast_typeorm_column"
    AST_TYPEORM_RELATION = "ast_typeorm_relation"
    AST_TYPEORM_QUERY = "ast_typeorm_query"
    AST_TYPEORM_DATASOURCE = "ast_typeorm_datasource"
    AST_TYPEORM_REPOSITORY = "ast_typeorm_repository"
    AST_SEQUELIZE_MODEL = "ast_sequelize_model"
    AST_SEQUELIZE_COLUMN = "ast_sequelize_column"
    AST_SEQUELIZE_CONNECTION = "ast_sequelize_connection"
    AST_MONGOOSE_SCHEMA = "ast_mongoose_schema"
    AST_MONGOOSE_MODEL = "ast_mongoose_model"
    AST_MONGOOSE_CONNECTION = "ast_mongoose_connection"
    AST_REPOSITORY_CLASS = "ast_repository_class"
    AST_ANNOTATION = "ast_annotation"
    AST_INTERFACE_DECLARATION = "ast_interface_declaration"


class ProvenancedValue(BaseModel):
    """A value with its provenance and confidence."""

    value: Optional[Any] = None
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List["EvidenceRef"] = Field(default_factory=list)

    class Config:
        json_schema_extra = {
            "example": {
                "value": "FastAPI",
                "status": "VERIFIED",
                "evidence": [
                    {
                        "source_type": "manifest",
                        "file": "requirements.txt",
                        "line": 12,
                        "basis": "dependency declaration"
                    }
                ]
            }
        }


class EvidenceRef(BaseModel):
    """Reference to source code evidence for a claim."""

    evidence_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    extraction_timestamp: datetime = Field(default_factory=datetime.utcnow)
    parser_version: str = "1.0"
    source_type: EvidenceSourceType
    file: Optional[str] = None
    line: Optional[int] = None
    line_end: Optional[int] = None
    symbol: Optional[str] = None
    basis: Optional[str] = None
    details: Optional[str] = None


class RepositoryIdentity(BaseModel):
    """Identity information for the repository."""

    repository_id: str
    name: str
    url: str
    primary_languages: List[str] = Field(default_factory=list)
    total_files: int = 0
    source_files: int = 0
    test_files: int = 0
    config_files: int = 0
    manifests: List[str] = Field(default_factory=list)
    readme_present: bool = False
    structure: Optional[str] = None  # monorepo, single_package, modular, layered, service


class TechnologyItem(BaseModel):
    """A single technology with provenance."""

    name: str
    category: str  # "language", "framework", "database", "infrastructure", "ai_ml", "queue", "testing_framework"
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    version: Optional[str] = None
    framework_category: Optional[str] = None  # "application_framework", "testing_framework", "library", "framework_support", "integration", "build_tool", "runtime", "infrastructure"
    evidence_tier: Optional[int] = None  # Evidence tier of the strongest evidence


class TechnologyEvidence(BaseModel):
    """Technology stack evidence."""

    languages: List[TechnologyItem] = Field(default_factory=list)
    frameworks: List[TechnologyItem] = Field(default_factory=list)
    databases: List[TechnologyItem] = Field(default_factory=list)
    infrastructure: List[TechnologyItem] = Field(default_factory=list)
    ai_ml: List[TechnologyItem] = Field(default_factory=list)
    queues: List[TechnologyItem] = Field(default_factory=list)
    orms: List[TechnologyItem] = Field(default_factory=list)
    testing_frameworks: List[TechnologyItem] = Field(default_factory=list)
    total_languages: int = 0
    total_frameworks: int = 0

    def add_language(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None):
        self.languages.append(TechnologyItem(name=name, category="language", status=status, evidence=evidence, version=version))
        self.total_languages = len(self.languages)

    def add_framework(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None, framework_category: Optional[str] = None, evidence_tier: Optional[int] = None):
        self.frameworks.append(TechnologyItem(
            name=name, category="framework", status=status, evidence=evidence, version=version,
            framework_category=framework_category, evidence_tier=evidence_tier
        ))
        self.total_frameworks = len(self.frameworks)

    def add_testing_framework(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None, evidence_tier: Optional[int] = None):
        self.testing_frameworks.append(TechnologyItem(
            name=name, category="testing_framework", status=status, evidence=evidence, version=version,
            framework_category="testing_framework", evidence_tier=evidence_tier
        ))

    def add_database(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None):
        self.databases.append(TechnologyItem(name=name, category="database", status=status, evidence=evidence, version=version))

    def add_infrastructure(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None):
        self.infrastructure.append(TechnologyItem(name=name, category="infrastructure", status=status, evidence=evidence, version=version))

    def add_ai_ml(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None):
        self.ai_ml.append(TechnologyItem(name=name, category="ai_ml", status=status, evidence=evidence, version=version))

    def add_queue(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None):
        self.queues.append(TechnologyItem(name=name, category="queue", status=status, evidence=evidence, version=version))

    def add_orm(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None):
        self.orms.append(TechnologyItem(name=name, category="orm", status=status, evidence=evidence, version=version))


class APIEndpointEvidence(BaseModel):
    """Evidence for a single API endpoint."""

    method: str
    path: str
    handler_symbol: Optional[str] = None
    handler_file: Optional[str] = None
    handler_line: Optional[int] = None
    framework: Optional[str] = None
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class APIEvidence(BaseModel):
    """API layer evidence."""

    endpoints: List[APIEndpointEvidence] = Field(default_factory=list)
    frameworks: List[TechnologyItem] = Field(default_factory=list)
    total_endpoints: int = 0

    def add_endpoint(self, method: str, path: str, handler_symbol: Optional[str], handler_file: Optional[str], handler_line: Optional[int], framework: Optional[str], status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.endpoints.append(APIEndpointEvidence(
            method=method, path=path, handler_symbol=handler_symbol,
            handler_file=handler_file, handler_line=handler_line,
            framework=framework, status=status, evidence=evidence
        ))
        self.total_endpoints = len(self.endpoints)

    def add_framework(self, name: str, status: EvidenceStatus, evidence: List[EvidenceRef], version: Optional[str] = None):
        self.frameworks.append(TechnologyItem(name=name, category="framework", status=status, evidence=evidence, version=version))


class ArchitectureItem(BaseModel):
    """An architectural pattern with evidence."""

    pattern: str  # "Layered", "Hexagonal", "Clean", "DDD", "Microservices", "Modular Monolith", "Event Driven", "CQRS", "Serverless", "Hybrid", "UNKNOWN"
    confidence: int  # 0-100
    evidence: List[EvidenceRef] = Field(default_factory=list)
    supporting_files: List[str] = Field(default_factory=list)


class ArchitectureEvidence(BaseModel):
    """Architecture evidence."""

    pattern: str = "UNKNOWN"
    confidence: int = 0
    evidence: List[EvidenceRef] = Field(default_factory=list)
    supporting_files: List[str] = Field(default_factory=list)
    supporting_directories: List[str] = Field(default_factory=list)

    def set_pattern(self, pattern: str, confidence: int, evidence: List[EvidenceRef], files: List[str], directories: List[str]):
        self.pattern = pattern
        self.confidence = confidence
        self.evidence = evidence
        self.supporting_files = files
        self.supporting_directories = directories


class SystemTypeItem(BaseModel):
    """System type with evidence."""

    type: str  # "AI Agent Framework", "ML Platform", "Developer Portal", etc.
    confidence: int
    evidence: List[EvidenceRef] = Field(default_factory=list)


class SystemTypeEvidence(BaseModel):
    """System type evidence."""

    type: str = "UNKNOWN"
    confidence: int = 0
    evidence: List[EvidenceRef] = Field(default_factory=list)
    alternatives: List[SystemTypeItem] = Field(default_factory=list)
    structure: Optional[str] = None  # monorepo, single_package, modular, layered, service

    def set_type(self, type_: str, confidence: int, evidence: List[EvidenceRef]):
        self.type = type_
        self.confidence = confidence
        self.evidence = evidence


class DomainItem(BaseModel):
    """A business domain/module."""

    name: str
    files: List[str] = Field(default_factory=list)
    symbols: List[str] = Field(default_factory=list)
    evidence: List[EvidenceRef] = Field(default_factory=list)
    confidence: int = 0


class DomainEvidence(BaseModel):
    """Domain/module evidence."""

    domains: List[DomainItem] = Field(default_factory=list)

    def add_domain(self, name: str, files: List[str], symbols: List[str], evidence: List[EvidenceRef], confidence: int):
        self.domains.append(DomainItem(name=name, files=files, symbols=symbols, evidence=evidence, confidence=confidence))


class SymbolEvidence(BaseModel):
    """Symbol graph evidence."""

    total_symbols: int = 0
    exported_symbols: int = 0
    calls_edges: ProvenancedValue = Field(default_factory=lambda: ProvenancedValue(value=None, status=EvidenceStatus.UNKNOWN))
    references_edges: ProvenancedValue = Field(default_factory=lambda: ProvenancedValue(value=None, status=EvidenceStatus.UNKNOWN))
    imports_edges: ProvenancedValue = Field(default_factory=lambda: ProvenancedValue(value=None, status=EvidenceStatus.UNKNOWN))
    inheritance_edges: ProvenancedValue = Field(default_factory=lambda: ProvenancedValue(value=None, status=EvidenceStatus.UNKNOWN))
    implementation_edges: ProvenancedValue = Field(default_factory=lambda: ProvenancedValue(value=None, status=EvidenceStatus.UNKNOWN))

    def set_calls(self, value: int, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.calls_edges = ProvenancedValue(value=value, status=status, evidence=evidence)

    def set_references(self, value: int, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.references_edges = ProvenancedValue(value=value, status=status, evidence=evidence)

    def set_imports(self, value: int, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.imports_edges = ProvenancedValue(value=value, status=status, evidence=evidence)

    def set_inheritance(self, value: int, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.inheritance_edges = ProvenancedValue(value=value, status=status, evidence=evidence)

    def set_implements(self, value: int, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.implementation_edges = ProvenancedValue(value=value, status=status, evidence=evidence)


class FlowEdgeEvidence(BaseModel):
    """Evidence for a single flow edge."""

    source_symbol: str
    target_symbol: str
    relationship: str = "CALLS"  # "CALLS" or "HANDLES"
    status: str = "UNKNOWN"  # STATIC_VERIFIED, STATIC_INFERRED, AMBIGUOUS, UNRESOLVED
    basis: Optional[str] = None
    source_file: Optional[str] = None
    source_line: Optional[int] = None
    target_file: Optional[str] = None
    target_line: Optional[int] = None


class FlowPath(BaseModel):
    """A complete execution path from entry point through downstream calls."""

    segments: List[str] = Field(default_factory=list)  # symbol names in order
    edges: List[FlowEdgeEvidence] = Field(default_factory=list)
    distance: int = 0


class FlowBoundary(BaseModel):
    """An execution boundary where flow terminates."""

    type: str  # EXTERNAL, UNRESOLVED, AMBIGUOUS, MAX_DEPTH, RECURSION, TERMINAL
    symbol_id: Optional[str] = None
    symbol: Optional[str] = None
    reason: str


class FlowEvidence(BaseModel):
    """Flow evidence."""

    entry_points: List[str] = Field(default_factory=list)
    paths: List[FlowPath] = Field(default_factory=list)
    boundaries: List[FlowBoundary] = Field(default_factory=list)
    total_symbols: int = 0
    total_edges: int = 0
    max_depth: int = 0


class ImpactCategoryItem(BaseModel):
    """An impact item in a specific category."""

    identifier: str
    entity_type: str  # "symbol", "file", "api_endpoint", "test"
    distance: int
    category: str  # "execution_impact", "api_impact", "test_impact", "reference_impact", "inheritance_impact", "implementation_impact", "module_impact"
    path: List[str] = Field(default_factory=list)  # symbols in path order
    relationships: List[str] = Field(default_factory=list)  # relationship descriptions
    status: str = "UNKNOWN"  # STATIC_VERIFIED, STATIC_INFERRED, AMBIGUOUS, UNRESOLVED


class ImpactEvidence(BaseModel):
    """Impact analysis evidence."""

    execution_impact: List[ImpactCategoryItem] = Field(default_factory=list)
    api_impact: List[ImpactCategoryItem] = Field(default_factory=list)
    test_impact: List[ImpactCategoryItem] = Field(default_factory=list)
    reference_impact: List[ImpactCategoryItem] = Field(default_factory=list)
    inheritance_impact: List[ImpactCategoryItem] = Field(default_factory=list)
    implementation_impact: List[ImpactCategoryItem] = Field(default_factory=list)
    module_impact: List[ImpactCategoryItem] = Field(default_factory=list)

    blast_radius: dict = Field(default_factory=lambda: {
        "direct_symbols": 0,
        "transitive_symbols": 0,
        "affected_files": 0,
        "affected_endpoints": 0,
        "affected_tests": 0,
        "affected_modules": 0
    })


class DatabaseItem(BaseModel):
    """Database evidence item."""

    name: str
    type: Optional[str] = None  # "postgresql", "mysql", "sqlite", "mongodb", etc.
    orm: Optional[str] = None  # "SQLAlchemy", "Prisma", etc.
    tables: List[str] = Field(default_factory=list)
    models: List[str] = Field(default_factory=list)
    migrations: List[str] = Field(default_factory=list)
    connection_config: List[str] = Field(default_factory=list)
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class DatabaseEvidence(BaseModel):
    """Database layer evidence."""

    databases: List[DatabaseItem] = Field(default_factory=list)
    orms: List[str] = Field(default_factory=list)

    def add_database(self, name: str, type_: Optional[str], orm: Optional[str], tables: List[str], models: List[str], migrations: List[str], connection_config: List[str], status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.databases.append(DatabaseItem(
            name=name, type=type_, orm=orm, tables=tables, models=models,
            migrations=migrations, connection_config=connection_config,
            status=status, evidence=evidence
        ))
        if orm and orm not in self.orms:
            self.orms.append(orm)


class DependencyItem(BaseModel):
    """A dependency with evidence."""

    package: str
    version: Optional[str] = None
    ecosystem: Optional[str] = None  # "pypi", "npm", "maven", "cargo", "go"
    source: str = "manifest"  # "manifest", "import", "execution"
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class DependencyEvidence(BaseModel):
    """Dependency evidence."""

    declared: List[DependencyItem] = Field(default_factory=list)
    imported: List[DependencyItem] = Field(default_factory=list)
    execution: List[DependencyItem] = Field(default_factory=list)

    def add_declared(self, package: str, version: Optional[str], ecosystem: Optional[str], evidence: List[EvidenceRef]):
        self.declared.append(DependencyItem(package=package, version=version, ecosystem=ecosystem, source="manifest", evidence=evidence))

    def add_imported(self, package: str, version: Optional[str], ecosystem: Optional[str], evidence: List[EvidenceRef]):
        self.imported.append(DependencyItem(package=package, version=version, ecosystem=ecosystem, source="import", evidence=evidence))

    def add_execution(self, package: str, version: Optional[str], ecosystem: Optional[str], evidence: List[EvidenceRef]):
        self.execution.append(DependencyItem(package=package, version=version, ecosystem=ecosystem, source="execution", evidence=evidence))


class ConfigurationItem(BaseModel):
    """A configuration item."""

    name: str
    source: str  # ".env.example", "config.yaml", "Dockerfile", "docker-compose.yml", "k8s", etc.
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class ConfigurationEvidence(BaseModel):
    """Configuration evidence."""

    env_vars: List[ConfigurationItem] = Field(default_factory=list)
    config_files: List[ConfigurationItem] = Field(default_factory=list)
    docker_config: List[ConfigurationItem] = Field(default_factory=list)
    k8s_manifests: List[ConfigurationItem] = Field(default_factory=list)
    service_urls: List[ConfigurationItem] = Field(default_factory=list)
    ports: List[ConfigurationItem] = Field(default_factory=list)

    def add_env_var(self, name: str, source: str, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.env_vars.append(ConfigurationItem(name=name, source=source, status=status, evidence=evidence))

    def add_config_file(self, name: str, source: str, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.config_files.append(ConfigurationItem(name=name, source=source, status=status, evidence=evidence))

    def add_docker(self, name: str, source: str, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.docker_config.append(ConfigurationItem(name=name, source=source, status=status, evidence=evidence))

    def add_k8s(self, name: str, source: str, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.k8s_manifests.append(ConfigurationItem(name=name, source=source, status=status, evidence=evidence))

    def add_service_url(self, name: str, source: str, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.service_urls.append(ConfigurationItem(name=name, source=source, status=status, evidence=evidence))

    def add_port(self, name: str, source: str, status: EvidenceStatus, evidence: List[EvidenceRef]):
        self.ports.append(ConfigurationItem(name=name, source=source, status=status, evidence=evidence))


class READMEClaim(BaseModel):
    """A claim extracted from README."""

    claim: str
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    implementation_evidence: List[EvidenceRef] = Field(default_factory=list)


class RepositoryBrainSummary(BaseModel):
    """Summary of Repository Brain without full evidence detail."""
    identity: Optional[RepositoryIdentity] = None
    system_type: Optional[SystemTypeEvidence] = None
    technology: Optional[TechnologyEvidence] = None
    apis: Optional[APIEvidence] = None
    architecture: Optional[ArchitectureEvidence] = None
    domains: Optional[DomainEvidence] = None
    evidence_map: Optional["EvidenceMap"] = None
    provenance_notes: List[str] = Field(default_factory=list)


class EvidenceMap(BaseModel):
    """Central evidence map registry."""
    technology: Optional[TechnologyEvidence] = None
    apis: Optional[APIEvidence] = None
    architecture: Optional[ArchitectureEvidence] = None
    system_type: Optional[SystemTypeEvidence] = None
    domains: Optional[DomainEvidence] = None
    symbols: Optional[SymbolEvidence] = None
    flows: Optional[FlowEvidence] = None
    impact: Optional[ImpactEvidence] = None
    database: Optional[DatabaseEvidence] = None
    dependencies: Optional[DependencyEvidence] = None
    configuration: Optional[ConfigurationEvidence] = None
    readme_claims: List[READMEClaim] = Field(default_factory=list)


class RepositoryBrain(BaseModel):
    """Complete Repository Brain - deterministic, evidence-backed understanding."""

    identity: Optional[RepositoryIdentity] = None
    system_type: Optional[SystemTypeEvidence] = None
    technology: Optional[TechnologyEvidence] = None
    apis: Optional[APIEvidence] = None
    architecture: Optional[ArchitectureEvidence] = None
    domains: Optional[DomainEvidence] = None
    symbols: Optional[SymbolEvidence] = None
    flows: Optional[FlowEvidence] = None
    impact: Optional[ImpactEvidence] = None
    database: Optional[DatabaseEvidence] = None
    dependencies: Optional[DependencyEvidence] = None
    configuration: Optional[ConfigurationEvidence] = None
    readme_claims: List[READMEClaim] = Field(default_factory=list)
    provenance_notes: List[str] = Field(default_factory=list)  # discrepancies, limitations


class BuildBrainRequest(BaseModel):
    """Request to build repository brain."""

    repository_id: Optional[str] = None
    include_flows: bool = True
    include_impact: bool = True
    include_database: bool = True
    include_dependencies: bool = True
    include_configuration: bool = True
    include_readme_claims: bool = True
    max_depth: int = Field(default=10, ge=1, le=25)
    include_inferred: bool = False


class EvidencePack(BaseModel):
    """Portable evidence bundle for LLM context and citation."""
    
    pack_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    query: str
    intents: List[str]
    entities: Dict[str, Any] = Field(default_factory=dict)
    evidence_refs: List[EvidenceRef] = Field(default_factory=list)
    provenance_summary: Dict[str, int] = Field(default_factory=dict)  # counts by status
    confidence_stats: Dict[str, float] = Field(default_factory=dict)  # min, max, avg confidence
    total_evidence: int = 0
    verified_count: int = 0
    inferred_count: int = 0
    weak_count: int = 0
    unknown_count: int = 0
    
    def add_evidence_ref(self, ref: EvidenceRef):
        self.evidence_refs.append(ref)
        self.total_evidence += 1
        status = ref.evidence_id if hasattr(ref, 'status') else "UNKNOWN"
        # Count by provenance status from evidence details
        # This will be populated by the service
    
    def compute_stats(self):
        """Compute provenance and confidence statistics."""
        if not self.evidence_refs:
            return
        # The status is in the referenced evidence, not in EvidenceRef
        # We'll compute this in the service


class EvidencePackContext(BaseModel):
    """Context object for LLM with evidence pack."""
    
    pack: EvidencePack
    formatted_evidence: str
    citation_map: Dict[str, str]  # evidence_id -> citation marker
    retrieval_priority: str  # "verified_first", "balanced", "all"


class BuildBrainResponse(BaseModel):
    """Response from building repository brain."""

    brain: RepositoryBrain
    build_time_ms: int = 0
    warnings: List[str] = Field(default_factory=list)


# Rebuild models to resolve forward references
EvidencePack.model_rebuild()
EvidencePackContext.model_rebuild()
BuildBrainResponse.model_rebuild()
RepositoryBrain.model_rebuild()
RepositoryBrainSummary.model_rebuild()
EvidenceMap.model_rebuild()