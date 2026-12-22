"""SymbolEdge — Symbol-to-symbol relationship edge with evidence."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SymbolEdge(Base):
    """Symbol-to-symbol relationship edge with evidence."""
    __tablename__ = "symbol_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_symbol_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("symbols.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    target_symbol_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("symbols.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    edge_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="UNRESOLVED", index=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    basis: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("files.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_line: Mapped[int] = mapped_column(Integer, nullable=False)
    source_column: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_file_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("files.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_line: Mapped[int] = mapped_column(Integer, nullable=False)
    target_column: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float] = mapped_column(default=0.0, nullable=False)
    source_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_symbol_edge_repo_src", "repository_id", "source_symbol_id"),
        Index("ix_symbol_edge_repo_tgt", "repository_id", "target_symbol_id"),
        Index("ix_symbol_edges_type_repo", "edge_type", "repository_id"),
        Index("ix_symbol_edge_status", "status", "repository_id"),
        Index("ix_symbol_edge_verified", "verified", "repository_id", postgresql_where="verified = true"),
        Index("ix_symbol_edge_repo_src_tgt_type", "repository_id", "source_symbol_id", "target_symbol_id", "edge_type", unique=True),
    )