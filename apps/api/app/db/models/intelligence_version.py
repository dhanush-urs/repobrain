"""IntelligenceVersion — Intelligence version tracking."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IntelligenceVersion(Base):
    """Track intelligence versions for a repository."""
    __tablename__ = "intelligence_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Integer, nullable=False, default=True)  # Boolean as Integer for SQLite compatibility
    indexing_duration_seconds: Mapped[float] = mapped_column(Integer, nullable=False)
    total_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    components_stored: Mapped[str] = mapped_column(String(255), nullable=False)  # Comma-separated list
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), server_default=func.now())

    __table_args__ = (
        Index("ix_intelligence_version_repo", "repository_id", "version_number", unique=True),
        Index("ix_intelligence_version_active", "repository_id", "is_active"),
    )
