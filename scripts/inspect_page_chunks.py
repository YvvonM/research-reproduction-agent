import inspect
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import pymupdf4llm

from app.db.session import SessionLocal
from app.models.paper import Paper
from app.storage.r2 import download_file


PAPER_IDS = [
    ("BERT", "081def36-32e8-4ee0-bc51-36a1136ff6e5"),
    ("Attention Is All You Need", "61ef1f61-5669-4011-a6be-94c0db131dec"),
]

print("PYMUPDF4LLM VERSION:", getattr(pymupdf4llm, "__version__", "unknown"))
print("TO_MARKDOWN SIGNATURE:")
print(inspect.signature(pymupdf4llm.to_markdown))

db = SessionLocal()

try:
    for label, paper_id in PAPER_IDS:
        print("\n" + "=" * 80)
        print(label)
        print("=" * 80)

        paper = db.get(Paper, UUID(paper_id))

        if paper is None:
            print("Paper not found")
            continue

        with TemporaryDirectory() as temp_dir:
            pdf_path = Path(temp_dir) / paper.original_filename
            download_file(paper.storage_key, str(pdf_path))

            chunks = pymupdf4llm.to_markdown(
                str(pdf_path),
                page_chunks=True,
            )

            print("Returned object:", type(chunks).__name__)
            print("Number of chunks:", len(chunks))

            if chunks:
                first = chunks[0]
                print("First chunk type:", type(first).__name__)

                if isinstance(first, dict):
                    print("First chunk keys:", list(first.keys()))
                    print("First chunk metadata:", first.get("metadata"))

                print("\nHEADING CANDIDATES BY CHUNK:")

                for index, chunk in enumerate(chunks):
                    if not isinstance(chunk, dict):
                        continue

                    page_metadata = chunk.get("metadata", {})
                    page_number = (
                        page_metadata.get("page")
                        or page_metadata.get("page_number")
                        or index + 1
                    )

                    text = chunk.get("text", "")

                    for line in text.splitlines():
                        if line.strip().startswith("#"):
                            print(f"Page {page_number}: {line.strip()}")

finally:
    db.close()
