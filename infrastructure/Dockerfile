
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements-lock.txt .

RUN pip install --no-cache-dir --default-timeout=300 --retries=10 -r requirements-lock.txt

COPY app ./app

CMD ["celery", "-A", "app.worker.celery_app:celery_app", "worker", "--loglevel=INFO", "--concurrency=2", "--pool=prefork"]
