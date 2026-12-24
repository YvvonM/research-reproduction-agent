import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import ProcessingJob
from app.tasks.paper_processing import process_paper_job


logger = logging.getLogger(__name__)


def dispatch_processing_job(
    db: Session,
    processing_job_id: UUID,
) -> str | None:
    """
    Dispatch a queued processing job to Celery.

    Returns the Celery task ID when dispatched.
    Returns None when the job is not eligible for dispatch.

    If publishing fails, the transaction is rolled back and
    the job remains available in PostgreSQL.
    """

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.id == processing_job_id)
        .with_for_update()
        .one_or_none()
    )

    if job is None:
        raise ValueError(
            f"Processing job not found: {processing_job_id}"
        )

    if job.status != "queued":
        return None

    now = datetime.now(timezone.utc)

    if job.available_at > now:
        return None

    try:
        result = process_paper_job.apply_async(
            args=[str(job.id)],
        )

        job.celery_task_id = result.id
        job.dispatched_at = now

        db.commit()

        logger.info(
            "Dispatched processing job %s as Celery task %s",
            job.id,
            result.id,
        )

        return result.id

    except Exception:
        db.rollback()

        logger.exception(
            "Failed to dispatch processing job %s",
            processing_job_id,
        )

        raise