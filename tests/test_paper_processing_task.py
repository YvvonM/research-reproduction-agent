
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.tasks import paper_processing


class FakeQuery:
    def __init__(self, result):
        self.result = result

    def filter(self, *args, **kwargs):
        return self

    def with_for_update(self):
        return self

    def one_or_none(self):
        return self.result


class FakeSession:
    def __init__(self, job, run=None):
        self.job = job
        self.run = run
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def query(self, model):
        if model is paper_processing.ProcessingJob:
            return FakeQuery(self.job)

        if model is paper_processing.PaperProcessingRun:
            return FakeQuery(self.run)

        raise AssertionError(f"Unexpected queried model: {model}")

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def make_job(
    *,
    status="queued",
    attempt_count=0,
    max_attempts=3,
    locked_at=None,
    locked_by=None,
    available_at=None,
):
    return SimpleNamespace(
        id=uuid4(),
        processing_run_id=uuid4(),
        status=status,
        attempt_count=attempt_count,
        max_attempts=max_attempts,
        locked_at=locked_at,
        locked_by=locked_by,
        available_at=available_at or datetime.now(timezone.utc),
        last_error=None,
        completed_at=None,
        dispatched_at=None,
    )


def make_run(*, status="running"):
    return SimpleNamespace(
        id=uuid4(),
        status=status,
        completed_at=None,
        error_message=None,
    )


def test_claim_queued_job():
    job = make_job()
    db = FakeSession(job)

    result = paper_processing.claim_processing_job(
        db,
        job.id,
        "task-123",
    )

    assert result is job
    assert job.status == "running"
    assert job.attempt_count == 1
    assert job.locked_by == "task-123"
    assert job.locked_at is not None
    assert db.commits == 1


def test_claim_does_not_claim_job_owned_by_another_worker():
    job = make_job(
        status="running",
        attempt_count=1,
        locked_at=datetime.now(timezone.utc),
        locked_by="other-task",
    )
    db = FakeSession(job)

    result = paper_processing.claim_processing_job(
        db,
        job.id,
        "task-123",
    )

    assert result is None
    assert job.locked_by == "other-task"
    assert job.attempt_count == 1


def test_claim_recovers_stale_job():
    job = make_job(
        status="running",
        attempt_count=1,
        locked_at=datetime.now(timezone.utc) - timedelta(hours=1),
        locked_by="abandoned-task",
    )
    db = FakeSession(job)

    result = paper_processing.claim_processing_job(
        db,
        job.id,
        "replacement-task",
    )

    assert result is job
    assert job.status == "running"
    assert job.attempt_count == 2
    assert job.locked_by == "replacement-task"


def test_claim_marks_job_failed_when_attempts_exhausted():
    job = make_job(
        status="queued",
        attempt_count=3,
        max_attempts=3,
    )
    db = FakeSession(job)

    result = paper_processing.claim_processing_job(
        db,
        job.id,
        "task-123",
    )

    assert result is None
    assert job.status == "failed"
    assert job.completed_at is not None
    assert db.commits == 1


def test_claim_rejects_terminal_job():
    job = make_job(status="succeeded")
    db = FakeSession(job)

    result = paper_processing.claim_processing_job(
        db,
        job.id,
        "task-123",
    )

    assert result is None
    assert db.commits == 0


def test_claim_does_not_claim_job_before_available_at():
    job = make_job(
        available_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db = FakeSession(job)

    result = paper_processing.claim_processing_job(
        db,
        job.id,
        "task-123",
    )

    assert result is None
    assert job.status == "queued"
    assert job.attempt_count == 0


def test_failure_requeues_job_when_attempts_remain():
    job = make_job(
        status="running",
        attempt_count=1,
        locked_by="task-123",
        locked_at=datetime.now(timezone.utc),
    )
    db = FakeSession(job)

    should_retry, attempt_count = paper_processing.update_job_failure(
        db,
        job.id,
        "task-123",
        "Simulated extraction failure",
    )

    assert should_retry is True
    assert attempt_count == 1
    assert job.status == "queued"
    assert job.last_error == "Simulated extraction failure"
    assert job.locked_at is None
    assert job.locked_by is None
    assert job.available_at > datetime.now(timezone.utc)


def test_failure_marks_job_failed_after_max_attempts():
    job = make_job(
        status="running",
        attempt_count=3,
        max_attempts=3,
        locked_by="task-123",
        locked_at=datetime.now(timezone.utc),
    )
    db = FakeSession(job)

    should_retry, attempt_count = paper_processing.update_job_failure(
        db,
        job.id,
        "task-123",
        "Final extraction failure",
    )

    assert should_retry is False
    assert attempt_count == 3
    assert job.status == "failed"
    assert job.completed_at is not None
    assert job.locked_by is None


def test_failure_does_not_modify_job_owned_by_another_task():
    job = make_job(
        status="running",
        attempt_count=1,
        locked_by="other-task",
    )
    db = FakeSession(job)

    should_retry, attempt_count = paper_processing.update_job_failure(
        db,
        job.id,
        "task-123",
        "Simulated failure",
    )

    assert should_retry is False
    assert attempt_count == 1
    assert job.status == "running"
    assert job.locked_by == "other-task"
    assert db.commits == 0


def test_claim_raises_when_job_does_not_exist():
    db = FakeSession(None)

    with pytest.raises(ValueError, match="Processing job not found"):
        paper_processing.claim_processing_job(
            db,
            uuid4(),
            "task-123",
        )


# Overall processing-run failure tests


def test_exhausted_job_marks_processing_run_failed():
    job = make_job(
        status="failed",
        attempt_count=3,
        max_attempts=3,
    )
    job.last_error = "Final extraction failure"

    run = make_run()
    db = FakeSession(job, run)

    paper_processing.mark_run_failed_if_job_exhausted(
        db,
        job.id,
        run.id,
    )

    assert run.status == "failed"
    assert run.completed_at is not None
    assert run.error_message == "Final extraction failure"
    assert db.commits == 1


def test_job_with_attempts_remaining_does_not_fail_run():
    job = make_job(
        status="queued",
        attempt_count=1,
        max_attempts=3,
    )

    run = make_run()
    db = FakeSession(job, run)

    paper_processing.mark_run_failed_if_job_exhausted(
        db,
        job.id,
        run.id,
    )

    assert run.status == "running"
    assert run.completed_at is None
    assert run.error_message is None
    assert db.commits == 0


@pytest.mark.parametrize("job_status", ["queued", "running", "succeeded"])
def test_non_failed_job_does_not_fail_run(job_status):
    job = make_job(
        status=job_status,
        attempt_count=3,
        max_attempts=3,
    )

    run = make_run()
    db = FakeSession(job, run)

    paper_processing.mark_run_failed_if_job_exhausted(
        db,
        job.id,
        run.id,
    )

    assert run.status == "running"
    assert run.completed_at is None
    assert db.commits == 0


def test_failed_job_below_attempt_limit_does_not_fail_run():
    job = make_job(
        status="failed",
        attempt_count=2,
        max_attempts=3,
    )

    run = make_run()
    db = FakeSession(job, run)

    paper_processing.mark_run_failed_if_job_exhausted(
        db,
        job.id,
        run.id,
    )

    assert run.status == "running"
    assert run.completed_at is None
    assert db.commits == 0


def test_locked_failed_job_does_not_fail_run():
    job = make_job(
        status="failed",
        attempt_count=3,
        max_attempts=3,
        locked_by="another-task",
        locked_at=datetime.now(timezone.utc),
    )

    run = make_run()
    db = FakeSession(job, run)

    paper_processing.mark_run_failed_if_job_exhausted(
        db,
        job.id,
        run.id,
    )

    assert run.status == "running"
    assert run.completed_at is None
    assert db.commits == 0


@pytest.mark.parametrize("run_status", ["cancelled", "succeeded"])
def test_terminal_run_status_is_preserved(run_status):
    job = make_job(
        status="failed",
        attempt_count=3,
        max_attempts=3,
    )
    job.last_error = "Final extraction failure"

    run = make_run(status=run_status)
    original_completed_at = datetime.now(timezone.utc)
    run.completed_at = original_completed_at
    run.error_message = "Existing run message"

    db = FakeSession(job, run)

    paper_processing.mark_run_failed_if_job_exhausted(
        db,
        job.id,
        run.id,
    )

    assert run.status == run_status
    assert run.completed_at == original_completed_at
    assert run.error_message == "Existing run message"
    assert db.commits == 0
