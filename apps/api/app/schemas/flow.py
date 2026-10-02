"""
Flow Tracing Schemas

Pydantic models for deterministic forward CALLS traversal.
The graph constructs the flow; the LLM only explains verified flows.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class FlowRelationshipType(str, Enum):
    """Types of relationships that drive execution flow."""

    CALLS = "CALLS"
    HANDLES = "HANDLES"


class FlowRelationshipStatus(str, Enum):
    """Confidence level of a relationship."""

    STATIC_VERIFIED = "STATIC_VERIFIED"
    STATIC_INFERRED = "STATIC_INFERRED"
    AMBIGUOUS = "AMBIGUOUS"
    UNRESOLVED = "UNRESOLVED"


class FlowBoundaryType(str, Enum):
    """Types of execution boundaries."""

    EXTERNAL = "EXTERNAL"
    UNRESOLVED = "UNRESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    MAX_DEPTH = "MAX_DEPTH"
    RECURSION = "RECURSION"
    TERMINAL = "TERMINAL"


class FlowTargetType(str, Enum):
    """Types of targets that can be traced for flow."""

    SYMBOL = "symbol"
    API_ENDPOINT = "api_endpoint"
    FILE = "file"


class FlowTarget(BaseModel):
    """Target for flow tracing."""

    type: FlowTargetType
    identifier: str

    @field_validator("identifier")
    @classmethod
    def identifier_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("identifier must not be empty")
        return v.strip()


class FlowNode(BaseModel):
    """A node in the execution flow graph."""

    symbol_id: str
    qualified_name: str
    symbol_type: str
    file_path: str
    line_number: Optional[int] = None
    repository_id: str


class FlowEdge(BaseModel):
    """A single relationship in an execution flow path."""

    source_symbol_id: str
    target_symbol_id: str
    source_symbol: str
    target_symbol: str
    relationship: FlowRelationshipType
    status: FlowRelationshipStatus
    basis: Optional[str] = None
    source_file: str
    source_line: Optional[int] = None
    target_file: str
    target_line: Optional[int] = None


class FlowPathSegment(BaseModel):
    """A single step in an execution flow path."""

    symbol: str
    file: str
    line: Optional[int] = None
    relationship: Optional[FlowRelationshipType] = None
    status: Optional[FlowRelationshipStatus] = None


class FlowPath(BaseModel):
    """A complete execution path from entry point through downstream calls."""

    segments: list[FlowPathSegment]
    edges: list[FlowEdge] = Field(default_factory=list)
    distance: int = 0

    @property
    def hop_count(self) -> int:
        return len(self.edges)


class FlowBoundary(BaseModel):
    """Represents an execution boundary where flow terminates."""

    type: FlowBoundaryType
    symbol_id: Optional[str] = None
    symbol: Optional[str] = None
    reason: str


class FlowEvidence(BaseModel):
    """Evidence for a single flow edge."""

    source_symbol: str
    target_symbol: str
    relationship: FlowRelationshipType
    status: FlowRelationshipStatus
    basis: Optional[str] = None
    source_file: str
    source_line: Optional[int] = None
    target_file: str
    target_line: Optional[int] = None


class FlowEvidenceSummary(BaseModel):
    """Summary of evidence quality across the flow."""

    total_edges: int
    verified_edges: int
    inferred_edges: int
    ambiguous_edges: int
    unresolved_edges: int
    boundaries: int

    @property
    def verification_rate(self) -> float:
        if self.total_edges == 0:
            return 0.0
        return self.verified_edges / self.total_edges


class FlowBlastRadius(BaseModel):
    """Summary of flow scope."""

    total_symbols: int = 0
    unique_files: int = 0
    max_depth_reached: int = 0
    branches: int = 0


class FlowTraceRequest(BaseModel):
    """Request for flow tracing."""

    target: FlowTarget
    max_depth: int = Field(default=10, ge=1, le=25)
    include_inferred: bool = False


class FlowTraceResponse(BaseModel):
    """Response for flow tracing."""

    target: FlowTarget
    paths: list[FlowPath] = Field(default_factory=list)
    blast_radius: FlowBlastRadius
    evidence: FlowEvidenceSummary
    boundaries: list[FlowBoundary] = Field(default_factory=list)
    message: Optional[str] = None

    model_config = {
        "json_schema_extra": {
            "example": {
                "target": {"type": "symbol", "identifier": "AuthService.login"},
                "paths": [
                    {
                        "segments": [
                            {"symbol": "AuthService.login", "file": "app/services/auth.py", "line": 18},
                            {"symbol": "UserRepository.findByEmail", "file": "app/repositories/user.py", "line": 42, "relationship": "CALLS", "status": "STATIC_VERIFIED"},
                            {"symbol": "Database.query", "file": "external/Database", "line": 1, "relationship": "CALLS", "status": "STATIC_VERIFIED"}
                        ],
                        "edges": [
                            {
                                "source_symbol_id": "sym_1",
                                "target_symbol_id": "sym_2",
                                "source_symbol": "AuthService.login",
                                "target_symbol": "UserRepository.findByEmail",
                                "relationship": "CALLS",
                                "status": "STATIC_VERIFIED",
                                "basis": "AST_CALL_RESOLUTION",
                                "source_file": "app/services/auth.py",
                                "source_line": 18,
                                "target_file": "app/repositories/user.py",
                                "target_line": 42
                            }
                        ],
                        "distance": 2
                    }
                ],
                "blast_radius": {"total_symbols": 3, "unique_files": 2, "max_depth_reached": 2, "branches": 1},
                "evidence": {"total_edges": 2, "verified_edges": 2, "inferred_edges": 0, "ambiguous_edges": 0, "unresolved_edges": 0, "boundaries": 1},
                "boundaries": [{"type": "EXTERNAL", "symbol": "Database.query", "reason": "External library call"}],
                "message": None
            }
        }
    }