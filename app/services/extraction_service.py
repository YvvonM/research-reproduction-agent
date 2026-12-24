from pathlib import Path

import pymupdf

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


def extract_pdf(pdf_path: str | Path) -> ExtractionArtifact:
    """
    Extract page-level text blocks and their coordinates from a PDF.

    This function performs no database or object-storage operations.
    """

    pdf_path = Path(pdf_path)

    if not pdf_path.is_file():
        raise FileNotFoundError(
            f"PDF file not found: {pdf_path}"
        )

    pages = []
    empty_pages = []
    total_characters = 0

    with pymupdf.open(pdf_path) as document:

        if document.is_encrypted:
            raise ValueError(
                "Encrypted PDFs are not supported."
            )

        for page_number, page in enumerate(document, start=1):

            page_data = page.get_text("dict")

            blocks = []
            page_characters = 0

            for block_index, block in enumerate(
                page_data["blocks"]
            ):
                # Ignore image blocks. This first version extracts text.
                if block.get("type") != 0:
                    continue

                text = "\n".join(
                    "".join(
                        span["text"]
                        for span in line.get("spans", [])
                    )
                    for line in block.get("lines", [])
                )

                if not text.strip():
                    continue

                x0, y0, x1, y1 = block["bbox"]

                blocks.append(
                    TextBlock(
                        block_index=block_index,
                        text=text,
                        bounding_box=BoundingBox(
                            x0=x0,
                            y0=y0,
                            x1=x1,
                            y1=y1,
                        ),
                        block_type="text",
                    )
                )

                page_characters += len(text)

            total_characters += page_characters

            if page_characters == 0:
                empty_pages.append(page_number)

            pages.append(
                PageExtraction(
                    page_number=page_number,
                    dimensions=PageDimensions(
                        width=page.rect.width,
                        height=page.rect.height,
                    ),
                    blocks=blocks,
                )
            )

        pdf_metadata = document.metadata or {}

        document_metadata = PDFDocumentMetadata(
            filename=pdf_path.name,
            page_count=len(document),
            title=pdf_metadata.get("title") or None,
            authors=[
                pdf_metadata["author"]
            ] if pdf_metadata.get("author") else [],
            creator=pdf_metadata.get("creator") or None,
            producer=pdf_metadata.get("producer") or None,
            pdf_format=pdf_metadata.get("format") or None,
            is_encrypted=document.is_encrypted,
        )

    quality = ExtractionQuality(
        total_characters=total_characters,
        empty_pages=empty_pages,
        pages_needing_ocr=empty_pages.copy(),
        warnings=[
            f"Page {page} contains no extractable text and may require OCR."
            for page in empty_pages
        ],
    )

    return ExtractionArtifact(
        document_metadata=document_metadata,
        extraction_metadata=ExtractionMetadata(
            extraction_method="pymupdf",
            extraction_version=pymupdf.VersionBind,
        ),
        pages=pages,
        quality=quality,
    )
