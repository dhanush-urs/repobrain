from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class RepositoryPipelineRun(Base):
    __tablename__ = "repository_pipeline_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)

    current_stage: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    stage_status: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    worker_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    runtime_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)

    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    degraded_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # JSON to track individual stage durations and granular metrics:
    # {"clone": {"duration": 1500, "files": 50}, "parse": {...}}
    stage_metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True, default={})

    repository = relationship("Repository", back_populates="pipeline_runs")
