from __future__ import annotations

from pathlib import Path

import pytest

from memory_engine.evolution.database import EvolutionDatabase
from memory_engine.evolution.models import Experience, ExperienceOutcome
from memory_engine.evolution.repositories import ExperienceRepository

HASH_TIME = "2026-12-10T00:00:00Z"


def _repository(tmp_path: Path) -> ExperienceRepository:
    database = EvolutionDatabase(tmp_path / "evolution.db")
    database.migrate()
    return ExperienceRepository(database)


def _experience(
    experience_id: str,
    *,
    task_type: str = "coding",
    outcome: ExperienceOutcome = ExperienceOutcome.SUCCESS,
    created_at: str = HASH_TIME,
) -> Experience:
    return Experience(
        experience_id=experience_id,
        task_type=task_type,
        task_summary=f"Summary for {experience_id}",
        outcome=outcome,
        failure_category="implementation" if outcome != ExperienceOutcome.SUCCESS else None,
        lesson=f"Lesson for {experience_id}",
        metadata={"source": "test"},
        created_at=created_at,
        updated_at=created_at,
    )


def test_insert_get_and_persist_experience(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    experience = _experience("experience-1")
    repository.insert_experience(experience)

    reopened = ExperienceRepository(EvolutionDatabase(tmp_path / "evolution.db"))
    restored = reopened.get_experience("experience-1")

    assert restored == experience


def test_list_filters_and_ordering(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    repository.insert_experience(_experience("experience-a", created_at="2026-01-01T00:00:00Z"))
    repository.insert_experience(
        _experience(
            "experience-b",
            task_type="research",
            outcome=ExperienceOutcome.FAILURE,
            created_at="2026-02-01T00:00:00Z",
        )
    )
    repository.insert_experience(_experience("experience-c", created_at="2026-03-01T00:00:00Z"))

    coding = repository.list_experiences(task_type="coding")
    failures = repository.list_experiences(outcome=ExperienceOutcome.FAILURE)
    window = repository.list_experiences(
        created_from="2026-01-15T00:00:00Z",
        created_to="2026-02-15T00:00:00Z",
    )

    assert [item.experience_id for item in coding] == ["experience-c", "experience-a"]
    assert [item.experience_id for item in failures] == ["experience-b"]
    assert [item.experience_id for item in window] == ["experience-b"]


def test_update_only_supported_non_audit_fields(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    original = _experience("experience-1")
    repository.insert_experience(original)

    updated = repository.update_experience(
        "experience-1",
        fields={
            "lesson": "Updated lesson.",
            "failure_category": None,
            "metadata": {"reviewed": True},
        },
        updated_at="2026-12-10T00:00:01Z",
    )

    assert updated.lesson == "Updated lesson."
    assert updated.metadata == {"reviewed": True}
    assert updated.task_summary == original.task_summary
    assert updated.outcome == original.outcome
    assert updated.created_at == original.created_at
    assert updated.updated_at == "2026-12-10T00:00:01Z"

    with pytest.raises(ValueError):
        repository.update_experience(
            "experience-1",
            fields={"outcome": "failure"},
            updated_at="2026-12-10T00:00:02Z",
        )
