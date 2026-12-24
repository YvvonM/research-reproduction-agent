
from app.worker.celery_app import celery_app


@celery_app.task(name="system.health_check")
def health_check():
    return {
        "status": "healthy",
        "service": "research-reproduction-agent-worker",
    }
