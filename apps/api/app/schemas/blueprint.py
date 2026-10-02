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


class EvidenceSourceType(str, Enum):
    """Type of evidence source — mirrors RepositoryBrain."""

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
    TEST = "test"
    IMPORT = "import"
    DOCKER_FILE = "docker_file"
    DATABASE = "database"
    CONFIG_FILE = "config_file"
    CONFIG_ANALYSIS = "config_analysis"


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


class BlueprintTechnologyItem(BaseModel):
    """A single technology in the stack with provenance."""

    name: str
    category: str
    status: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    version: Optional[str] = None


class BlueprintTechnologyStack(BaseModel):
    """Technology stack presentation from RepositoryBrain."""

    languages: List[BlueprintTechnologyItem] = Field(default_factory=list)
    frameworks: List[BlueprintTechnologyItem] = Field(default_factory=list)
    databases: List[BlueprintTechnologyItem] = Field(default_factory=list)
    infrastructure: List[BlueprintTechnologyItem] = Field(default_factory=list)
    ai_ml: List[BlueprintTechnologyItem] = Field(default_factory=list)
    queues: List[BlueprintTechnologyItem] = Field(default_factory=list)
    orms: List[BlueprintTechnologyItem] = Field(default_factory=list)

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