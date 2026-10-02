from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    repo_url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    default_branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    local_path: Mapped[str | None] = mapped_column(Text, nullable=True)

    provider: Mapped[str] = mapped_column(String(50), default="github", nullable=False)
    is_private: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False, index=True)
    primary_language: Mapped[str | None] = mapped_column(String(100), nullable=True)
    detected_languages: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_frameworks: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    # Advanced Intelligence State
    framework_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    architecture_class: Mapped[str | None] = mapped_column(String(100), nullable=True)
    repo_tier: Mapped[str | None] = mapped_column(String(20), nullable=True)
    repo_type: Mapped[str | None] = mapped_column(String(100), nullable=True)

    total_files: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_symbols: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Self-healing: last error surface and retry tracking
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    failure_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    failure_stage: Mapped[str | None] = mapped_column(String(50), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    traceback_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    parser_language: Mapped[str | None] = mapped_column(String(50), nullable=True)
    file_count_processed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_peak_mb: Mapped[float | None] = mapped_column(Integer, nullable=True)
    indexing_duration_sec: Mapped[float | None] = mapped_column(Integer, nullable=True)

    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lifetime_retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    watchdog_heal_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Telemetry and Execution modes
    indexing_mode: Mapped[str | None] = mapped_column(String(50), nullable=True)
    analysis_metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    branches = relationship("Branch", back_populates="repository", cascade="all, delete-orphan")
    files = relationship("File", back_populates="repository", cascade="all, delete-orphan")
    jobs = relationship("RepoJob", back_populates="repository", cascade="all, delete-orphan")
    snapshots = relationship("RepoSnapshot", back_populates="repository", cascade="all, delete-orphan")
    intelligence = relationship("RepoIntelligence", back_populates="repository", uselist=False, cascade="all, delete-orphan")
    pipeline_runs = relationship("RepositoryPipelineRun", back_populates="repository", cascade="all, delete-orphan")
    
    # ORM/Database Evidence (Part D)
    orm_models = relationship("OrmModelEvidence", back_populates="repository", cascade="all, delete-orphan")
    repository_evidence = relationship("RepositoryEvidence", back_populates="repository", cascade="all, delete-orphan")
    database_clients = relationship("DatabaseClientEvidence", back_populates="repository", cascade="all, delete-orphan")
    orm_queries = relationship("OrmQueryEvidence", back_populates="repository", cascade="all, delete-orphan")
    raw_sql = relationship("RawSqlEvidence", back_populates="repository", cascade="all, delete-orphan")
    database_engines = relationship("DatabaseEngineEvidence", back_populates="repository", cascade="all, delete-orphan")
    orm_evidence = relationship("OrmEvidence", back_populates="repository", uselist=False, cascade="all, delete-orphan")
