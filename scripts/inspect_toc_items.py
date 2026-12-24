from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import pymupdf4llm

from app.db.session import SessionLocal
from app.models.paper import Paper
from app.storage.r2 import download_file


PAPERS = [
    ("BERT", "081def36-32e8-4ee0-bc51-36a1136ff6e5"),
    ("Attention Is All You Need", "61ef1f61-5669-4011-a6be-94c0db131dec"),
]

db = SessionLocal()

try:
    for label, paper_id in PAPERS:
        paper = db.get(Paper, UUID(paper_id))

        print("\n" + "=" * 80)
        print(label)
        print("=" * 80)

        with TemporaryDirectory() as temp_dir:
            pdf_path = Path(temp_dir) / paper.original_filename
            download_file(paper.storage_key, str(pdf_path))

            chunks = pymupdf4llm.to_markdown(
                str(pdf_path),
                page_chunks=True,
            )

            for chunk in chunks:
                metadata = chunk.get("metadata", {})
                page = metadata.get("page_number")

                toc_items = chunk.get("toc_items", [])
                headings = [
                    line.strip()
                    for line in chunk.get("text", "").splitlines()
                    if line.strip().startswith("#")
                ]

                if toc_items or headings:
                    print(f"\nPAGE {page}")
                    if toc_items:
                        print("TOC ITEMS:", repr(toc_items))
                    for heading in headings:
                        print("HEADING:", heading)

                # Check for important headings not detected as Markdown.
                for line in chunk.get("text", "").splitlines():
                    if "references" in line.lower():
                        print(f"REFERENCES TEXT ON PAGE {page}: {line.strip()}")

finally:
    db.close()
