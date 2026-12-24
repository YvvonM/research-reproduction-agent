
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.services.section_persistence_service import persist_sections


def make_section(position, heading, parent_index=None):
    return SimpleNamespace(
        position=position,
        original_heading=heading,
        canonical_key=None,
        proposed_key=None,
        classification_type="unclassified",
        content=f"Content for {heading}",
        start_page=position,
        end_page=position,
        confidence_score=0.9,
        classification_metadata={},
        parent_index=parent_index,
    )


def test_persist_sections_creates_parent_relationships(monkeypatch):
    from app.services import section_persistence_service

    db = Mock()
    db.query.return_value.filter.return_value.delete.return_value = 0

    created = []

    class FakePaperSection:
        processing_run_id = Mock()

        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)
            self.id = None

    def capture_add(record):
        if record.id is None:
            record.id = uuid4()
        created.append(record)

    db.add.side_effect = capture_add

    monkeypatch.setattr(
        section_persistence_service,
        "PaperSection",
        FakePaperSection,
    )

    sections = [
        make_section(1, "Introduction"),
        make_section(2, "Background", parent_index=0),
    ]

    run_id = uuid4()

    count = persist_sections(
        db,
        processing_run_id=run_id,
        sections=sections,
    )

    assert count == 2
    assert len(created) == 2

    assert created[0].parent_section_id is None
    assert created[1].parent_section_id == created[0].id

    db.flush.assert_called()
    db.commit.assert_called_once()


def test_persist_sections_rolls_back_on_failure(monkeypatch):
    from app.services import section_persistence_service

    db = Mock()
    db.query.return_value.filter.return_value.delete.return_value = 0

    class FakePaperSection:
        processing_run_id = Mock()

        def __init__(self, **kwargs):
            raise RuntimeError("Database insertion failed")

    monkeypatch.setattr(
        section_persistence_service,
        "PaperSection",
        FakePaperSection,
    )

    with pytest.raises(RuntimeError):
        persist_sections(
            db,
            processing_run_id=uuid4(),
            sections=[make_section(1, "Introduction")],
        )

    db.rollback.assert_called_once()
