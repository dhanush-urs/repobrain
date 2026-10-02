"""
ORM Evidence Database Models

Persisted ORM/Database detection evidence from Part D parsers.
All classifications require actual repository evidence. No inference from naming conventions.
"""
from __future__ import annotations

import enum
from typing import Optional, List
from datetime import datetime

from sqlalchemy import String, Text, ForeignKey, Enum as SQLEnum, Integer, DateTime, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.schemas.repository_brain import EvidenceStatus, EvidenceSourceType


class OrmFramework(str, enum.Enum):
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
    DOMAIN_DRIVEN = "DomainDriven"


class OrmRelationshipType(str, enum.Enum):
    """ORM relationship types."""
    ONE_TO_ONE = "ONE_TO_ONE"
    ONE_TO_MANY = "ONE_TO_MANY"
    MANY_TO_ONE = "MANY_TO_ONE"
    MANY_TO_MANY = "MANY_TO_MANY"


class DatabaseEngine(str, enum.Enum):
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


class OrmColumnEvidence(Base):
    """Evidence for a single ORM column/field."""
    __tablename__ = "orm_column_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    orm_model_id: Mapped[str] = mapped_column(String(64), ForeignKey("orm_model_evidence.id", ondelete="CASCADE"), index=True)
    
    name: Mapped[str] = mapped_column(String(255))
    column_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    data_type: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_primary_key: Mapped[bool] = mapped_column(default=False)
    is_foreign_key: Mapped[bool] = mapped_column(default=False)
    is_nullable: Mapped[bool] = mapped_column(default=True)
    is_unique: Mapped[bool] = mapped_column(default=False)
    is_generated: Mapped[bool] = mapped_column(default=False)
    generated_strategy: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    length: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    precision: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    scale: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    
    # Relationships
    orm_model: Mapped["OrmModelEvidence"] = relationship(back_populates="columns")


class OrmRelationshipEvidence(Base):
    """Evidence for an ORM relationship."""
    __tablename__ = "orm_relationship_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    orm_model_id: Mapped[str] = mapped_column(String(64), ForeignKey("orm_model_evidence.id", ondelete="CASCADE"), index=True)
    
    source_entity: Mapped[str] = mapped_column(String(255))
    target_entity: Mapped[str] = mapped_column(String(255))
    relationship_type: Mapped[OrmRelationshipType] = mapped_column(SQLEnum(OrmRelationshipType))
    source_field: Mapped[str] = mapped_column(String(255))
    target_field: Mapped[str] = mapped_column(String(255))
    join_column: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    join_table: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    mapped_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    cascade: Mapped[List] = mapped_column(JSON, default=[])
    fetch_type: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    orphan_removal: Mapped[bool] = mapped_column(default=False)
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    
    # Relationships
    orm_model: Mapped["OrmModelEvidence"] = relationship(back_populates="relationships")


class OrmModelEvidence(Base):
    """Evidence for an ORM model/entity."""
    __tablename__ = "orm_model_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    
    symbol_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(255))
    orm_framework: Mapped[OrmFramework] = mapped_column(SQLEnum(OrmFramework))
    table_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    schema_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    primary_keys: Mapped[List] = mapped_column(JSON, default=[])
    indexes: Mapped[List] = mapped_column(JSON, default=[])
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    language: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    line: Mapped[Optional[int]] = mapped_column(nullable=True)
    end_line: Mapped[Optional[int]] = mapped_column(nullable=True)
    
    # Relationships
    repository: Mapped["Repository"] = relationship(back_populates="orm_models")
    columns: Mapped[List["OrmColumnEvidence"]] = relationship(back_populates="orm_model", cascade="all, delete-orphan")
    relationships: Mapped[List["OrmRelationshipEvidence"]] = relationship(back_populates="orm_model", cascade="all, delete-orphan")
    
    # Indexes
    __table_args__ = (
        Index("ix_orm_model_repo_framework", "repository_id", "orm_framework"),
        Index("ix_orm_model_symbol", "symbol_id"),
    )


class RepositoryEvidence(Base):
    """Evidence for a repository/data access layer."""
    __tablename__ = "repository_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    
    symbol_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(255))
    orm_framework: Mapped[OrmFramework] = mapped_column(SQLEnum(OrmFramework))
    repository_type: Mapped[str] = mapped_column(String(255))
    entity_name: Mapped[str] = mapped_column(String(255))
    base_interfaces: Mapped[List] = mapped_column(JSON, default=[])
    custom_methods: Mapped[List] = mapped_column(JSON, default=[])
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    language: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    line: Mapped[Optional[int]] = mapped_column(nullable=True)
    end_line: Mapped[Optional[int]] = mapped_column(nullable=True)
    
    # Relationships
    repository: Mapped["Repository"] = relationship(back_populates="repository_evidence")


class DatabaseClientEvidence(Base):
    """Evidence for a database client/connection."""
    __tablename__ = "database_client_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    
    symbol_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(255))
    client_type: Mapped[str] = mapped_column(String(255))
    configuration: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    connection_string_present: Mapped[bool] = mapped_column(default=False)
    database_engine: Mapped[DatabaseEngine] = mapped_column(SQLEnum(DatabaseEngine), default=DatabaseEngine.UNKNOWN)
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    language: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    line: Mapped[Optional[int]] = mapped_column(nullable=True)
    end_line: Mapped[Optional[int]] = mapped_column(nullable=True)
    
    # Relationships
    repository: Mapped["Repository"] = relationship(back_populates="database_clients")


class OrmQueryEvidence(Base):
    """Evidence for an ORM query operation."""
    __tablename__ = "orm_query_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    
    symbol_id: Mapped[str] = mapped_column(String(64), index=True)
    operation_type: Mapped[str] = mapped_column(String(50))
    entity_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    method_name: Mapped[str] = mapped_column(String(255))
    query_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parameters: Mapped[List] = mapped_column(JSON, default=[])
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    language: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    line: Mapped[Optional[int]] = mapped_column(nullable=True)
    end_line: Mapped[Optional[int]] = mapped_column(nullable=True)
    
    # Relationships
    repository: Mapped["Repository"] = relationship(back_populates="orm_queries")


class RawSqlEvidence(Base):
    """Evidence for raw SQL execution."""
    __tablename__ = "raw_sql_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    
    symbol_id: Mapped[str] = mapped_column(String(64), index=True)
    query_type: Mapped[str] = mapped_column(String(50))
    query_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parameters: Mapped[List] = mapped_column(JSON, default=[])
    is_parameterized: Mapped[bool] = mapped_column(default=True)
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    language: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    line: Mapped[Optional[int]] = mapped_column(nullable=True)
    end_line: Mapped[Optional[int]] = mapped_column(nullable=True)
    
    # Relationships
    repository: Mapped["Repository"] = relationship(back_populates="raw_sql")


class DatabaseEngineEvidence(Base):
    """Evidence for a specific database engine."""
    __tablename__ = "database_engine_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    
    engine: Mapped[DatabaseEngine] = mapped_column(SQLEnum(DatabaseEngine))
    datasource_symbol_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    connection_properties: Mapped[List] = mapped_column(JSON, default=[])
    dialect_class: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    driver_class: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    provenance: Mapped[EvidenceStatus] = mapped_column(SQLEnum(EvidenceStatus), default=EvidenceStatus.UNKNOWN)
    evidence: Mapped[List] = mapped_column(JSON, default=[])
    
    # Relationships
    repository: Mapped["Repository"] = relationship(back_populates="database_engines")


class OrmEvidence(Base):
    """Aggregated ORM/database evidence for a repository."""
    __tablename__ = "orm_evidence"
    
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(String(64), ForeignKey("repositories.id", ondelete="CASCADE"), unique=True, index=True)
    
    # Aggregated evidence (stored as JSON for flexibility)
    models: Mapped[List] = mapped_column(JSON, default=[])
    repositories: Mapped[List] = mapped_column(JSON, default=[])
    database_clients: Mapped[List] = mapped_column(JSON, default=[])
    queries: Mapped[List] = mapped_column(JSON, default=[])
    raw_sql: Mapped[List] = mapped_column(JSON, default=[])
    database_engines: Mapped[List] = mapped_column(JSON, default=[])
    relationships: Mapped[List] = mapped_column(JSON, default=[])
    
    # Counts
    verified_models: Mapped[int] = mapped_column(default=0)
    inferred_models: Mapped[int] = mapped_column(default=0)
    unknown_models: Mapped[int] = mapped_column(default=0)
    verified_repositories: Mapped[int] = mapped_column(default=0)
    inferred_repositories: Mapped[int] = mapped_column(default=0)
    unknown_repositories: Mapped[int] = mapped_column(default=0)
    verified_clients: Mapped[int] = mapped_column(default=0)
    verified_queries: Mapped[int] = mapped_column(default=0)
    verified_raw_sql: Mapped[int] = mapped_column(default=0)
    verified_engines: Mapped[int] = mapped_column(default=0)
    
    # Relationships
    repository: Mapped["Repository"] = relationship(back_populates="orm_evidence")