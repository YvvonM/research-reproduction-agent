
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
import pymupdf4llm


@dataclass
class DetectedSection:
    position: int
    original_heading: str
    canonical_key: str | None
    proposed_key: str | None
    classification_type: str
    content: str
    start_page: int
    end_page: int
    confidence_score: float
    classification_metadata: dict
    parent_index: int | None = None


@dataclass
class HeadingCandidate:
    heading: str
    page: int
    line_index: int
    level: int
    evidence: set[str] = field(default_factory=set)
    bookmark_level: int | None = None


CANONICAL_SECTIONS = {
    "abstract": "abstract",
    "introduction": "introduction",
    "related work": "related_work",
    "literature review": "related_work",
    "background": "background",
    "methodology": "methodology",
    "methods": "methodology",
    "materials and methods": "methodology",
    "experimental setup": "experimental_setup",
    "experimental settings": "experimental_setup",
    "model": "model_architecture",
    "model architecture": "model_architecture",
    "experiments": "experiments",
    "results": "results",
    "discussion": "discussion",
    "conclusion": "conclusion",
    "conclusions": "conclusion",
    "limitations": "limitations",
    "future work": "future_work",
    "references": "references",
    "bibliography": "references",
    "acknowledgements": "acknowledgements",
    "acknowledgments": "acknowledgements",
    "appendix": "appendix",
    "appendices": "appendix",
    "supplementary material": "supplementary_material",
}


def normalize_heading(value: str) -> str:
    value = unicodedata.normalize("NFKC", value)
    value = value.lower().strip()
    value = re.sub(r"^\s*[\d]+(?:\.\d+)*\.?\s*", "", value)
    value = re.sub(r"^\s*[a-z]\.\s*", "", value)
    value = re.sub(r"[^a-z0-9 ]+", " ", value)
    return " ".join(value.split())


def classify_heading(heading: str) -> tuple[str | None, str]:
    normalized = normalize_heading(heading)

    if normalized in CANONICAL_SECTIONS:
        return CANONICAL_SECTIONS[normalized], "canonical"

    # Handle headings such as "Appendix A" and "A Additional Details".
    if normalized.startswith("appendix "):
        return "appendix", "canonical"

    if normalized.startswith("appendix for "):
        return "appendix", "canonical"

    if re.match(r"^[a-z] additional details", normalized):
        return "appendix", "canonical"

    if re.match(r"^[a-z] detailed experimental setup", normalized):
        return "appendix", "canonical"

    return None, "unclassified"


def _clean_heading(value: str) -> str:
    value = re.sub(r"\s+#+\s*$", "", value)
    return value.strip()


def _is_special_heading(line: str) -> bool:
    return normalize_heading(line) in {
        "abstract",
        "references",
        "bibliography",
        "acknowledgements",
        "acknowledgments",
    }


def _get_page_number(chunk: dict, fallback: int) -> int:
    metadata = chunk.get("metadata") or {}
    page_number = metadata.get("page_number")

    if isinstance(page_number, int) and page_number > 0:
        return page_number

    return fallback


def _collect_markdown_candidates(chunks: list[dict]) -> tuple[list[HeadingCandidate], dict]:
    candidates = []
    page_lines = {}

    heading_pattern = re.compile(r"^(#{2,6})\s+(.+?)\s*$")

    for fallback_page, chunk in enumerate(chunks, start=1):
        page = _get_page_number(chunk, fallback_page)
        text = chunk.get("text") or ""
        lines = text.splitlines()

        page_lines[page] = lines

        for line_index, raw_line in enumerate(lines):
            line = raw_line.strip()

            if not line:
                continue

            match = heading_pattern.match(line)

            if match:
                level = len(match.group(1))
                heading = _clean_heading(match.group(2))

                if not heading:
                    continue

                # Ignore likely bullet/list headings.
                if heading.startswith(("-", "*", "•")):
                    continue

                candidates.append(
                    HeadingCandidate(
                        heading=heading,
                        page=page,
                        line_index=line_index,
                        level=level,
                        evidence={"markdown"},
                    )
                )

            elif _is_special_heading(line):
                candidates.append(
                    HeadingCandidate(
                        heading=line,
                        page=page,
                        line_index=line_index,
                        level=2,
                        evidence={"standalone_heading"},
                    )
                )

    return candidates, page_lines


def _merge_bookmarks(
    candidates: list[HeadingCandidate],
    chunks: list[dict],
    page_lines: dict,
    bookmarks: list,
) -> None:
    """
    Use bookmarks as supporting evidence and recover bookmark headings
    that appear as standalone lines in the corresponding page chunk.
    """

    for bookmark in bookmarks:
        if len(bookmark) < 3:
            continue

        bookmark_level, bookmark_title, bookmark_page = bookmark[:3]

        if not isinstance(bookmark_page, int) or bookmark_page <= 0:
            continue

        normalized_title = normalize_heading(bookmark_title)

        matching = next(
            (
                candidate
                for candidate in candidates
                if candidate.page == bookmark_page
                and normalize_heading(candidate.heading) == normalized_title
            ),
            None,
        )

        if matching:
            matching.evidence.add("bookmark")
            matching.bookmark_level = bookmark_level
            continue

        lines = page_lines.get(bookmark_page, [])

        for line_index, raw_line in enumerate(lines):
            line = re.sub(r"^#{2,6}\s+", "", raw_line.strip())

            if normalize_heading(line) != normalized_title:
                continue

            candidates.append(
                HeadingCandidate(
                    heading=bookmark_title.strip(),
                    page=bookmark_page,
                    line_index=line_index,
                    level=bookmark_level + 1,
                    evidence={"bookmark"},
                    bookmark_level=bookmark_level,
                )
            )
            break


def _deduplicate_candidates(
    candidates: list[HeadingCandidate],
) -> list[HeadingCandidate]:
    unique = {}

    for candidate in candidates:
        key = (
            candidate.page,
            candidate.line_index,
            normalize_heading(candidate.heading),
        )

        existing = unique.get(key)

        if existing is None:
            unique[key] = candidate
        else:
            existing.evidence.update(candidate.evidence)

            if candidate.bookmark_level is not None:
                existing.bookmark_level = candidate.bookmark_level

            existing.level = min(existing.level, candidate.level)

    return sorted(
        unique.values(),
        key=lambda item: (item.page, item.line_index),
    )


def _build_sections(
    candidates: list[HeadingCandidate],
    page_lines: dict,
    page_count: int,
) -> list[DetectedSection]:
    sections = []
    hierarchy_stack = []

    for index, candidate in enumerate(candidates):
        current_position = (candidate.page, candidate.line_index)

        next_position = None

        if index + 1 < len(candidates):
            next_candidate = candidates[index + 1]
            next_position = (
                next_candidate.page,
                next_candidate.line_index,
            )

        content_lines = []

        for page in sorted(page_lines):
            if page < candidate.page:
                continue

            if next_position and page > next_position[0]:
                break

            lines = page_lines[page]

            start_line = (
                candidate.line_index + 1
                if page == candidate.page
                else 0
            )

            end_line = len(lines)

            if next_position and page == next_position[0]:
                end_line = next_position[1]

            if end_line > start_line:
                content_lines.extend(lines[start_line:end_line])

        content = "\n".join(content_lines).strip()

        while hierarchy_stack and hierarchy_stack[-1][0] >= candidate.level:
            hierarchy_stack.pop()

        parent_index = (
            hierarchy_stack[-1][1]
            if hierarchy_stack
            else None
        )

        canonical_key, classification_type = classify_heading(
            candidate.heading
        )

        evidence = sorted(candidate.evidence)

        confidence = 0.90

        if "markdown" in candidate.evidence:
            confidence = 0.95

        if "bookmark" in candidate.evidence:
            confidence = min(0.99, confidence + 0.04)

        if "standalone_heading" in candidate.evidence:
            confidence = 0.80

        section = DetectedSection(
            position=len(sections) + 1,
            original_heading=candidate.heading[:500],
            canonical_key=canonical_key,
            proposed_key=None,
            classification_type=classification_type,
            content=content,
            start_page=candidate.page,
            end_page=(
                next_position[0]
                if next_position
                else page_count
            ),
            confidence_score=confidence,
            classification_metadata={
                "heading_level": candidate.level,
                "evidence": evidence,
                "bookmark_level": candidate.bookmark_level,
                "detector": "pymupdf4llm_hybrid_v1",
            },
            parent_index=parent_index,
        )

        sections.append(section)
        hierarchy_stack.append((candidate.level, len(sections) - 1))

    # Correct page ranges when adjacent sections begin on the same page.
    for index, section in enumerate(sections):
        if index + 1 < len(sections):
            section.end_page = sections[index + 1].start_page
        else:
            section.end_page = page_count

        section.end_page = max(
            section.start_page,
            section.end_page,
        )

    return sections


def detect_sections(pdf_path: str | Path) -> list[DetectedSection]:
    """
    Detect research-paper sections from a PDF.

    Markdown provides heading candidates and page-aware text.
    PDF bookmarks provide independent hierarchy evidence.
    """

    pdf_path = Path(pdf_path)

    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    with pymupdf.open(pdf_path) as document:
        if document.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")

        page_count = len(document)
        bookmarks = document.get_toc()

        chunks = pymupdf4llm.to_markdown(
            document,
            page_chunks=True,
            show_progress=False,
        )

    candidates, page_lines = _collect_markdown_candidates(chunks)

    _merge_bookmarks(
        candidates,
        chunks,
        page_lines,
        bookmarks,
    )

    candidates = _deduplicate_candidates(candidates)

    if not candidates:
        raise ValueError(
            "No section headings could be detected in this PDF."
        )

    sections = _build_sections(
        candidates,
        page_lines,
        page_count,
    )

    return sections
