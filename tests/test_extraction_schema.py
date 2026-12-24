
import pytest
from pydantic import ValidationError

from app.schemas.extraction import (
    BoundingBox,
    ExtractionArtifact,
    ExtractionMetadata,
    ExtractionQuality,
    PDFDocumentMetadata,
    PageDimensions,
    PageExtraction,
    TextBlock,
)


def create_valid_artifact():
    return ExtractionArtifact(
        document_metadata=PDFDocumentMetadata(
            filename="sample.pdf",
            page_count=2,
            title="Sample Research Paper",
            authors=["Author One"],
        ),
        extraction_metadata=ExtractionMetadata(
            extraction_method="pymupdf",
            extraction_version="1.0",
        ),
        pages=[
            PageExtraction(
                page_number=1,
                dimensions=PageDimensions(width=595, height=842),
                blocks=[
                    TextBlock(
                        block_index=0,
                        text="Introduction",
                        bounding_box=BoundingBox(
                            x0=50, y0=50, x1=200, y1=80
                        ),
                    )
                ],
            ),
            PageExtraction(
                page_number=2,
                dimensions=PageDimensions(width=595, height=842),
                blocks=[],
            ),
        ],
        quality=ExtractionQuality(
            total_characters=12,
            empty_pages=[2],
            pages_needing_ocr=[],
        ),
    )


def test_valid_extraction_artifact():
    artifact = create_valid_artifact()

    assert artifact.document_metadata.page_count == 2
    assert len(artifact.pages) == 2
    assert artifact.pages[0].blocks[0].text == "Introduction"


def test_extraction_artifact_serializes_to_json():
    artifact = create_valid_artifact()

    serialized = artifact.model_dump_json()

    assert "sample.pdf" in serialized
    assert "Introduction" in serialized


def test_bounding_box_rejects_invalid_coordinates():
    with pytest.raises(ValidationError):
        BoundingBox(
            x0=100,
            y0=50,
            x1=50,
            y1=80,
        )


def test_page_rejects_duplicate_block_indices():
    with pytest.raises(ValidationError):
        PageExtraction(
            page_number=1,
            dimensions=PageDimensions(width=595, height=842),
            blocks=[
                TextBlock(
                    block_index=0,
                    text="First block",
                    bounding_box=BoundingBox(
                        x0=10, y0=10, x1=100, y1=30
                    ),
                ),
                TextBlock(
                    block_index=0,
                    text="Second block",
                    bounding_box=BoundingBox(
                        x0=10, y0=40, x1=100, y1=60
                    ),
                ),
            ],
        )


def test_page_rejects_block_outside_page_dimensions():
    with pytest.raises(ValidationError):
        PageExtraction(
            page_number=1,
            dimensions=PageDimensions(width=595, height=842),
            blocks=[
                TextBlock(
                    block_index=0,
                    text="Out of bounds",
                    bounding_box=BoundingBox(
                        x0=10, y0=10, x1=600, y1=30
                    ),
                )
            ],
        )


def test_artifact_rejects_missing_pages():
    with pytest.raises(ValidationError):
        ExtractionArtifact(
            document_metadata=PDFDocumentMetadata(
                filename="sample.pdf",
                page_count=2,
            ),
            extraction_metadata=ExtractionMetadata(
                extraction_method="pymupdf",
                extraction_version="1.0",
            ),
            pages=[
                PageExtraction(
                    page_number=1,
                    dimensions=PageDimensions(width=595, height=842),
                )
            ],
            quality=ExtractionQuality(total_characters=0),
        )


def test_artifact_rejects_duplicate_page_numbers():
    artifact_data = create_valid_artifact().model_dump()
    artifact_data["pages"][1]["page_number"] = 1

    with pytest.raises(ValidationError):
        ExtractionArtifact.model_validate(artifact_data)


def test_artifact_rejects_invalid_quality_page_reference():
    artifact_data = create_valid_artifact().model_dump()
    artifact_data["quality"]["empty_pages"] = [3]

    with pytest.raises(ValidationError):
        ExtractionArtifact.model_validate(artifact_data)
