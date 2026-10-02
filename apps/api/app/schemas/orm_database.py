"""
ORM / Database Evidence Schemas

Evidence-backed ORM and database detection for repositories.
All classifications require actual repository evidence. No inference from naming conventions.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional, List
from datetime import datetime

from pydantic import BaseModel, Field, ConfigDict

from app.schemas.repository_brain import EvidenceStatus, EvidenceRef, EvidenceSourceType


class OrmFramework(str, Enum):
    """Supported ORM frameworks."""
    JPA = "JPA"
    HIBERNATE = "Hibernate"
    SQLALCHEMY = "SQLAlchemy"
    DJANGO = "Django"
    PRISMA = "Prisma"
    TYPEORM = "TypeORM"
    SEQUELIZE = "Sequelize"
    MONGOOSE = "Mongoose"
    ENTITY_FRAMEWORK = "EntityFramework"
    DOMAIN_DRIVEN = "DomainDriven"  # Generic DDD repository pattern


class OrmRelationshipType(str, Enum):
    """ORM relationship types."""
    ONE_TO_ONE = "ONE_TO_ONE"
    ONE_TO_MANY = "ONE_TO_MANY"
    MANY_TO_ONE = "MANY_TO_ONE"
    MANY_TO_MANY = "MANY_TO_MANY"


class DatabaseEngine(str, Enum):
    """Database engines - only when explicitly evidenced."""
    POSTGRESQL = "PostgreSQL"
    MYSQL = "MySQL"
    MARIADB = "MariaDB"
    SQLITE = "SQLite"
    SQL_SERVER = "SQL Server"
    ORACLE = "Oracle"
    MONGODB = "MongoDB"
    REDIS = "Redis"
    CASSANDRA = "Cassandra"
    DYNAMODB = "DynamoDB"
    COCKROACHDB = "CockroachDB"
    UNKNOWN = "Unknown"


class OrmColumnEvidence(BaseModel):
    """Evidence for a single ORM column/field."""
    model_config = ConfigDict(from_attributes=True)
    
    name: str
    column_name: Optional[str] = None
    data_type: Optional[str] = None
    is_primary_key: bool = False
    is_foreign_key: bool = False
    is_nullable: bool = True
    is_unique: bool = False
    is_generated: bool = False
    generated_strategy: Optional[str] = None
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class OrmRelationshipEvidence(BaseModel):
    """Evidence for an ORM relationship."""
    model_config = ConfigDict(from_attributes=True)
    
    source_entity: str
    target_entity: str
    relationship_type: OrmRelationshipType
    source_field: str
    target_field: str
    join_column: Optional[str] = None
    join_table: Optional[str] = None
    mapped_by: Optional[str] = None
    cascade: List[str] = Field(default_factory=list)
    fetch_type: Optional[str] = None
    orphan_removal: bool = False
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class OrmModelEvidence(BaseModel):
    """Evidence for an ORM model/entity."""
    model_config = ConfigDict(from_attributes=True)
    
    symbol_id: str
    name: str
    orm_framework: OrmFramework
    table_name: Optional[str] = None
    schema_name: Optional[str] = None
    columns: List[OrmColumnEvidence] = Field(default_factory=list)
    relationships: List[OrmRelationshipEvidence] = Field(default_factory=list)
    primary_keys: List[str] = Field(default_factory=list)
    indexes: List[str] = Field(default_factory=list)
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    language: Optional[str] = None
    file_path: Optional[str] = None
    line: Optional[int] = None
    end_line: Optional[int] = None


class RepositoryEvidence(BaseModel):
    """Evidence for a repository/data access layer."""
    model_config = ConfigDict(from_attributes=True)
    
    symbol_id: str
    name: str
    orm_framework: OrmFramework
    repository_type: str  # "JpaRepository", "CrudRepository", "DjangoManager", "PrismaModel", "TypeORMRepository", etc.
    entity_name: str
    base_interfaces: List[str] = Field(default_factory=list)
    custom_methods: List[str] = Field(default_factory=list)
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    language: Optional[str] = None
    file_path: Optional[str] = None
    line: Optional[int] = None
    end_line: Optional[int] = None


class DatabaseClientEvidence(BaseModel):
    """Evidence for a database client/connection."""
    model_config = ConfigDict(from_attributes=True)
    
    symbol_id: str
    name: str
    client_type: str  # "DataSource", "EntityManager", "PrismaClient", "Sequelize", "Mongoose", "SQLAlchemyEngine", "DjangoConnection"
    configuration: Optional[str] = None
    connection_string_present: bool = False
    database_engine: DatabaseEngine = DatabaseEngine.UNKNOWN
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    language: Optional[str] = None
    file_path: Optional[str] = None
    line: Optional[int] = None
    end_line: Optional[int] = None


class OrmQueryEvidence(BaseModel):
    """Evidence for an ORM query operation."""
    model_config = ConfigDict(from_attributes=True)
    
    symbol_id: str
    operation_type: str  # "find", "save", "delete", "update", "query", "execute", "raw_sql"
    entity_name: Optional[str] = None
    method_name: str
    query_text: Optional[str] = None
    parameters: List[str] = Field(default_factory=list)
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    language: Optional[str] = None
    file_path: Optional[str] = None
    line: Optional[int] = None
    end_line: Optional[int] = None


class RawSqlEvidence(BaseModel):
    """Evidence for raw SQL execution."""
    model_config = ConfigDict(from_attributes=True)
    
    symbol_id: str
    query_type: str  # "NATIVE_QUERY", "RAW_SQL", "JPQL", "HQL", "PLAIN_SQL"
    query_text: Optional[str] = None
    parameters: List[str] = Field(default_factory=list)
    is_parameterized: bool = True
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)
    language: Optional[str] = None
    file_path: Optional[str] = None
    line: Optional[int] = None
    end_line: Optional[int] = None


class DatabaseEngineEvidence(BaseModel):
    """Evidence for a specific database engine."""
    model_config = ConfigDict(from_attributes=True)
    
    engine: DatabaseEngine
    datasource_symbol_id: Optional[str] = None
    connection_properties: List[str] = Field(default_factory=list)
    dialect_class: Optional[str] = None
    driver_class: Optional[str] = None
    provenance: EvidenceStatus = EvidenceStatus.UNKNOWN
    evidence: List[EvidenceRef] = Field(default_factory=list)


class OrmEvidence(BaseModel):
    """Aggregated ORM/database evidence for a repository."""
    model_config = ConfigDict(from_attributes=True)
    
    models: List[OrmModelEvidence] = Field(default_factory=list)
    repositories: List[RepositoryEvidence] = Field(default_factory=list)
    database_clients: List[DatabaseClientEvidence] = Field(default_factory=list)
    queries: List[OrmQueryEvidence] = Field(default_factory=list)
    raw_sql: List[RawSqlEvidence] = Field(default_factory=list)
    database_engines: List[DatabaseEngineEvidence] = Field(default_factory=list)
    relationships: List[OrmRelationshipEvidence] = Field(default_factory=list)
    
    # Counts
    verified_models: int = 0
    inferred_models: int = 0
    unknown_models: int = 0
    verified_repositories: int = 0
    inferred_repositories: int = 0
    unknown_repositories: int = 0
    verified_clients: int = 0
    verified_queries: int = 0
    verified_raw_sql: int = 0
    verified_engines: int = 0


class OrmEvidenceRequest(BaseModel):
    """Request parameters for building ORM evidence."""
    repository_id: str
    include_unverified: bool = False
    max_depth: int = Field(default=10, ge=1, le=25)


class OrmEvidenceResponse(BaseModel):
    """Response containing ORM evidence."""
    evidence: OrmEvidence
    build_time_ms: int
    warnings: List[str] = Field(default_factory=list)