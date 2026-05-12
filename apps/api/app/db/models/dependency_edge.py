from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DependencyEdge(Base):
    __tablename__ = "dependency_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    source_file_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("files.id", ondelete="CASCADE"),
        nullable=True,
    )
    target_file_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("files.id", ondelete="CASCADE"),
        nullable=True,
    )

    edge_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    source_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_ref: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Evidence fields — populated by graph_builder_v2
    line_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decorator_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    http_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    code_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Verification fields
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    basis: Mapped[str | None] = mapped_column(String(50), nullable=True)  # "call_graph" | "inferred_import" | "semantic"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
