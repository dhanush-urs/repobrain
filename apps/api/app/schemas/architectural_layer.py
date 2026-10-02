"""
Architectural Layer Classification Schemas

Evidence-backed architectural layer classification for symbols:
CONTROLLER -> HANDLER -> SERVICE -> REPOSITORY -> DATABASE
MODEL_ENTITY, MIDDLEWARE, EXTERNAL_SERVICE

All classifications require actual repository evidence. No inference from naming conventions.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional, List
from datetime import datetime

from pydantic import BaseModel, Field, ConfigDict

from app.schemas.repository_brain import EvidenceStatus, EvidenceRef, EvidenceSourceType


class ArchitecturalLayer(str, Enum):
    """Architectural layer types in a typical layered architecture."""
    CONTROLLER = "CONTROLLER"           # API controllers, REST endpoints
    HANDLER = "HANDLER"                 # Request handlers, route handlers
    SERVICE = "SERVICE"                 # Business logic, use cases
    REPOSITORY = "REPOSITORY"           # Data access layer
    DATABASE = "DATABASE"               # Database connections, ORM clients
    MODEL_ENTITY = "MODEL_ENTITY"       # ORM models, entities, DTOs
    MIDDLEWARE = "MIDDLEWARE"           # Middleware, interceptors, filters
    EXTERNAL_SERVICE = "EXTERNAL_SERVICE"  # External API clients, third-party integrations


class ArchitecturalBasis(str, Enum):
    """Basis for architectural layer classification."""
    # Strong evidence (VERIFIED)
    SPRING_CONTROLLER_ANNOTATION = "spring_controller_annotation"
    SPRING_SERVICE_ANNOTATION = "spring_service_annotation"
    SPRING_REPOSITORY_ANNOTATION = "spring_repository_annotation"
    SPRING_ENTITY_ANNOTATION = "spring_entity_annotation"
    JPA_REPOSITORY_INTERFACE = "jpa_repository_interface"
    CRUD_REPOSITORY_INTERFACE = "crud_repository_interface"
    FASTAPI_ROUTE_HANDLER = "fastapi_route_handler"
    DJANGO_MODEL = "django_model"
    SQLALCHEMY_MODEL = "sqlalchemy_model"
    EXPRESS_ROUTE_HANDLER = "express_route_handler"
    NESTJS_CONTROLLER = "nestjs_controller"
    NESTJS_INJECTABLE = "nestjs_injectable"
    NEXTJS_API_ROUTE = "nextjs_api_route"
    ORM_MODEL_USAGE = "orm_model_usage"
    DATABASE_CLIENT = "database_client"
    
    # Medium evidence (INFERRED)
    IMPLEMENTS_KNOWN_INTERFACE = "implements_known_interface"
    FRAMEWORK_IMPORT = "framework_import"
    EXPLICIT_ARCHITECTURAL_API = "explicit_architectural_api"
    CALLS_VERIFIED_SERVICE = "calls_verified_service"
    CALLED_BY_VERIFIED_CONTROLLER = "called_by_verified_controller"
    CALLS_VERIFIED_REPOSITORY = "calls_verified_repository"
    READS_WRITES_VERIFIED_ENTITY = "reads_writes_verified_entity"
    
    # Supporting only (UNKNOWN)
    FILE_PATH = "file_path"
    DIRECTORY_NAME = "directory_name"
    CLASS_NAME = "class_name"
    METHOD_NAME = "method_name"


class ArchitecturalClassification(BaseModel):
    """Classification of a symbol into an architectural layer with full evidence."""
    model_config = ConfigDict(from_attributes=True)
    
    symbol_id: str
    symbol_name: str
    layer: ArchitecturalLayer
    provenance: EvidenceStatus
    confidence: int  # 0-100, numerical strength
    evidence: List[EvidenceRef] = Field(default_factory=list)
    source_file: Optional[str] = None
    line: Optional[int] = None
    end_line: Optional[int] = None
    basis: ArchitecturalBasis
    language: Optional[str] = None


class ArchitecturalLayerEvidence(BaseModel):
    """Aggregated architectural layer evidence for a repository."""
    model_config = ConfigDict(from_attributes=True)
    
    classifications: List[ArchitecturalClassification] = Field(default_factory=list)
    layer_counts: dict = Field(default_factory=dict)  # ArchitecturalLayer -> count
    verified_count: int = 0
    inferred_count: int = 0
    unknown_count: int = 0
    
    def add_classification(self, classification: ArchitecturalClassification):
        self.classifications.append(classification)
        self.layer_counts[classification.layer] = self.layer_counts.get(classification.layer, 0) + 1
        if classification.provenance == EvidenceStatus.VERIFIED:
            self.verified_count += 1
        elif classification.provenance == EvidenceStatus.INFERRED:
            self.inferred_count += 1
        else:
            self.unknown_count += 1
    
    def get_layer_symbols(self, layer: ArchitecturalLayer) -> List[ArchitecturalClassification]:
        return [c for c in self.classifications if c.layer == layer]
    
    def get_verified_symbols(self) -> List[ArchitecturalClassification]:
        return [c for c in self.classifications if c.provenance == EvidenceStatus.VERIFIED]
    
    def get_inferred_symbols(self) -> List[ArchitecturalClassification]:
        return [c for c in self.classifications if c.provenance == EvidenceStatus.INFERRED]


class ArchitecturalLayerRequest(BaseModel):
    """Request parameters for architectural layer classification."""
    repository_id: str
    include_unverified: bool = False
    max_depth: int = Field(default=10, ge=1, le=25)


class ArchitecturalLayerResponse(BaseModel):
    """Response containing architectural layer evidence."""
    evidence: ArchitecturalLayerEvidence
    build_time_ms: int
    warnings: List[str] = Field(default_factory=list)