"""
Blueprint Schemas

Pydantic models for the evidence-backed reconstruction blueprint.
The Blueprint is a PRESENTATION LAYER that consumes RepositoryBrain
(validated, evidence-backed facts) — it does NOT perform independent analysis.

Provenance is inherited from RepositoryBrain evidence.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional, List, Dict
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class EvidenceStatus(str, Enum):
    """Confidence level of evidence — mirrors RepositoryBrain."""

    VERIFIED = "VERIFIED"
    INFERRED = "INFERRED"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"


class EvidenceTier(int, Enum):
    """Evidence tier model: 1=direct structural, 2=config/dependency, 3=weak/indirect."""

    TIER_1_DIRECT = 1
    TIER_2_CONFIG = 2
    TIER_3_WEAK = 3


class EvidenceSourceType(str, Enum):
    """Type of evidence source — mirrors RepositoryBrain."""

    # TIER 1 - Direct Structural Evidence
    AST = "ast"
    GRAPH = "graph"
    FLOW_TRACE = "flow_trace"
    FLOW_TRACER = "flow_tracer"
    GRAPH_SERVICE = "graph_service"
    ARCHITECTURE_DETECTOR = "architecture_detector"
    ENTRYPOINT_SERVICE = "entrypoint_service"
    API_DETECTION = "api_detection"
    IMPACT_ANALYSIS = "impact_analysis"
    IMPACT_REVERSE_INDEX = "impact_reverse_index"
    SYMBOL_GRAPH = "symbol_graph"

    # ORM/Database AST evidence source types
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

    # TIER 2 - Config/Dependency Evidence
    MANIFEST = "manifest"
    MANIFEST_FILE = "manifest_file"
    METADATA = "metadata"
    CONFIG = "config"
    CONFIG_FILE = "config_file"
    CONFIG_ANALYSIS = "config_analysis"
    DATABASE = "database"
    REPO_CLASSIFIER = "repo_classifier"
    ARCHETYPE_SERVICE = "archetype_service"
    OVERVIEW_INSIGHTS = "overview_insights"
    STACK_CLASSIFICATION = "stack_classification"
    FILE_KIND_CONFIG = "file_kind_config"
    FILE_KIND_DOCS = "file_kind_docs"
    IMPORT = "import"
    DOCKER_FILE = "docker_file"

    # TIER 3 - Weak/Indirect Evidence
    STRUCTURE = "structure"
    README = "readme"
    METADATA_CHUNK = "metadata_chunk"
    TEST = "test"

    @property
    def evidence_tier(self) -> int:
        """Return evidence tier (1=strongest, 3=weakest)."""
        tier_1 = {
            "ast", "flow_trace", "flow_tracer", "graph_service",
            "architecture_detector", "entrypoint_service", "api_detection",
            "impact_analysis", "symbol_graph", "graph_service"
        }
        tier_2 = {
            "manifest", "manifest_file", "metadata", "config", "config_file",
            "config_analysis", "database", "repo_classifier",
            "archetype_service", "overview_insights", "stack_classification",
            "file_kind_config", "file_kind_docs", "import", "docker_file"
        }
        tier_3 = {"structure", "readme", "metadata_chunk", "test"}
        
        if self.value in tier_1:
            return 1
        if self.value in tier_2:
            return 2
        if self.value in tier_3:
            return 3
        return 3  # Default to weakest


class FrameworkCategory(str, Enum):
    """Framework classification category."""

    APPLICATION_FRAMEWORK = "application_framework"
    TESTING_FRAMEWORK = "testing_framework"
    LIBRARY = "library"
    FRAMEWORK_SUPPORT = "framework_support"
    INTEGRATION = "integration"
    BUILD_TOOL = "build_tool"
    RUNTIME = "runtime"
    INFRASTRUCTURE = "infrastructure"
    UNKNOWN = "unknown"


class RepoCategory(str, Enum):
    """Repository type classification category."""

    APPLICATION = "application"
    LIBRARY = "library"
    CLI = "cli"
    FRAMEWORK = "framework"
    SERVICE = "service"
    SDK = "sdk"
    PLUGIN = "plugin"
    TOOL = "tool"
    UNKNOWN = "unknown"


class RepoStructure(str, Enum):
    """Repository structure classification category."""

    MONOREPO = "monorepo"
    SINGLE_PACKAGE = "single_package"
    MODULAR = "modular"
    LAYERED = "layered"
    SERVICE = "service"
    UNKNOWN = "unknown"


class EvidenceStatus(str, Enum):
    """Confidence level of evidence — mirrors RepositoryBrain."""

    VERIFIED = "VERIFIED"
    INFERRED = "INFERRED"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"


class ProvenancedValue(BaseModel):
    """A value with its provenance and confidence — mirrors RepositoryBrain."""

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
    """Reference to source code evidence for a claim — mirrors RepositoryBrain."""

    source_type: EvidenceSourceType
    file: Optional[str] = None
    line: Optional[int] = None
    line_end: Optional[int] = None
    symbol: Optional[str] = None
    basis: Optional[str] = None
    details: Optional[str] = None
    evidence_tier: Optional[int] = None  # 1=direct structural, 2=config/dep, 3=weak


# ============================================================================
# Blueprint v3 Sections (presentation layer consuming RepositoryBrain)
# ============================================================================

class BlueprintRepositoryOverview(BaseModel):
    """Repository overview with provenance."""

    type: Optional[str] = None
    type_confidence: Optional[int] = None
    type_evidence: Optional[List[EvidenceRef]] = None
    description: Optional[str] = None
    repository_url: Optional[str] = None
    repo_category: Optional[RepoCategory] = None  # application, library, cli, framework, etc.
    repo_structure: Optional[RepoStructure] = None  # monorepo, single_package, modular, layered, service


class BlueprintTechnologyItem(BaseModel):
    """A single technology in the stack with provenance."""

    name: str
    category: str
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    version: Optional[str] = None
    framework_category: Optional[FrameworkCategory] = None  # application_framework, testing_framework, etc.
    evidence_tier: Optional[int] = None  # Evidence tier of the strongest evidence


class BlueprintTechnologyStack(BaseModel):
    """Technology stack presentation from RepositoryBrain."""

    languages: List[BlueprintTechnologyItem] = Field(default_factory=list)
    frameworks: List[BlueprintTechnologyItem] = Field(default_factory=list)
    databases: List[BlueprintTechnologyItem] = Field(default_factory=list)
    infrastructure: List[BlueprintTechnologyItem] = Field(default_factory=list)
    ai_ml: List[BlueprintTechnologyItem] = Field(default_factory=list)
    queues: List[BlueprintTechnologyItem] = Field(default_factory=list)
    orms: List[BlueprintTechnologyItem] = Field(default_factory=list)
    testing_frameworks: List[BlueprintTechnologyItem] = Field(default_factory=list)  # pytest, jest, etc.

    # Backward-compat flat lists
    backend: List[str] = Field(default_factory=list)
    database: List[str] = Field(default_factory=list)
    frontend: List[str] = Field(default_factory=list)
    ai: List[str] = Field(default_factory=list)


class BlueprintArchitectureAnalysis(BaseModel):
    """Architecture analysis with provenance."""

    primary_pattern: str = "UNKNOWN"
    description: Optional[str] = None
    confidence: int = 0
    evidence: List[EvidenceRef] = Field(default_factory=list)
    supporting_files: List[str] = Field(default_factory=list)
    supporting_directories: List[str] = Field(default_factory=list)


class BlueprintDomainItem(BaseModel):
    """A business domain with provenance."""

    name: str
    description: Optional[str] = None
    files: List[str] = Field(default_factory=list)
    symbols: List[str] = Field(default_factory=list)
    api_routes: List[str] = Field(default_factory=list)
    services: List[str] = Field(default_factory=list)
    tables: List[str] = Field(default_factory=list)
    entry_files: List[str] = Field(default_factory=list)
    confidence: int = 0
    evidence: List[EvidenceRef] = Field(default_factory=list)


class BlueprintServiceItem(BaseModel):
    """A service/component with provenance."""

    name: str
    purpose: Optional[str] = None
    file: Optional[str] = None
    domain: Optional[str] = None
    confidence: int = 0
    evidence: List[EvidenceRef] = Field(default_factory=list)


class BlueprintAPIEndpoint(BaseModel):
    """An API endpoint with provenance."""

    method: str
    path: str
    handler: Optional[str] = None
    handler_file: Optional[str] = None
    handler_line: Optional[int] = None
    framework: Optional[str] = None
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class BlueprintDatabaseArchitecture(BaseModel):
    """Database architecture with provenance."""

    db_type: Optional[str] = None
    db_paradigm: Optional[str] = None
    orm: Optional[str] = None
    tables: List[Dict[str, Any]] = Field(default_factory=list)
    collections: List[Dict[str, Any]] = Field(default_factory=list)
    relationships: List[Dict[str, Any]] = Field(default_factory=list)
    entity_diagram: Optional[str] = None
    total_tables: int = 0
    evidence: List[EvidenceRef] = Field(default_factory=list)


class BlueprintWorkflowItem(BaseModel):
    """A core workflow with provenance."""

    name: str
    description: Optional[str] = None
    entry_point: Optional[str] = None
    steps: List[str] = Field(default_factory=list)
    services: List[str] = Field(default_factory=list)
    confidence: int = 0
    evidence: List[EvidenceRef] = Field(default_factory=list)


class BlueprintSecurityItem(BaseModel):
    """A security consideration with provenance."""

    category: str
    description: str
    severity: str
    evidence: List[EvidenceRef] = Field(default_factory=list)
    location: Optional[str] = None


class BlueprintEnvironmentVariable(BaseModel):
    """An environment variable with provenance."""

    name: str
    category: Optional[str] = None
    source: Optional[str] = None
    required: bool = True
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class BlueprintConfidenceReport(BaseModel):
    """Confidence report for the blueprint."""

    overall: int
    repository_type: int
    architecture: int
    tech_stack: int
    services: int
    workflows: int
    database: int
    api: int
    domains: int
    content_coverage: int
    note: str


class BlueprintEvidenceReport(BaseModel):
    """Evidence report from generation."""

    total_claims: int
    validated_claims: int
    rejected_claims: int
    critic_notes: List[str] = Field(default_factory=list)


class BlueprintRepositoryRisk(BaseModel):
    """A repository risk with provenance."""

    category: str
    description: str
    severity: str
    evidence: List[EvidenceRef] = Field(default_factory=list)
    impact: Optional[str] = None


class BlueprintGapItem(BaseModel):
    """A gap analysis item with provenance."""

    category: str
    description: str
    severity: str
    evidence: List[EvidenceRef] = Field(default_factory=list)


class BlueprintRebuildPrompts(BaseModel):
    """Rebuild prompts for different IDEs."""

    base_prompt: str
    cursor_prompt: str
    kiro_prompt: str
    claude_prompt: str
    openai_prompt: str
    prompt_length: int


class BlueprintProjectOverview(BaseModel):
    """Project overview (backward compat)."""

    project_type: str
    architecture_style: str
    primary_language: str
    description: str
    repository_url: str
    detection_confidence: str


class BlueprintMajorModule(BaseModel):
    """Major module (backward compat)."""

    name: str
    purpose: str
    directory: str
    file_count: int
    key_files: List[str] = Field(default_factory=list)
    languages: List[str] = Field(default_factory=list)
    has_tests: bool = False


class BlueprintSystemComponents(BaseModel):
    """System components (backward compat)."""

    services: List[Dict[str, str]] = Field(default_factory=list)
    apis: List[Dict[str, str]] = Field(default_factory=list)
    databases: List[Dict[str, str]] = Field(default_factory=list)
    storage: List[Dict[str, str]] = Field(default_factory=list)
    background_jobs: List[Dict[str, str]] = Field(default_factory=list)


class BlueprintOnboardingGuide(BaseModel):
    """Onboarding guide (backward compat)."""

    recommended_reading_order: List[str] = Field(default_factory=list)
    recommended_modules: List[str] = Field(default_factory=list)
    high_attention_files: List[str] = Field(default_factory=list)
    notes: str


class BlueprintBuildPlanStep(BaseModel):
    """Build plan step (backward compat)."""

    step: int
    title: str
    description: str
    files_to_create: List[str] = Field(default_factory=list)


class BlueprintDataModel(BaseModel):
    """Data model (backward compat)."""

    name: str
    type: str
    file: str
    fields: List[Dict[str, Any]] = Field(default_factory=list)
    relations: List[str] = Field(default_factory=list)


class BlueprintDependencyGraph(BaseModel):
    """Dependency graph (backward compat)."""

    file_dependencies: List[Dict[str, Any]] = Field(default_factory=list)
    top_external_packages: List[Dict[str, Any]] = Field(default_factory=list)
    nodes: List[Dict[str, Any]] = Field(default_factory=list)
    edges: List[Dict[str, Any]] = Field(default_factory=list)


class BlueprintArchitectureDiagrams(BaseModel):
    """Architecture diagrams (backward compat)."""

    system_architecture: Dict[str, Any] = Field(default_factory=dict)
    service_diagram: Dict[str, Any] = Field(default_factory=dict)
    api_diagram: Dict[str, Any] = Field(default_factory=dict)
    dependency_diagram: Dict[str, Any] = Field(default_factory=dict)


class BlueprintDatabaseSchema(BaseModel):
    """Database schema (backward compat)."""

    db_type: Optional[str] = None
    tables: List[Dict[str, Any]] = Field(default_factory=list)
    total_tables: int = 0
    entity_diagram: Optional[str] = None
    relationships: List[Dict[str, Any]] = Field(default_factory=list)


class BlueprintMetadata(BaseModel):
    """Metadata (backward compat)."""

    total_files: int
    total_edges: int
    test_ratio: float
    languages: List[str] = Field(default_factory=list)
    architecture_style: str
    project_type: str
    apis_detected: int
    models_detected: int
    tables_detected: int
    env_vars_detected: int
    risks_detected: int
    gaps_detected: int
    domains_detected: int
    services_detected: int
    content_coverage_pct: int
    overall_confidence: int
    repo_category: Optional[RepoCategory] = None  # application, library, cli, etc.
    repo_structure: Optional[RepoStructure] = None  # monorepo, single_package, modular, layered, service


class BlueprintFullResponse(BaseModel):
    """
    Complete blueprint response — presentation layer consuming RepositoryBrain.

    This is the canonical schema returned by the Blueprint API.
    All factual content is derived from RepositoryBrain with full provenance.
    """

    repo_id: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now())
    generation_mode: str = "evidence_backed"
    llm_model: Optional[str] = None
    llm_status: Optional[Any] = None

    # v3 sections (evidence-backed)
    repository_overview: BlueprintRepositoryOverview
    architecture_analysis: BlueprintArchitectureAnalysis
    technology_stack: BlueprintTechnologyStack
    business_domains: List[BlueprintDomainItem] = Field(default_factory=list)
    service_architecture: List[BlueprintServiceItem] = Field(default_factory=list)
    api_architecture: List[BlueprintAPIEndpoint] = Field(default_factory=list)
    database_architecture: BlueprintDatabaseArchitecture
    core_workflows: List[BlueprintWorkflowItem] = Field(default_factory=list)
    security_considerations: List[BlueprintSecurityItem] = Field(default_factory=list)
    environment_variables: List[BlueprintEnvironmentVariable] = Field(default_factory=list)
    confidence_report: BlueprintConfidenceReport
    evidence_report: BlueprintEvidenceReport

    # v2 backward-compat keys
    project_overview: BlueprintProjectOverview
    architecture_overview: BlueprintArchitectureAnalysis
    major_modules: List[BlueprintMajorModule] = Field(default_factory=list)
    system_components: BlueprintSystemComponents
    onboarding_guide: BlueprintOnboardingGuide
    build_plan: List[BlueprintBuildPlanStep] = Field(default_factory=list)
    api_specification: List[BlueprintAPIEndpoint] = Field(default_factory=list)
    data_models: List[BlueprintDataModel] = Field(default_factory=list)
    configuration_map: List[BlueprintEnvironmentVariable] = Field(default_factory=list)
    dependency_graph: BlueprintDependencyGraph
    function_call_graph: List[Dict[str, Any]] = Field(default_factory=list)
    database_schema: BlueprintDatabaseSchema
    frontend_backend_map: List[Dict[str, Any]] = Field(default_factory=list)
    architecture_diagrams: BlueprintArchitectureDiagrams
    rebuild_prompts: BlueprintRebuildPrompts
    repository_risks: List[BlueprintRepositoryRisk] = Field(default_factory=list)
    gap_analysis: List[BlueprintGapItem] = Field(default_factory=list)
    coding_prompt: str
    metadata: BlueprintMetadata


# ============================================================================
# Generation Request/Response
# ============================================================================

class BlueprintGenerateRequest(BaseModel):
    """Request to generate a blueprint."""

    repository_id: str
    selected_entrypoint: Optional[str] = None
    generation_mode: str = "evidence_backed"  # "evidence_backed", "legacy"
    include_llm_enhancement: bool = True


class BlueprintSubSectionResponse(BaseModel):
    """Generic sub-section response."""

    repo_id: str
    section: str
    data: Any


# ============================================================================
# Validator Schemas
# ============================================================================

class BlueprintValidationIssue(BaseModel):
    """A validation issue found in a blueprint."""

    section: str
    field: str
    issue_type: str  # "missing_provenance", "low_confidence", "inconsistent", "missing_required"
    severity: str  # "error", "warning", "info"
    message: str
    expected_status: Optional[EvidenceStatus] = None
    actual_status: Optional[EvidenceStatus] = None


class BlueprintValidationResult(BaseModel):
    """Result of blueprint validation."""

    is_valid: bool
    overall_score: int  # 0-100
    issues: List[BlueprintValidationIssue] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    summary: Dict[str, Any] = Field(default_factory=dict)


class BlueprintValidationConfig(BaseModel):
    """Configuration for blueprint validation."""

    min_verifiable_coverage: float = 0.8  # 80% of claims must be VERIFIED/INFERRED
    min_overall_confidence: int = 50
    require_provenance_for: List[str] = Field(default_factory=lambda: [
        "technology_stack", "api_architecture", "architecture_analysis",
        "database_architecture", "service_architecture"
    ])
    reject_unknown_in: List[str] = Field(default_factory=lambda: [
        "technology_stack.frameworks", "api_architecture", "architecture_analysis"
    ])


# Forward reference resolution
ProvenancedValue.model_rebuild()
EvidenceRef.model_rebuild()
BlueprintFullResponse.model_rebuild()
BlueprintValidationResult.model_rebuild()