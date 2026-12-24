
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import ProcessingJob
from app.services.processing_dispatch_service import (
    dispatch_processing_job,
)


logger = logging.getLogger(__name__)

DISPATCH_STALE_MINUTES = 5
JOB_LOCK_TIMEOUT_MINUTES = 30


def recover_pending_jobs(
    db: Session,
    batch_size: int = 20,
) -> dict:
    """
    Redispatch eligible queued jobs and recover abandoned jobs.

    Queued jobs are eligible when:
    - They have never been dispatched.
    - Their previous dispatch is older than the stale threshold.
    - Their retry availability time has arrived.

    Running jobs with expired locks are returned to the queue.
    """

    now = datetime.now(timezone.utc)

    stale_dispatch_time = now - timedelta(
        minutes=DISPATCH_STALE_MINUTES
    )

    stale_lock_time = now - timedelta(
        minutes=JOB_LOCK_TIMEOUT_MINUTES
    )

    stale_jobs = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.status == "running",
            ProcessingJob.locked_at < stale_lock_time,
        )
        .with_for_update(skip_locked=True)
        .limit(batch_size)
        .all()
    )

    recovered_running = 0

    for job in stale_jobs:
        job.status = "queued"
        job.locked_at = None
        job.locked_by = None
        job.dispatched_at = None

        recovered_running += 1

    if recovered_running:
        db.commit()

    queued_jobs = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.status == "queued",
            ProcessingJob.available_at <= now,
        )
        .filter(
            (ProcessingJob.dispatched_at.is_(None))
            | (ProcessingJob.dispatched_at < stale_dispatch_time)
        )
        .order_by(ProcessingJob.created_at.asc())
        .limit(batch_size)
        .all()
    )

    dispatched = 0
    failed = 0

    for job in queued_jobs:
        try:
            task_id = dispatch_processing_job(db, job.id)

            if task_id:
                dispatched += 1

        except Exception:
            failed += 1

            logger.exception(
                "Recovery dispatch failed for job %s",
                job.id,
            )

    return {
        "recovered_running": recovered_running,
        "dispatched": dispatched,
        "dispatch_failures": failed,
    }
