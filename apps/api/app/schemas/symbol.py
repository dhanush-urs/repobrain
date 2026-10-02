from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict


class SymbolRelationshipType(str, Enum):
    DEFINES = "DEFINES"
    CALLS = "CALLS"
    CALLED_BY = "CALLED_BY"
    REFERENCES = "REFERENCES"
    IMPORTS = "IMPORTS"
    INHERITS = "INHERITS"
    IMPLEMENTS = "IMPLEMENTS"
    OVERRIDES = "OVERRIDES"
    CONSTRUCTS = "CONSTRUCTS"
    READS = "READS"
    WRITES = "WRITES"
    THROWS = "THROWS"
    CATCHES = "CATCHES"
    RETURNS = "RETURNS"
    ACCESSES = "ACCESSES"
    HANDLES = "HANDLES"


class SymbolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    repository_id: str
    file_id: str
    name: str
    symbol_type: str
    signature: str | None
    start_line: int
    end_line: int
    created_at: datetime


class SymbolListResponse(BaseModel):
    items: list[SymbolResponse]
    total: int


class SymbolEdgeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    repository_id: str
    source_symbol_id: str
    target_symbol_id: str
    edge_type: SymbolRelationshipType
    status: str
    verified: bool
    basis: str | None
    source_file_id: str
    source_line: int
    source_column: int | None
    target_file_id: str
    target_line: int
    target_column: int | None
    confidence: float
    source_context: str | None
    target_context: str | None
    created_at: datetime


class SymbolGraphResponse(BaseModel):
    symbols: list[SymbolResponse]
    edges: list[SymbolEdgeResponse]
