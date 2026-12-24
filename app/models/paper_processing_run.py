import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

class PaperProcessingRun(Base):
    __tablename__ = "paper_processing_runs"
    __table_args__ = (
        UniqueConstraint(
            "paper_id",
            "attempt_number",
            name="uq_paper_processing_attempt",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_processing_run_status",
        ),
        CheckConstraint(
            "attempt_number > 0",
            name="ck_processing_attempt_positive",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("papers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="queued",
        nullable=False,
    )

    pipeline_version: Mapped[str | None] = mapped_column(
        String(50),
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

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    paper: Mapped["Paper"] = relationship(
        back_populates="processing_runs",
    )
    steps: Mapped[list["ProcessingStep"]] = relationship(
        back_populates="processing_run",
        cascade="all, delete-orphan",
    )

    sections: Mapped[list["PaperSection"]] = relationship(
    back_populates="processing_run",
    cascade="all, delete-orphan",
    )
    extraction: Mapped["PaperExtraction | None"] = relationship(
        back_populates="processing_run",
        cascade="all, delete-orphan",
        uselist=False,
    )
    jobs: Mapped[list["ProcessingJob"]] = relationship(
    back_populates="processing_run",
    cascade="all, delete-orphan",
    )