
from app.services.section_detection_service import (
    _build_sections,
    _collect_markdown_candidates,
    _deduplicate_candidates,
    classify_heading,
    normalize_heading,
)


def test_normalize_numbered_heading():
    assert normalize_heading("3.2 Multi-Head Attention") == (
        "multi head attention"
    )


def test_classify_common_sections():
    assert classify_heading("1 Introduction") == (
        "introduction",
        "canonical",
    )

    assert classify_heading("References") == (
        "references",
        "canonical",
    )


def test_unknown_heading_remains_unclassified():
    assert classify_heading("A Novel Training Strategy") == (
        None,
        "unclassified",
    )


def test_markdown_heading_detection():
    chunks = [
        {
            "metadata": {"page_number": 1},
            "text": (
                "# Paper Title\n"
                "## Abstract\n"
                "Abstract content.\n"
                "## 1 Introduction\n"
                "Introduction content.\n"
                "### 1.1 Background\n"
                "Background content.\n"
            ),
        }
    ]

    candidates, page_lines = _collect_markdown_candidates(chunks)

    assert len(candidates) == 3
    assert candidates[0].heading == "Abstract"
    assert candidates[1].heading == "1 Introduction"
    assert candidates[2].heading == "1.1 Background"
    assert page_lines[1]


def test_standalone_references_heading_detection():
    chunks = [
        {
            "metadata": {"page_number": 1},
            "text": (
                "Some final discussion.\n"
                "References\n"
                "Reference entry one.\n"
            ),
        }
    ]

    candidates, _ = _collect_markdown_candidates(chunks)

    assert len(candidates) == 1
    assert candidates[0].heading == "References"


def test_duplicate_heading_candidates_are_merged():
    from app.services.section_detection_service import HeadingCandidate

    candidates = [
        HeadingCandidate(
            heading="Introduction",
            page=2,
            line_index=3,
            level=2,
            evidence={"markdown"},
        ),
        HeadingCandidate(
            heading="1 Introduction",
            page=2,
            line_index=3,
            level=2,
            evidence={"bookmark"},
            bookmark_level=1,
        ),
    ]

    result = _deduplicate_candidates(candidates)

    assert len(result) == 1
    assert result[0].evidence == {"markdown", "bookmark"}


def test_section_hierarchy_and_content_boundaries():
    from app.services.section_detection_service import HeadingCandidate

    candidates = [
        HeadingCandidate(
            heading="Introduction",
            page=1,
            line_index=0,
            level=2,
            evidence={"markdown"},
        ),
        HeadingCandidate(
            heading="Background",
            page=1,
            line_index=2,
            level=3,
            evidence={"markdown"},
        ),
        HeadingCandidate(
            heading="Experiments",
            page=2,
            line_index=0,
            level=2,
            evidence={"markdown"},
        ),
    ]

    page_lines = {
        1: [
            "## Introduction",
            "Introduction text.",
            "### Background",
            "Background text.",
        ],
        2: [
            "## Experiments",
            "Experiment text.",
        ],
    }

    sections = _build_sections(
        candidates,
        page_lines,
        page_count=2,
    )

    assert len(sections) == 3

    assert sections[0].parent_index is None
    assert sections[1].parent_index == 0
    assert sections[2].parent_index is None

    assert sections[0].content == "Introduction text."
    assert sections[1].content == "Background text."
    assert sections[2].content == "Experiment text."

    assert sections[0].start_page == 1
    assert sections[2].start_page == 2
