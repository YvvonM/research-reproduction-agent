
import pymupdf

from app.services.extraction_service import extract_pdf


def create_test_pdf(path):
    document = pymupdf.open()

    page = document.new_page(
        width=612,
        height=792,
    )

    page.insert_text(
        (72, 100),
        "Research Reproduction Agent",
    )

    page.insert_text(
        (72, 140),
        "Testing PDF text extraction.",
    )

    document.new_page(
        width=612,
        height=792,
    )

    document.save(path)
    document.close()


def test_extract_pdf_preserves_pages_and_text(tmp_path):
    pdf_path = tmp_path / "test.pdf"

    create_test_pdf(pdf_path)

    artifact = extract_pdf(pdf_path)

    assert artifact.document_metadata.page_count == 2

    assert len(artifact.pages) == 2

    first_page = artifact.pages[0]

    assert len(first_page.blocks) == 2

    assert (
        first_page.blocks[0].text
        == "Research Reproduction Agent"
    )

    assert (
        first_page.blocks[1].text
        == "Testing PDF text extraction."
    )

    assert first_page.blocks[0].block_index == 0

    assert artifact.pages[1].blocks == []

    assert artifact.quality.empty_pages == [2]

    assert artifact.quality.pages_needing_ocr == [2]

    assert artifact.quality.total_characters > 0


def test_extract_pdf_rejects_missing_file(tmp_path):
    missing_pdf = tmp_path / "missing.pdf"

    try:
        extract_pdf(missing_pdf)
        assert False, "Expected FileNotFoundError"
    except FileNotFoundError:
        pass
