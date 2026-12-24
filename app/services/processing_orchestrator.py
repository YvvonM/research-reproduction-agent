
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import PaperProcessingRun, ProcessingStep
from app.services.extraction_service import extract_pdf
from app.services.extraction_persistence_service import persist_extraction
from app.storage.r2 import download_file


logger = logging.getLogger(__name__)


def process_paper_extraction(
    db: Session,
    processing_run_id: UUID,
) -> str:
    """
    Download a paper from R2, extract its PDF content, and persist
    the extraction artifact.

    This function completes only the PDF extraction step.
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

    paper = run.paper
    extraction = run.extraction

    step = (
        db.query(ProcessingStep)
        .filter(
            ProcessingStep.processing_run_id == processing_run_id,
            ProcessingStep.step_name == "pdf_extraction",
        )
        .one_or_none()
    )

    if paper is None:
        raise ValueError("Processing run has no associated paper.")

    if extraction is None:
        raise ValueError("Processing run has no extraction record.")

    if step is None:
        raise ValueError("PDF extraction processing step not found.")

    if run.status == "cancelled":
        raise ValueError(
            "Cannot process a cancelled processing run."
        )

    if run.status == "succeeded" and not (
        extraction.status == "succeeded"
        and extraction.extracted_text_key
    ):
        raise ValueError(
            "Processing run is succeeded but has no valid extraction artifact."
        )

    # Recover an extraction that was persisted successfully even if
    # the previous execution did not finish updating its step.
    if extraction.status == "succeeded" and extraction.extracted_text_key:
        now = datetime.now(timezone.utc)
        state_changed = False

        if run.status != "succeeded":
            if run.status != "running":
                run.status = "running"
                run.started_at = run.started_at or now
                run.completed_at = None
                run.error_message = None
                state_changed = True

        if step.status != "succeeded":
            step.status = "succeeded"
            step.completed_at = now
            step.error_message = None
            step.output_summary = {
                "page_count": extraction.page_count,
                "artifact_key": extraction.extracted_text_key,
                "recovered_existing_artifact": True,
            }
            state_changed = True

        if state_changed:
            db.commit()

        return extraction.extracted_text_key

    now = datetime.now(timezone.utc)

    try:
        run.status = "running"
        run.started_at = run.started_at or now
        run.completed_at = None
        run.error_message = None

        extraction.status = "running"
        extraction.started_at = now
        extraction.completed_at = None
        extraction.error_message = None

        step.status = "running"
        step.started_at = now
        step.completed_at = None
        step.error_message = None
        step.output_summary = None

        db.commit()

        with tempfile.TemporaryDirectory() as temp_dir:
            pdf_path = Path(temp_dir) / "original.pdf"

            download_file(
                object_key=paper.storage_key,
                destination_path=str(pdf_path),
            )

            artifact = extract_pdf(pdf_path)

        artifact_key = persist_extraction(
            db,
            extraction=extraction,
            artifact=artifact,
        )

        now = datetime.now(timezone.utc)

        step.status = "succeeded"
        step.completed_at = now
        step.error_message = None
        step.output_summary = {
            "page_count": artifact.document_metadata.page_count,
            "total_blocks": sum(
                len(page.blocks) for page in artifact.pages
            ),
            "total_characters": artifact.quality.total_characters,
            "empty_pages": artifact.quality.empty_pages,
            "warnings_count": len(artifact.quality.warnings),
            "artifact_key": artifact_key,
        }

        # The run remains running until the complete pipeline finishes.
        db.commit()

        return artifact_key

    except Exception as exc:
        logger.exception(
            "PDF extraction failed for processing run %s",
            processing_run_id,
        )

        db.rollback()

        try:
            run = (
                db.query(PaperProcessingRun)
                .filter(
                    PaperProcessingRun.id == processing_run_id
                )
                .one()
            )

            extraction = run.extraction

            step = (
                db.query(ProcessingStep)
                .filter(
                    ProcessingStep.processing_run_id == processing_run_id,
                    ProcessingStep.step_name == "pdf_extraction",
                )
                .one()
            )

            now = datetime.now(timezone.utc)
            error_message = str(exc)[:4000]

            # Do not mark the overall run failed here.
            # The Celery task decides that after retry exhaustion.
            if run.status != "cancelled":
                run.status = "running"
                run.completed_at = None
                run.error_message = None

            step.status = "failed"
            step.completed_at = now
            step.error_message = error_message

            if extraction.status != "succeeded":
                extraction.status = "failed"
                extraction.completed_at = now
                extraction.error_message = error_message

            db.commit()

        except Exception:
            db.rollback()
            logger.exception(
                "Could not persist extraction failure state for run %s",
                processing_run_id,
            )

        raise
