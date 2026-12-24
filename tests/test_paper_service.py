
from io import BytesIO
from unittest.mock import Mock

import pytest

from app.models import (
    Paper,
    PaperExtraction,
    PaperProcessingRun,
    ProcessingJob,
    ProcessingStep,
)
from app.services import paper_service


class FakeSession:
    def __init__(self, fail_commit=False):
        self.added = []
        self.fail_commit = fail_commit
        self.committed = False
        self.rolled_back = False
        self.refreshed = None

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        if self.fail_commit:
            raise RuntimeError("Simulated database failure")

        self.committed = True

    def refresh(self, obj):
        self.refreshed = obj

    def rollback(self):
        self.rolled_back = True


@pytest.fixture
def upload_file():
    return BytesIO(b"fake PDF content")


def test_create_paper_creates_extraction_record(
    monkeypatch,
    upload_file,
):
    db = FakeSession()

    monkeypatch.setattr(
        paper_service,
        "upload_fileobj",
        Mock(),
    )

    result = paper_service.create_paper(
        db,
        file_obj=upload_file,
        original_filename="test.pdf",
        file_size_bytes=17,
        title="Test Paper",
    )

    papers = [
        obj for obj in db.added
        if isinstance(obj, Paper)
    ]
    runs = [
        obj for obj in db.added
        if isinstance(obj, PaperProcessingRun)
    ]
    extractions = [
        obj for obj in db.added
        if isinstance(obj, PaperExtraction)
    ]

    assert db.committed
    assert result is papers[0]
    assert len(papers) == 1
    assert len(runs) == 1
    assert len(extractions) == 1

    extraction = extractions[0]
    run = runs[0]

    assert extraction.processing_run is run
    assert extraction.status == "queued"
    assert extraction.extraction_method == "pymupdf"
    assert run.paper_id == result.id


def test_create_paper_rolls_back_and_cleans_up_r2(
    monkeypatch,
    upload_file,
):
    db = FakeSession(fail_commit=True)

    upload_mock = Mock()
    delete_mock = Mock()

    monkeypatch.setattr(
        paper_service,
        "upload_fileobj",
        upload_mock,
    )
    monkeypatch.setattr(
        paper_service,
        "delete_file",
        delete_mock,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated database failure",
    ):
        paper_service.create_paper(
            db,
            file_obj=upload_file,
            original_filename="test.pdf",
            file_size_bytes=17,
            title="Test Paper",
        )

    assert db.rolled_back
    assert not db.committed

    upload_mock.assert_called_once()
    delete_mock.assert_called_once_with(
        upload_mock.call_args.kwargs["object_key"]
    )
