"""IntelligenceSymbolEdge — Symbol graph edge persistence."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IntelligenceSymbolEdge(Base):
    """Relationship edge between symbol nodes."""
    __tablename__ = "intelligence_symbol_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    target_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    edge_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    extra_data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON object
    confidence: Mapped[float] = mapped_column(Integer, nullable=False, default=1.0)
    intelligence_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_intel_symbol_edge_repo_version", "repository_id", "intelligence_version"),
        Index("ix_intel_symbol_edge_source_target", "source_id", "target_id"),
        Index("ix_intel_symbol_edge_type_repo", "edge_type", "repository_id"),
    )
