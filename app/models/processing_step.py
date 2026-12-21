import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,)

from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ProcessingStep(Base):
    __tablename__ = "processing_steps"
    __table_args__ = (
        UniqueConstraint(
            "processing_run_id",
            "step_name",
            name="uq_processing_run_step",
        ),
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'skipped')",
            name="ck_processing_step_status",
        ),
        CheckConstraint(
            "step_name IN ('pdf_extraction', 'section_detection', "
            "'table_figure_extraction', 'methodology_analysis', "
            "'experiment_specification')",
            name="ck_processing_step_name",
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

    step_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        nullable=False,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    output_summary: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    processing_run: Mapped["PaperProcessingRun"] = relationship(
        back_populates="steps",
    )