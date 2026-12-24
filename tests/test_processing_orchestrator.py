
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.processing_orchestrator import process_paper_extraction


@pytest.fixture
def processing_records():
    paper = SimpleNamespace(
        storage_key="papers/test-paper/original.pdf",
    )

    extraction = SimpleNamespace(
        status="queued",
        started_at=None,
        completed_at=None,
        error_message=None,
        extracted_text_key=None,
        page_count=None,
    )

    step = SimpleNamespace(
        status="pending",
        started_at=None,
        completed_at=None,
        error_message=None,
        output_summary=None,
    )

    run = SimpleNamespace(
        id="test-run-123",
        paper=paper,
        extraction=extraction,
        status="queued",
        started_at=None,
        completed_at=None,
        error_message=None,
    )

    return run, extraction, step


def configure_db(db, run, step=None, reload=False):
    run_query = Mock()
    run_query.filter.return_value.one_or_none.return_value = run
    run_query.filter.return_value.one.return_value = run

    step_query = Mock()
    step_query.filter.return_value.one_or_none.return_value = step
    step_query.filter.return_value.one.return_value = step

    queries = [run_query, step_query]

    if reload:
        queries.extend([run_query, step_query])

    db.query.side_effect = queries


def make_artifact():
    return SimpleNamespace(
        document_metadata=SimpleNamespace(page_count=15),
        quality=SimpleNamespace(
            total_characters=38949,
            empty_pages=[],
            warnings=[],
        ),
        pages=[
            SimpleNamespace(blocks=[1, 2, 3]),
            SimpleNamespace(blocks=[4, 5]),
        ],
    )


def test_process_paper_extraction_success(
    processing_records,
    monkeypatch,
):
    run, extraction, step = processing_records

    db = Mock()
    configure_db(db, run, step)

    download_mock = Mock()
    extract_mock = Mock(return_value=make_artifact())
    persistence_mock = Mock(
        return_value="extraction-artifacts/test-run-123/result.json",
    )

    monkeypatch.setattr(
        "app.services.processing_orchestrator.download_file",
        download_mock,
    )
    monkeypatch.setattr(
        "app.services.processing_orchestrator.extract_pdf",
        extract_mock,
    )
    monkeypatch.setattr(
        "app.services.processing_orchestrator.persist_extraction",
        persistence_mock,
    )

    result = process_paper_extraction(db, "test-run-123")

    assert result == "extraction-artifacts/test-run-123/result.json"

    download_mock.assert_called_once()
    extract_mock.assert_called_once()
    persistence_mock.assert_called_once_with(
        db,
        extraction=extraction,
        artifact=extract_mock.return_value,
    )

    assert extraction.status == "running"
    assert step.status == "succeeded"
    assert step.completed_at is not None

    assert step.output_summary["page_count"] == 15
    assert step.output_summary["total_blocks"] == 5
    assert step.output_summary["total_characters"] == 38949

    assert run.status == "running"
    assert run.completed_at is None

    assert db.commit.call_count == 2


def test_process_paper_extraction_download_failure(
    processing_records,
    monkeypatch,
):
    run, extraction, step = processing_records

    db = Mock()
    configure_db(db, run, step, reload=True)

    monkeypatch.setattr(
        "app.services.processing_orchestrator.download_file",
        Mock(side_effect=RuntimeError("R2 download failed")),
    )

    with pytest.raises(RuntimeError, match="R2 download failed"):
        process_paper_extraction(db, "test-run-123")

    # The overall run remains retryable.
    assert run.status == "running"
    assert run.completed_at is None
    assert run.error_message is None

    assert extraction.status == "failed"
    assert extraction.error_message == "R2 download failed"

    assert step.status == "failed"
    assert step.error_message == "R2 download failed"

    assert db.rollback.call_count == 1
    assert db.commit.call_count == 2


def test_process_paper_extraction_pdf_failure(
    processing_records,
    monkeypatch,
):
    run, extraction, step = processing_records

    db = Mock()
    configure_db(db, run, step, reload=True)

    monkeypatch.setattr(
        "app.services.processing_orchestrator.download_file",
        Mock(),
    )
    monkeypatch.setattr(
        "app.services.processing_orchestrator.extract_pdf",
        Mock(side_effect=RuntimeError("PDF extraction failed")),
    )

    with pytest.raises(RuntimeError, match="PDF extraction failed"):
        process_paper_extraction(db, "test-run-123")

    assert run.status == "running"
    assert run.completed_at is None
    assert run.error_message is None

    assert extraction.status == "failed"
    assert extraction.error_message == "PDF extraction failed"

    assert step.status == "failed"
    assert step.error_message == "PDF extraction failed"

    assert db.rollback.call_count == 1


def test_process_paper_extraction_persistence_failure(
    processing_records,
    monkeypatch,
):
    run, extraction, step = processing_records

    db = Mock()
    configure_db(db, run, step, reload=True)

    monkeypatch.setattr(
        "app.services.processing_orchestrator.download_file",
        Mock(),
    )
    monkeypatch.setattr(
        "app.services.processing_orchestrator.extract_pdf",
        Mock(return_value=make_artifact()),
    )
    monkeypatch.setattr(
        "app.services.processing_orchestrator.persist_extraction",
        Mock(
            side_effect=RuntimeError("Artifact persistence failed"),
        ),
    )

    with pytest.raises(
        RuntimeError,
        match="Artifact persistence failed",
    ):
        process_paper_extraction(db, "test-run-123")

    assert run.status == "running"
    assert run.completed_at is None
    assert run.error_message is None

    assert extraction.status == "failed"
    assert extraction.error_message == "Artifact persistence failed"

    assert step.status == "failed"
    assert step.error_message == "Artifact persistence failed"

    assert db.rollback.call_count == 1


def test_process_paper_extraction_missing_run():
    db = Mock()
    db.query.return_value.filter.return_value.one_or_none.return_value = None

    with pytest.raises(ValueError, match="Processing run not found"):
        process_paper_extraction(db, "missing-run")

    db.commit.assert_not_called()


def test_process_paper_extraction_missing_paper(
    processing_records,
):
    run, _, step = processing_records
    run.paper = None

    db = Mock()
    configure_db(db, run, step)

    with pytest.raises(
        ValueError,
        match="no associated paper",
    ):
        process_paper_extraction(db, "test-run-123")


def test_process_paper_extraction_missing_extraction(
    processing_records,
):
    run, _, step = processing_records
    run.extraction = None

    db = Mock()
    configure_db(db, run, step)

    with pytest.raises(
        ValueError,
        match="no extraction record",
    ):
        process_paper_extraction(db, "test-run-123")


def test_process_paper_extraction_missing_step(
    processing_records,
):
    run, _, _ = processing_records

    db = Mock()
    configure_db(db, run, step=None)

    with pytest.raises(
        ValueError,
        match="PDF extraction processing step not found",
    ):
        process_paper_extraction(db, "test-run-123")


def test_process_paper_extraction_recovers_existing_artifact(
    processing_records,
):
    run, extraction, step = processing_records

    run.status = "failed"
    run.completed_at = "previous-completion"
    run.error_message = "Previous attempt failed"

    extraction.status = "succeeded"
    extraction.extracted_text_key = (
        "extraction-artifacts/test-run-123/existing.json"
    )
    extraction.page_count = 15

    step.status = "failed"

    db = Mock()
    configure_db(db, run, step)

    result = process_paper_extraction(db, "test-run-123")

    assert result == extraction.extracted_text_key

    assert run.status == "running"
    assert run.completed_at is None
    assert run.error_message is None

    assert step.status == "succeeded"
    assert step.completed_at is not None
    assert step.error_message is None

    assert step.output_summary["page_count"] == 15
    assert step.output_summary["recovered_existing_artifact"] is True

    db.commit.assert_called_once()


def test_process_paper_extraction_rejects_cancelled_run(
    processing_records,
):
    run, _, step = processing_records
    run.status = "cancelled"

    db = Mock()
    configure_db(db, run, step)

    with pytest.raises(
        ValueError,
        match="cancelled processing run",
    ):
        process_paper_extraction(db, "test-run-123")

    db.commit.assert_not_called()


def test_process_paper_extraction_rejects_succeeded_run_without_artifact(
    processing_records,
):
    run, _, step = processing_records
    run.status = "succeeded"

    db = Mock()
    configure_db(db, run, step)

    with pytest.raises(
        ValueError,
        match="no valid extraction artifact",
    ):
        process_paper_extraction(db, "test-run-123")

    db.commit.assert_not_called()


def test_process_paper_extraction_preserves_succeeded_run(
    processing_records,
):
    run, extraction, step = processing_records

    run.status = "succeeded"
    run.completed_at = "completed"

    extraction.status = "succeeded"
    extraction.extracted_text_key = (
        "extraction-artifacts/test-run-123/existing.json"
    )
    extraction.page_count = 15

    step.status = "failed"

    db = Mock()
    configure_db(db, run, step)

    result = process_paper_extraction(db, "test-run-123")

    assert result == extraction.extracted_text_key
    assert run.status == "succeeded"
    assert run.completed_at == "completed"
    assert step.status == "succeeded"

    db.commit.assert_called_once()
