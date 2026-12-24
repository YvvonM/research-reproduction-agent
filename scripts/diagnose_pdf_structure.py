from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID
from collections import Counter

import pymupdf
import pymupdf4llm

from app.db.session import SessionLocal
from app.models.paper import Paper
from app.storage.r2 import download_file


PAPERS = [
    ("BERT", "081def36-32e8-4ee0-bc51-36a1136ff6e5"),
    ("Attention Is All You Need", "61ef1f61-5669-4011-a6be-94c0db131dec"),
]


def inspect_paper(label: str, paper_id: str, db):
    print("\n" + "=" * 90)
    print(f"PAPER: {label}")
    print("=" * 90)

    paper = db.get(Paper, UUID(paper_id))

    if paper is None:
        print(f"Paper not found: {paper_id}")
        return

    print(f"Database title: {paper.title}")
    print(f"Original filename: {paper.original_filename}")
    print(f"Storage key: {paper.storage_key}")

    with TemporaryDirectory() as temp_dir:
        pdf_path = Path(temp_dir) / paper.original_filename
        download_file(paper.storage_key, str(pdf_path))

        with pymupdf.open(pdf_path) as document:
            print(f"\nPage count: {len(document)}")

            # 1. PDF bookmarks / table of contents
            toc = document.get_toc()

            print("\n--- PDF BOOKMARKS / TABLE OF CONTENTS ---")

            if toc:
                for level, title, page in toc[:100]:
                    print(f"Level {level} | Page {page} | {title}")
                if len(toc) > 100:
                    print(f"... {len(toc) - 100} additional entries")
            else:
                print("No PDF bookmarks found.")

            # 2. Font-size distribution and heading candidates
            font_counts = Counter()
            heading_candidates = []

            for page_number, page in enumerate(document, start=1):
                page_data = page.get_text("dict")

                for block in page_data["blocks"]:
                    if block.get("type") != 0:
                        continue

                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            text = span.get("text", "").strip()

                            if not text:
                                continue

                            size = round(span.get("size", 0), 1)
                            font = span.get("font", "")
                            font_counts[size] += len(text)

                            if (
                                len(text) <= 160
                                and size >= 10
                                and not text.isdigit()
                            ):
                                heading_candidates.append(
                                    (
                                        size,
                                        page_number,
                                        font,
                                        text.replace("\n", " "),
                                    )
                                )

            print("\n--- FONT SIZE DISTRIBUTION (BY CHARACTER COUNT) ---")
            for size, count in font_counts.most_common(15):
                print(f"{size:>5} pt | {count:>7} characters")

            print("\n--- LARGER / SHORTER TEXT CANDIDATES ---")
            heading_candidates.sort(
                key=lambda item: (-item[0], item[1], item[3])
            )

            for size, page, font, text in heading_candidates[:60]:
                print(
                    f"Page {page:>3} | {size:>5} pt | "
                    f"{font[:25]:<25} | {text[:120]}"
                )

        # 3. Markdown structure from pymupdf4llm
        print("\n--- PYMuPDF4LLM MARKDOWN HEADINGS ---")

        markdown = pymupdf4llm.to_markdown(str(pdf_path))
        markdown_lines = markdown.splitlines()

        markdown_headings = [
            line for line in markdown_lines
            if line.strip().startswith("#")
        ]

        if markdown_headings:
            for line in markdown_headings[:100]:
                print(line)
            if len(markdown_headings) > 100:
                print(
                    f"... {len(markdown_headings) - 100} "
                    "additional Markdown headings"
                )
        else:
            print("No Markdown heading markers detected.")

        print("\n--- MARKDOWN PREVIEW (FIRST 7,000 CHARACTERS) ---")
        print(markdown[:7000])

        print("\n--- MARKDOWN SUMMARY ---")
        print(f"Total Markdown characters: {len(markdown)}")
        print(f"Markdown heading count: {len(markdown_headings)}")


def main():
    db = SessionLocal()

    try:
        for label, paper_id in PAPERS:
            try:
                inspect_paper(label, paper_id, db)
            except Exception as exc:
                print(f"\nERROR inspecting {label}: {type(exc).__name__}: {exc}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
