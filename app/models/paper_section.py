import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Float,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

class PaperSection(Base):
    __tablename__ = "paper_sections"

    __table_args__ = (
        UniqueConstraint(
            "processing_run_id",
            "position",
            name="uq_paper_section_position",
        ),
        CheckConstraint(
            "classification_type IN ('canonical', 'custom', 'unclassified')",
            name="ck_paper_section_classification_type",
        ),
        CheckConstraint(
            "start_page IS NULL OR start_page > 0",
            name="ck_paper_section_start_page",
        ),
        CheckConstraint(
            "end_page IS NULL OR end_page > 0",
            name="ck_paper_section_end_page",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR "
            "(confidence_score >= 0 AND confidence_score <= 1)",
            name="ck_paper_section_confidence",
        ),
        CheckConstraint(
            "end_page IS NULL OR start_page IS NULL OR end_page >= start_page",
            name="ck_paper_section_page_range",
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

    parent_section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("paper_sections.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Exact heading as it appears in the original paper.
    original_heading: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    canonical_key: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    # AI-proposed category when no existing category fits.
    proposed_key: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    classification_type: Mapped[str] = mapped_column(
        String(30),
        default="unclassified",
        nullable=False,
    )

    content: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    start_page: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    end_page: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    confidence_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    classification_metadata: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    processing_run: Mapped["PaperProcessingRun"] = relationship(
        back_populates="sections",
    )

    parent: Mapped["PaperSection | None"] = relationship(
        back_populates="children",
        remote_side="PaperSection.id",
    )

    children: Mapped[list["PaperSection"]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
    )
