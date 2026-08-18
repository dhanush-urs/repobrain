"""IntelligenceWorkflow — Workflow persistence."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IntelligenceWorkflow(Base):
    """Complete workflow with execution path."""
    __tablename__ = "intelligence_workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    workflow_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    workflow_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    entry_point: Mapped[str] = mapped_column(String(255), nullable=False)
    exit_points: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    confidence: Mapped[float] = mapped_column(Integer, nullable=False, default=0.0)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    extra_data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON object
    intelligence_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_workflow_repo_version", "repository_id", "intelligence_version"),
        Index("ix_workflow_type_repo", "workflow_type", "repository_id"),
    )
