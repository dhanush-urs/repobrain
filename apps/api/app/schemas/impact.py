"""
Impact Analysis Schemas

Pydantic models for Impact Analysis API and internal data structures.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class ImpactRelationshipType(str, Enum):
    """Types of relationships that can cause impact."""

    CALLS = "CALLS"
    HANDLES = "HANDLES"
    REFERENCES = "REFERENCES"
    INHERITS = "INHERITS"
    IMPLEMENTS = "IMPLEMENTS"
    IMPORTS = "IMPORTS"
    DEFINES = "DEFINES"


class ImpactRelationshipStatus(str, Enum):
    """Confidence level of a relationship."""

    STATIC_VERIFIED = "STATIC_VERIFIED"
    STATIC_INFERRED = "STATIC_INFERRED"
    DYNAMIC_POSSIBLE = "DYNAMIC_POSSIBLE"
    AMBIGUOUS = "AMBIGUOUS"
    UNRESOLVED = "UNRESOLVED"


class ImpactCategory(str, Enum):
    """Categories of impact for separation."""

    EXECUTION = "execution_impact"
    API = "api_impact"
    TEST = "test_impact"
    REFERENCE = "reference_impact"
    INHERITANCE = "inheritance_impact"
    IMPLEMENTATION = "implementation_impact"
    MODULE = "module_impact"


class TargetType(str, Enum):
    """Types of targets that can be analyzed for impact."""

    SYMBOL = "symbol"
    FILE = "file"
    API_ENDPOINT = "api_endpoint"


class ImpactTargetType(str, Enum):
    """Types of targets that can be analyzed for impact (API input)."""

    SYMBOL = "symbol"
    FILE = "file"
    API_ENDPOINT = "api_endpoint"


class EvidenceRef(BaseModel):
    """Reference to source code evidence for a relationship."""

    file: str
    line: Optional[int] = None
    column: Optional[int] = None
    context: Optional[str] = None


class ImpactRelationship(BaseModel):
    """A single relationship in an impact path."""

    source_symbol: str
    target_symbol: str
    relationship_type: ImpactRelationshipType
    status: ImpactRelationshipStatus
    source_file: str
    source_line: Optional[int] = None
    target_file: str
    target_line: Optional[int] = None
    basis: Optional[str] = None
    evidence: Optional[EvidenceRef] = None


class ImpactPathSegment(BaseModel):
    """A single step in an impact path."""

    symbol: str
    file: str
    line: Optional[int] = None
    relationship: Optional[ImpactRelationshipType] = None
    status: Optional[ImpactRelationshipStatus] = None


class ImpactPath(BaseModel):
    """A complete path from target to impacted entity."""

    segments: list[ImpactPathSegment]

    @property
    def distance(self) -> int:
        return len(self.segments)

    def to_string(self) -> str:
        """Convert path to human-readable string."""
        if not self.segments:
            return ""
        parts = []
        for i, seg in enumerate(self.segments):
            if i == 0:
                parts.append(f"{seg.symbol} [{seg.file}:{seg.line}]" if seg.line else seg.symbol)
            else:
                rel = seg.relationship.value if seg.relationship else "→"
                parts.append(f"{rel} {seg.symbol} [{seg.file}:{seg.line}]" if seg.line else f"{rel} {seg.symbol}")
        return " → ".join(parts)


class ImpactEntity(BaseModel):
    """An entity that is impacted by the target."""

    identifier: str
    entity_type: Literal["symbol", "file", "api_endpoint", "test"]
    distance: int
    category: ImpactCategory
    path: ImpactPath
    relationships: list[ImpactRelationship] = []
    status: ImpactRelationshipStatus


class BlastRadius(BaseModel):
    """Summary of impact scope."""

    direct_symbols: int = 0
    transitive_symbols: int = 0
    affected_files: int = 0
    affected_endpoints: int = 0
    affected_tests: int = 0
    affected_modules: int = 0
    possible_runtime_symbols: int = 0

    @property
    def total_symbols(self) -> int:
        return self.direct_symbols + self.transitive_symbols

    @property
    def is_empty(self) -> bool:
        return (
            self.direct_symbols == 0
            and self.transitive_symbols == 0
            and self.affected_files == 0
            and self.affected_endpoints == 0
            and self.affected_tests == 0
            and self.affected_modules == 0
        )


class ImpactResult(BaseModel):
    """Complete impact analysis result."""

    target: "ImpactTarget"
    execution_impact: list[ImpactEntity] = Field(default_factory=list)
    api_impact: list[ImpactEntity] = Field(default_factory=list)
    test_impact: list[ImpactEntity] = Field(default_factory=list)
    reference_impact: list[ImpactEntity] = Field(default_factory=list)
    inheritance_impact: list[ImpactEntity] = Field(default_factory=list)
    implementation_impact: list[ImpactEntity] = Field(default_factory=list)
    module_impact: list[ImpactEntity] = Field(default_factory=list)
    possible_runtime_impact: list[ImpactEntity] = Field(default_factory=list)
    blast_radius: BlastRadius
    message: Optional[str] = None


class ImpactTarget(BaseModel):
    """Target for impact analysis."""

    type: ImpactTargetType
    identifier: str

    @field_validator("identifier")
    @classmethod
    def identifier_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("identifier must not be empty")
        return v.strip()


# API Request/Response Models
class ImpactAnalysisRequest(BaseModel):
    """Request for impact analysis."""

    target: ImpactTarget
    max_depth: Optional[int] = Field(default=10, ge=1, le=25)
    include_inferred: bool = False


class ImpactAnalysisResponse(BaseModel):
    """Response for impact analysis."""

    target: ImpactTarget
    execution_impact: list[ImpactEntity] = Field(default_factory=list)
    api_impact: list[ImpactEntity] = Field(default_factory=list)
    test_impact: list[ImpactEntity] = Field(default_factory=list)
    reference_impact: list[ImpactEntity] = Field(default_factory=list)
    inheritance_impact: list[ImpactEntity] = Field(default_factory=list)
    implementation_impact: list[ImpactEntity] = Field(default_factory=list)
    module_impact: list[ImpactEntity] = Field(default_factory=list)
    possible_runtime_impact: list[ImpactEntity] = Field(default_factory=list)
    blast_radius: BlastRadius
    message: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "target": {"type": "symbol", "identifier": "AuthService.login"},
                "execution_impact": [
                    {
                        "identifier": "AuthController.login",
                        "entity_type": "symbol",
                        "distance": 1,
                        "category": "execution_impact",
                        "path": {
                            "segments": [
                                {"symbol": "AuthController.login", "file": "app/controllers/auth.py", "line": 42},
                                {"symbol": "AuthService.login", "file": "app/services/auth.py", "line": 18, "relationship": "CALLS", "status": "STATIC_VERIFIED"}
                            ]
                        },
                        "relationships": [
                            {
                                "source_symbol": "AuthController.login",
                                "target_symbol": "AuthService.login",
                                "relationship_type": "CALLS",
                                "status": "STATIC_VERIFIED",
                                "source_file": "app/controllers/auth.py",
                                "source_line": 42,
                                "target_file": "app/services/auth.py",
                                "target_line": 18,
                                "basis": "AST_CALL_RESOLUTION"
                            }
                        ],
                        "status": "STATIC_VERIFIED"
                    }
                ],
                "api_impact": [
                    {
                        "identifier": "POST /login",
                        "entity_type": "api_endpoint",
                        "distance": 2,
                        "category": "api_impact",
                        "path": {
                            "segments": [
                                {"symbol": "POST /login", "file": "app/controllers/auth.py", "line": 10},
                                {"symbol": "AuthController.login", "file": "app/controllers/auth.py", "line": 42, "relationship": "HANDLES", "status": "STATIC_VERIFIED"},
                                {"symbol": "AuthService.login", "file": "app/services/auth.py", "line": 18, "relationship": "CALLS", "status": "STATIC_VERIFIED"}
                            ]
                        },
                        "relationships": [
                            {"source_symbol": "POST /login", "target_symbol": "AuthController.login", "relationship_type": "HANDLES", "status": "STATIC_VERIFIED", "source_file": "app/controllers/auth.py", "source_line": 10, "target_file": "app/controllers/auth.py", "target_line": 42, "basis": "ROUTE_DETECTION"},
                            {"source_symbol": "AuthController.login", "target_symbol": "AuthService.login", "relationship_type": "CALLS", "status": "STATIC_VERIFIED", "source_file": "app/controllers/auth.py", "source_line": 42, "target_file": "app/services/auth.py", "target_line": 18, "basis": "AST_CALL_RESOLUTION"}
                        ],
                        "status": "STATIC_VERIFIED"
                    }
                ],
                "test_impact": [],
                "reference_impact": [],
                "inheritance_impact": [],
                "implementation_impact": [],
                "module_impact": [],
                "blast_radius": {
                    "direct_symbols": 1,
                    "transitive_symbols": 0,
                    "affected_files": 1,
                    "affected_endpoints": 1,
                    "affected_tests": 0,
                    "affected_modules": 1
                }
            }
        }