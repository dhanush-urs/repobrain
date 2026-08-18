"""IntelligenceWorkflowStep — Workflow step persistence."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IntelligenceWorkflowStep(Base):
    """A single step in a workflow."""
    __tablename__ = "intelligence_workflow_steps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    workflow_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("intelligence_workflows.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    symbol_id: Mapped[str] = mapped_column(String(255), nullable=False)
    symbol_name: Mapped[str] = mapped_column(String(255), nullable=False)
    symbol_type: Mapped[str] = mapped_column(String(50), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    step_type: Mapped[str] = mapped_column(String(50), nullable=False)  # entry, processing, exit, error, async
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    extra_data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON object
    intelligence_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_workflow_step_repo_version", "repository_id", "intelligence_version"),
        Index("ix_workflow_step_workflow_order", "workflow_id", "step_order"),
    )
