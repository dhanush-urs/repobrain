"""
API Execution Graph Schemas

Evidence-backed API execution path tracing:
API Endpoint -> Handler -> Service -> Repository -> Database/ORM

All edges require actual repository evidence. No inference from naming conventions.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional, List
from datetime import datetime

from pydantic import BaseModel, Field, ConfigDict

from app.schemas.repository_brain import EvidenceStatus, EvidenceRef


class ExecutionEdgeType(str, Enum):
    """Types of execution edges in the API execution graph."""
    HANDLES = "HANDLES"           # API endpoint -> handler function
    CALLS = "CALLS"               # Function calls function
    READS = "READS"               # Reads from database/table
    WRITES = "WRITES"             # Writes to database/table
    CONSTRUCTS = "CONSTRUCTS"     # Instantiates object
    RAW_SQL = "RAW_SQL"           # Executes raw SQL


class UnresolvedLink(BaseModel):
    """A link in the execution chain that could not be resolved."""
    model_config = ConfigDict(from_attributes=True)

    from_node: str
    from_type: str
    reason: str
    expected_target_type: str
    expected_target_name: Optional[str] = None

    def __getitem__(self, key: str):
        """Allow dictionary-style access for backward compatibility with tests."""
        return getattr(self, key)


class APIEndpointNode(BaseModel):
    """An API endpoint with its handler evidence."""
    model_config = ConfigDict(from_attributes=True)

    method: str                           # GET, POST, PUT, DELETE, PATCH
    path: str                             # /api/users/{id}
    handler_symbol_id: Optional[str] = None
    handler_name: Optional[str] = None
    handler_file: Optional[str] = None
    handler_line: Optional[int] = None
    framework: Optional[str] = None       # FastAPI, Express, Spring, etc.
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence: List[EvidenceRef] = Field(default_factory=list)


class HandlerNode(BaseModel):
    """Handler function that processes an API endpoint."""
    model_config = ConfigDict(from_attributes=True)

    symbol_id: str
    name: str
    file_path: str
    line: int
    calls_service: List[str] = Field(default_factory=list)  # Service symbols called
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence: List[EvidenceRef] = Field(default_factory=list)


class ServiceNode(BaseModel):
    """Service layer function that implements business logic."""
    model_config = ConfigDict(from_attributes=True)

    symbol_id: str
    name: str
    file_path: str
    line: int
    calls_repository: List[str] = Field(default_factory=list)  # Repository symbols called
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence: List[EvidenceRef] = Field(default_factory=list)


class RepositoryNode(BaseModel):
    """Data access layer function that interacts with database."""
    model_config = ConfigDict(from_attributes=True)

    symbol_id: str
    name: str
    file_path: str
    line: int
    accesses_table: List[str] = Field(default_factory=list)  # Database tables/collections accessed
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence: List[EvidenceRef] = Field(default_factory=list)


class DatabaseNode(BaseModel):
    """Database table or ORM model."""
    model_config = ConfigDict(from_attributes=True)

    table_name: str
    columns: List[str] = Field(default_factory=list)
    orm_model_symbol_id: Optional[str] = None
    orm_framework: Optional[str] = None
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence: List[EvidenceRef] = Field(default_factory=list)


class ExecutionEdge(BaseModel):
    """An edge in the execution graph with full provenance."""
    model_config = ConfigDict(from_attributes=True)

    source_type: str                     # "endpoint", "handler", "service", "repository"
    source_id: str                       # symbol_id or endpoint identifier
    target_type: str                     # "handler", "service", "repository", "database"
    target_id: str
    edge_type: ExecutionEdgeType
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence: List[EvidenceRef] = Field(default_factory=list)


class APIExecutionGraph(BaseModel):
    """Complete API execution graph with evidence-backed edges."""
    model_config = ConfigDict(from_attributes=True)

    endpoints: List[APIEndpointNode] = Field(default_factory=list)
    handlers: List[HandlerNode] = Field(default_factory=list)
    services: List[ServiceNode] = Field(default_factory=list)
    repositories: List[RepositoryNode] = Field(default_factory=list)
    databases: List[DatabaseNode] = Field(default_factory=list)
    edges: List[ExecutionEdge] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)
    status: str = "COMPLETE"  # COMPLETE or PARTIAL
    unresolved_links: List[UnresolvedLink] = Field(default_factory=list)


class APIExecutionGraphRequest(BaseModel):
    """Request parameters for building API execution graph."""
    repository_id: str
    include_unverified: bool = False
    max_depth: int = Field(default=10, ge=1, le=25)


class APIExecutionGraphResponse(BaseModel):
    """Response containing the API execution graph."""
    graph: APIExecutionGraph
    build_time_ms: int
    warnings: List[str] = Field(default_factory=list)