
from celery import Celery

from app.core.config import settings


celery_app = Celery(
    "research_reproduction_agent",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.health",
        "app.tasks.paper_processing",
        "app.tasks.recovery",
    ],
)


celery_app.conf.update(
    # Serialization
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",

    # Task tracking
    task_track_started=True,
    result_expires=3600,

    # Timezone
    timezone="UTC",
    enable_utc=True,

    # Broker reliability
    broker_connection_retry_on_startup=True,

    # Worker behaviour
    worker_prefetch_multiplier=1,
    task_acks_late=True,

    # Periodic recovery
    beat_schedule={
        "recover-pending-paper-jobs": {
            "task": "paper.recover_pending_jobs",
            "schedule": 60.0,
        },
    },
)
