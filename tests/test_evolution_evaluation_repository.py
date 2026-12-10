from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from memory_engine.evolution.database import EvolutionDatabase
from memory_engine.evolution.models import Evaluation, Experience, ExperienceOutcome
from memory_engine.evolution.repositories import EvaluationRepository, ExperienceRepository


def _repository(tmp_path: Path) -> EvaluationRepository:
    database = EvolutionDatabase(tmp_path / "evolution.db")
    database.migrate()
    return EvaluationRepository(database)


def _experience(experience_id: str, *, outcome: str = "success") -> Experience:
    return Experience(
        experience_id=experience_id,
        task_type="coding",
        task_summary="Evaluation repository fixture.",
        outcome=ExperienceOutcome(outcome),
        failure_category="implementation" if outcome != "success" else None,
        lesson="Test lesson.",
        created_at="2026-12-10T00:00:00Z",
        updated_at="2026-12-10T00:00:00Z",
    )


def _evaluation(evaluation_id: str, experience_id: str, *, version: str = "v1") -> Evaluation:
    return Evaluation(
        evaluation_id=evaluation_id,
        experience_id=experience_id,
        evaluator_version=version,
        scores={"correctness": 0.8, "reliability": 0.7},
        findings="Fixture evaluation.",
        confidence=0.75,
        created_at="2026-12-10T00:00:01Z",
    )


def test_insert_get_and_persist_evaluation(tmp_path: Path) -> None:
    database = EvolutionDatabase(tmp_path / "evolution.db")
    database.migrate()
    repository = EvaluationRepository(database)
    ExperienceRepository(database).insert_experience(_experience("experience-1"))
    evaluation = _evaluation("evaluation-1", "experience-1")
    repository.insert_evaluation(evaluation)

    reopened = EvaluationRepository(EvolutionDatabase(tmp_path / "evolution.db"))

    assert reopened.get_evaluation("evaluation-1") == evaluation


def test_list_filters_and_foreign_key(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        repository.insert_evaluation(_evaluation("evaluation-missing", "missing"))

    ExperienceRepository(repository.database).insert_experience(_experience("experience-1"))
    ExperienceRepository(repository.database).insert_experience(
        _experience("experience-2", outcome="failure")
    )
    repository.insert_evaluation(_evaluation("evaluation-a", "experience-1", version="v1"))
    repository.insert_evaluation(_evaluation("evaluation-b", "experience-1", version="v2"))
    repository.insert_evaluation(_evaluation("evaluation-c", "experience-2", version="v1"))

    by_experience = repository.list_evaluations(experience_id="experience-1")
    by_version = repository.list_evaluations(evaluator_version="v2")

    assert {item.evaluation_id for item in by_experience} == {"evaluation-a", "evaluation-b"}
    assert [item.evaluation_id for item in by_version] == ["evaluation-b"]
