import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.schemas.extraction import (
    BoundingBox,
    ExtractionArtifact,
    ExtractionMetadata,
    ExtractionQuality,
    PageDimensions,
    PageExtraction,
    PDFDocumentMetadata,
    TextBlock,
)
from app.services.extraction_persistence_service import (
    persist_extraction,
)


@pytest.fixture
def extraction_artifact():
    return ExtractionArtifact(
        document_metadata=PDFDocumentMetadata(
            filename="sample.pdf",
            page_count=1,
        ),
        extraction_metadata=ExtractionMetadata(
            extraction_method="pymupdf",
            extraction_version="2.3",
        ),
        pages=[
            PageExtraction(
                page_number=1,
                dimensions=PageDimensions(
                    width=595,
                    height=842,
                ),
                blocks=[
                    TextBlock(
                        block_index=0,
                        text="Sample research paper text.",
                        bounding_box=BoundingBox(
                            x0=50,
                            y0=50,
                            x1=300,
                            y1=100,
                        ),
                    )
                ],
            )
        ],
        quality=ExtractionQuality(
            total_characters=28,
            empty_pages=[],
            pages_needing_ocr=[],
            warnings=[],
        ),
    )


@pytest.fixture
def extraction_record():
    return SimpleNamespace(
        processing_run_id="test-run-123",
        status="running",
        page_count=None,
        extracted_text_key=None,
        extraction_method="pymupdf",
        extraction_version=None,
        metadata_json=None,
        completed_at=None,
    )


def test_persist_extraction_success(
    extraction_artifact,
    extraction_record,
    monkeypatch,
):
    upload_mock = Mock()
    monkeypatch.setattr(
        "app.services.extraction_persistence_service.upload_fileobj",
        upload_mock,
    )

    db = Mock()

    result = persist_extraction(
        db,
        extraction=extraction_record,
        artifact=extraction_artifact,
    )

    assert result.startswith(
        "extraction-artifacts/test-run-123/"
    )
    assert result.endswith(".json")

    upload_mock.assert_called_once()

    upload_args = upload_mock.call_args.kwargs

    assert upload_args["object_key"] == result
    assert upload_args["content_type"] == "application/json"

    uploaded_file = upload_args["file_obj"]
    uploaded_json = json.loads(uploaded_file.getvalue())

    assert uploaded_json["document_metadata"]["filename"] == "sample.pdf"
    assert uploaded_json["pages"][0]["blocks"][0]["text"] == (
        "Sample research paper text."
    )

    assert extraction_record.status == "succeeded"
    assert extraction_record.page_count == 1
    assert extraction_record.extracted_text_key == result
    assert extraction_record.extraction_method == "pymupdf"
    assert extraction_record.extraction_version == "2.3"
    assert extraction_record.completed_at is not None

    assert extraction_record.metadata_json["document"]["filename"] == (
        "sample.pdf"
    )

    db.commit.assert_called_once()
    db.rollback.assert_not_called()


def test_persist_extraction_upload_failure(
    extraction_artifact,
    extraction_record,
    monkeypatch,
):
    upload_mock = Mock(
        side_effect=RuntimeError("R2 upload failed")
    )

    monkeypatch.setattr(
        "app.services.extraction_persistence_service.upload_fileobj",
        upload_mock,
    )

    db = Mock()

    with pytest.raises(RuntimeError, match="R2 upload failed"):
        persist_extraction(
            db,
            extraction=extraction_record,
            artifact=extraction_artifact,
        )

    db.commit.assert_not_called()
    db.rollback.assert_not_called()

    assert extraction_record.status == "running"
    assert extraction_record.extracted_text_key is None


def test_persist_extraction_database_failure(
    extraction_artifact,
    extraction_record,
    monkeypatch,
):
    upload_mock = Mock()
    delete_mock = Mock()

    monkeypatch.setattr(
        "app.services.extraction_persistence_service.upload_fileobj",
        upload_mock,
    )
    monkeypatch.setattr(
        "app.services.extraction_persistence_service.delete_file",
        delete_mock,
    )

    db = Mock()
    db.commit.side_effect = RuntimeError("Database commit failed")

    with pytest.raises(RuntimeError, match="Database commit failed"):
        persist_extraction(
            db,
            extraction=extraction_record,
            artifact=extraction_artifact,
        )

    db.rollback.assert_called_once()
    delete_mock.assert_called_once()

    uploaded_key = upload_mock.call_args.kwargs["object_key"]

    assert delete_mock.call_args.args[0] == uploaded_key