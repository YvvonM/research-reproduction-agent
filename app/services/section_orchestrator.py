
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import PaperProcessingRun, ProcessingStep, PaperSection
from app.services.section_detection_service import detect_sections
from app.services.section_persistence_service import persist_sections
from app.storage.r2 import download_file


logger = logging.getLogger(__name__)


def process_paper_sections(
    db: Session,
    processing_run_id: UUID,
) -> int:
    """
    Detect and persist paper sections after successful PDF extraction.

    The Celery task controls the overall processing-run status.
    """

    run = (
        db.query(PaperProcessingRun)
        .filter(PaperProcessingRun.id == processing_run_id)
        .one_or_none()
    )

    if run is None:
        raise ValueError(
            f"Processing run not found: {processing_run_id}"
        )

    if run.paper is None:
        raise ValueError("Processing run has no associated paper.")

    if run.status == "cancelled":
        raise ValueError("Cannot process a cancelled run.")

    extraction = run.extraction

    if (
        extraction is None
        or extraction.status != "succeeded"
        or not extraction.extracted_text_key
    ):
        raise ValueError(
            "PDF extraction must succeed before section detection."
        )

    step = (
        db.query(ProcessingStep)
        .filter(
            ProcessingStep.processing_run_id == processing_run_id,
            ProcessingStep.step_name == "section_detection",
        )
        .one_or_none()
    )

    if step is None:
        raise ValueError("Section detection processing step not found.")

    if run.status == "succeeded":
        existing_sections = (
            db.query(PaperSection)
            .filter(PaperSection.processing_run_id == run.id)
            .count()
        )

        expected_count = None

        if step.output_summary:
            expected_count = step.output_summary.get("section_count")

        if (
            step.status == "succeeded"
            and expected_count is not None
            and existing_sections == expected_count
            and existing_sections > 0
        ):
            return existing_sections

        raise ValueError(
            "Processing run is already succeeded, but its section "
            "records are inconsistent. Refusing to reopen the run."
        )

    # A successful step is only trusted if its persisted section
    # records still exist.
    if step.status == "succeeded":
        persisted_count = (
            db.query(PaperSection)
            .filter(
                PaperSection.processing_run_id == processing_run_id
            )
            .count()
        )

        expected_count = (
            (step.output_summary or {}).get("section_count")
        )

        if (
            persisted_count > 0
            and expected_count is not None
            and persisted_count == expected_count
        ):
            return persisted_count

        logger.warning(
            "Section step for run %s was marked succeeded, "
            "but persisted section count was %s (expected %s). "
            "Re-running section detection.",
            processing_run_id,
            persisted_count,
            expected_count,
        )

    now = datetime.now(timezone.utc)

    try:
        run.status = "running"
        run.started_at = run.started_at or now
        run.completed_at = None
        run.error_message = None

        step.status = "running"
        step.started_at = now
        step.completed_at = None
        step.error_message = None
        step.output_summary = None

        db.commit()

        with tempfile.TemporaryDirectory() as temp_dir:
            pdf_path = Path(temp_dir) / "original.pdf"

            download_file(
                object_key=run.paper.storage_key,
                destination_path=str(pdf_path),
            )

            sections = detect_sections(pdf_path)

        if not sections:
            raise ValueError(
                "Section detection returned no sections."
            )

        section_count = persist_sections(
            db,
            processing_run_id=processing_run_id,
            sections=sections,
        )

        now = datetime.now(timezone.utc)

        step.status = "succeeded"
        step.completed_at = now
        step.error_message = None
        step.output_summary = {
            "section_count": section_count,
            "canonical_sections": sum(
                section.classification_type == "canonical"
                for section in sections
            ),
            "unclassified_sections": sum(
                section.classification_type == "unclassified"
                for section in sections
            ),
            "detector": "pymupdf4llm_hybrid_v1",
        }

        db.commit()

        logger.info(
            "Section detection completed for run %s: %s sections",
            processing_run_id,
            section_count,
        )

        return section_count

    except Exception as exc:
        db.rollback()

        logger.exception(
            "Section detection failed for run %s",
            processing_run_id,
        )

        try:
            run = (
                db.query(PaperProcessingRun)
                .filter(
                    PaperProcessingRun.id == processing_run_id
                )
                .one()
            )

            step = (
                db.query(ProcessingStep)
                .filter(
                    ProcessingStep.processing_run_id == processing_run_id,
                    ProcessingStep.step_name == "section_detection",
                )
                .one()
            )

            now = datetime.now(timezone.utc)
            error_message = str(exc)[:4000]

            # Leave the run retryable. The Celery task decides whether
            # this failure is final after checking the job attempts.
            if run.status != "cancelled":
                run.status = "running"
                run.completed_at = None
                run.error_message = None

            step.status = "failed"
            step.completed_at = now
            step.error_message = error_message

            db.commit()

        except Exception:
            db.rollback()
            logger.exception(
                "Could not persist section detection failure state."
            )

        raise
