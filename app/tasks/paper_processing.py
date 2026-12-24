
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import PaperProcessingRun, ProcessingJob
from app.services.processing_orchestrator import (
    process_paper_extraction,
)
from app.services.section_orchestrator import (
    process_paper_sections,
)
from app.worker.celery_app import celery_app


logger = logging.getLogger(__name__)

JOB_LOCK_TIMEOUT_MINUTES = 30


def claim_processing_job(
    db: Session,
    processing_job_id: UUID,
    task_id: str,
) -> ProcessingJob | None:
    """
    Atomically claim a queued processing job.

    Raises ValueError if the job does not exist.
    Returns None if the job cannot currently be claimed.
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

    now = datetime.now(timezone.utc)

    if job.status in ("succeeded", "failed", "cancelled"):
        return None

    if job.status == "running":
        lock_expired = (
            job.locked_at is None
            or now - job.locked_at
            > timedelta(minutes=JOB_LOCK_TIMEOUT_MINUTES)
        )

        if not lock_expired:
            return None

        logger.warning(
            "Reclaiming stale processing job %s",
            job.id,
        )

    if job.available_at > now:
        return None

    if job.attempt_count >= job.max_attempts:
        job.status = "failed"
        job.completed_at = now
        job.last_error = (
            job.last_error
            or "Maximum processing attempts reached."
        )
        job.locked_at = None
        job.locked_by = None
        db.commit()
        return None

    job.status = "running"
    job.attempt_count += 1
    job.locked_at = now
    job.locked_by = task_id
    job.last_error = None
    job.completed_at = None

    db.commit()

    return job


def update_job_failure(
    db: Session,
    processing_job_id: UUID,
    task_id: str,
    error_message: str,
) -> tuple[bool, int]:
    """
    Record a failed attempt.

    Returns:
        (should_retry, attempt_count)
    """

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.id == processing_job_id)
        .with_for_update()
        .one_or_none()
    )

    if job is None:
        return False, 0

    if job.locked_by != task_id:
        return False, job.attempt_count

    now = datetime.now(timezone.utc)

    job.last_error = error_message[:4000]
    job.locked_at = None
    job.locked_by = None

    should_retry = job.attempt_count < job.max_attempts

    if should_retry:
        delay = min(
            30 * (2 ** (job.attempt_count - 1)),
            300,
        )

        job.status = "queued"
        job.available_at = now + timedelta(seconds=delay)
        job.dispatched_at = None
    else:
        job.status = "failed"
        job.completed_at = now

    db.commit()

    return should_retry, job.attempt_count


def mark_run_failed_if_job_exhausted(
    db: Session,
    processing_job_id: UUID,
    processing_run_id: UUID,
) -> bool:
    """
    Mark the processing run failed only when its job has exhausted
    all attempts and is actually in the failed state.
    """

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.id == processing_job_id)
        .one_or_none()
    )

    if job is None:
        return False

    if not (
        job.status == "failed"
        and job.attempt_count >= job.max_attempts
        and job.locked_by is None
    ):
        return False

    run = (
        db.query(PaperProcessingRun)
        .filter(PaperProcessingRun.id == processing_run_id)
        .one_or_none()
    )

    if run is None or run.status in ("cancelled", "succeeded"):
        return False

    now = datetime.now(timezone.utc)

    run.status = "failed"
    run.completed_at = now
    run.error_message = (
        job.last_error or "Processing job exhausted its attempts."
    )

    db.commit()

    logger.error(
        "Processing run %s marked failed after job %s exhausted "
        "%s attempts.",
        processing_run_id,
        processing_job_id,
        job.attempt_count,
    )

    return True


@celery_app.task(
    bind=True,
    name="paper.process",
    max_retries=2,
)
def process_paper_job(
    self,
    processing_job_id: str,
):
    """
    Execute PDF extraction followed by section detection.

    The job succeeds only after both stages complete.
    The overall processing run remains running because later
    pipeline stages have not yet been implemented.
    """

    db: Session = SessionLocal()

    job_id = UUID(processing_job_id)
    task_id = self.request.id

    run_id = None

    try:
        job = claim_processing_job(
            db,
            processing_job_id=job_id,
            task_id=task_id,
        )

        if job is None:
            # A job may have become exhausted during claiming.
            # Finalize its processing run if it is now terminal.
            terminal_job = (
                db.query(ProcessingJob)
                .filter(ProcessingJob.id == job_id)
                .one_or_none()
            )

            if terminal_job is not None and terminal_job.status == "failed":
                mark_run_failed_if_job_exhausted(
                    db,
                    processing_job_id=job_id,
                    processing_run_id=terminal_job.processing_run_id,
                )

            return {
                "status": "not_claimed",
                "processing_job_id": processing_job_id,
            }

        run_id = job.processing_run_id

        logger.info(
            "Starting processing job %s, run %s, attempt %s",
            job_id,
            run_id,
            job.attempt_count,
        )

        artifact_key = process_paper_extraction(
            db,
            processing_run_id=run_id,
        )

        section_count = process_paper_sections(
            db,
            processing_run_id=run_id,
        )

        job = (
            db.query(ProcessingJob)
            .filter(ProcessingJob.id == job_id)
            .with_for_update()
            .one()
        )

        if job.locked_by != task_id:
            raise RuntimeError(
                "Processing job ownership changed during execution."
            )

        now = datetime.now(timezone.utc)

        job.status = "succeeded"
        job.completed_at = now
        job.locked_at = None
        job.locked_by = None
        job.last_error = None

        db.commit()

        logger.info(
            "Processing job %s completed successfully.",
            job_id,
        )

        return {
            "status": "succeeded",
            "processing_job_id": processing_job_id,
            "processing_run_id": str(run_id),
            "artifact_key": artifact_key,
            "section_count": section_count,
        }

    except Exception as exc:
        db.rollback()

        logger.exception(
            "Processing job %s failed",
            job_id,
        )

        try:
            should_retry, attempt_count = update_job_failure(
                db,
                processing_job_id=job_id,
                task_id=task_id,
                error_message=str(exc),
            )

        except Exception:
            db.rollback()
            logger.exception(
                "Could not update failure state for job %s",
                job_id,
            )
            raise

        if should_retry:
            countdown = min(
                30 * (2 ** (attempt_count - 1)),
                300,
            )

            raise self.retry(
                exc=exc,
                countdown=countdown,
            )

        if run_id is not None:
            try:
                mark_run_failed_if_job_exhausted(
                    db,
                    processing_job_id=job_id,
                    processing_run_id=run_id,
                )
            except Exception:
                db.rollback()
                logger.exception(
                    "Could not mark exhausted processing run %s as failed.",
                    run_id,
                )

        raise

    finally:
        db.close()
