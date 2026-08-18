"""IntelligenceBrainSummary — Repository brain summary persistence."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IntelligenceBrainSummary(Base):
    """Individual repository brain summary."""
    __tablename__ = "intelligence_brain_summaries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    summary_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # repository, architecture, api, database, workflow, domain, security, deployment
    summary_data: Mapped[str] = mapped_column(Text, nullable=False)  # JSON object with full summary
    confidence: Mapped[float] = mapped_column(Integer, nullable=False, default=0.0)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    intelligence_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_brain_summary_repo_version", "repository_id", "intelligence_version"),
        Index("ix_brain_summary_type_repo", "summary_type", "repository_id"),
        Index("ix_brain_summary_unique", "repository_id", "summary_type", "intelligence_version", unique=True),
    )
