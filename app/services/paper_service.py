
import hashlib
import logging
import uuid
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.models import (
    Paper,
    PaperProcessingRun,
    ProcessingStep,
    ProcessingJob,
    PaperExtraction,
)
from app.storage.r2 import upload_fileobj, delete_file


logger = logging.getLogger(__name__)


PROCESSING_STEPS = (
    "pdf_extraction",
    "section_detection",
    "table_figure_extraction",
    "methodology_analysis",
    "experiment_specification",
)


def calculate_sha256(file_obj: BinaryIO) -> str:
    """Calculate SHA-256 without loading the entire PDF into memory."""

    digest = hashlib.sha256()

    file_obj.seek(0)

    for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
        digest.update(chunk)

    file_obj.seek(0)

    return digest.hexdigest()


def create_paper(
    db: Session,
    *,
    file_obj: BinaryIO,
    original_filename: str,
    file_size_bytes: int,
    title: str,
    abstract: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | None = None,
    doi: str | None = None,
    source_url: str | None = None,
) -> Paper:
    """
    Upload a paper to R2 and create its initial processing records.

    If database persistence fails, attempt to clean up the R2 object.
    """

    paper_id = uuid.uuid4()
    storage_key = f"papers/{paper_id}/original.pdf"

    sha256 = calculate_sha256(file_obj)

    # Upload the original PDF first.
    upload_fileobj(
        file_obj=file_obj,
        object_key=storage_key,
    )

    try:
        paper = Paper(
            id=paper_id,
            title=title,
            abstract=abstract,
            authors=authors or [],
            publication_year=publication_year,
            doi=doi,
            source_url=source_url,
            original_filename=original_filename,
            storage_key=storage_key,
            storage_provider="cloudflare_r2",
            file_size_bytes=file_size_bytes,
            sha256=sha256,
        )

        processing_run = PaperProcessingRun(
            paper_id=paper_id,
            attempt_number=1,
            status="queued",
        )
        extraction = PaperExtraction(
            processing_run=processing_run,
            status="queued",
            extraction_method="pymupdf",
        )

        db.add(paper)
        db.add(processing_run)
        db.add(extraction)

        for step_name in PROCESSING_STEPS:
            db.add(
                ProcessingStep(
                    processing_run=processing_run,
                    step_name=step_name,
                    status="pending",
                )
            )

        processing_job = ProcessingJob(
            processing_run=processing_run,
            job_type="paper_processing",
            status="queued",
        )

        db.add(processing_job)


        db.commit()
        db.refresh(paper)

        return paper

    except Exception:
        db.rollback()

        try:
            delete_file(storage_key)
        except Exception:
            logger.exception(
                "Failed to clean up R2 object after database failure: %s",
                storage_key,
            )

        raise
