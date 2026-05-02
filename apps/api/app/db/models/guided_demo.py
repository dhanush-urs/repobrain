"""GuidedDemo — persisted structured walkthrough artifact per repository."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class GuidedDemo(Base):
    __tablename__ = "guided_demos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    repository_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        unique=True,  # one artifact per repo (upsert pattern)
    )

    # Full JSON blob of the generated demo
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Generation metadata
    generation_mode: Mapped[str] = mapped_column(String(50), default="deterministic", nullable=False)
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)

    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    repository = relationship("Repository", backref="guided_demo", uselist=False)
