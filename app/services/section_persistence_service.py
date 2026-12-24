
import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import PaperSection


logger = logging.getLogger(__name__)


def persist_sections(
    db: Session,
    *,
    processing_run_id: UUID,
    sections: list,
) -> int:
    """
    Replace all detected sections for a processing run.

    Parent sections are inserted before their children so that
    parent_section_id can reference an existing database record.
    """

    try:
        db.query(PaperSection).filter(
            PaperSection.processing_run_id == processing_run_id
        ).delete(synchronize_session=False)

        db.flush()

        persisted = []

        for section in sections:
            parent_section_id = None

            if section.parent_index is not None:
                parent_section_id = persisted[
                    section.parent_index
                ].id

            record = PaperSection(
                processing_run_id=processing_run_id,
                parent_section_id=parent_section_id,
                position=section.position,
                original_heading=section.original_heading,
                canonical_key=section.canonical_key,
                proposed_key=section.proposed_key,
                classification_type=section.classification_type,
                content=section.content,
                start_page=section.start_page,
                end_page=section.end_page,
                confidence_score=section.confidence_score,
                classification_metadata=section.classification_metadata,
            )

            db.add(record)
            db.flush()

            persisted.append(record)

        db.commit()

        logger.info(
            "Persisted %s sections for processing run %s",
            len(persisted),
            processing_run_id,
        )

        return len(persisted)

    except Exception:
        db.rollback()
        logger.exception(
            "Failed to persist sections for processing run %s",
            processing_run_id,
        )
        raise
