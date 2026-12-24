import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class PaperExtraction(Base):
    __tablename__ = "paper_extractions"

    __table_args__ = (
        UniqueConstraint(
            "processing_run_id",
            name="uq_paper_extraction_processing_run",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_paper_extraction_status",
        ),
        CheckConstraint(
            "page_count IS NULL OR page_count > 0",
            name="ck_paper_extraction_page_count",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    processing_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("paper_processing_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="queued",
        nullable=False,
    )

    page_count: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    extracted_text_key: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )

    extraction_method: Mapped[str] = mapped_column(
        String(100),
        default="pymupdf",
        nullable=False,
    )

    extraction_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    metadata_json: Mapped[dict | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    processing_run: Mapped["PaperProcessingRun"] = relationship(
        back_populates="extraction",
    )
