
import logging

from app.db.session import SessionLocal
from app.services.processing_recovery_service import (
    recover_pending_jobs,
)
from app.worker.celery_app import celery_app


logger = logging.getLogger(__name__)


@celery_app.task(name="paper.recover_pending_jobs")
def recover_pending_processing_jobs():
    db = SessionLocal()

    try:
        result = recover_pending_jobs(db)

        logger.info(
            "Processing recovery completed: %s",
            result,
        )

        return result

    finally:
        db.close()
