from __future__ import annotations

from pathlib import Path

import pytest
from evolution_test_utils import logical_snapshot
from pydantic import ValidationError

from memory_engine.config import Settings
from memory_engine.errors import ConflictError
from memory_engine.evolution.errors import EvolutionValidationError
from memory_engine.evolution.models import ExperienceOutcome, ExperienceUpdate
from memory_engine.evolution.runtime import EvolutionRuntime
from memory_engine.models import MemoryCreate
from memory_engine.runtime import Runtime


def _runtime(tmp_path: Path) -> EvolutionRuntime:
    settings = Settings(
        data_dir=tmp_path / "memory",
        evolution_db_path=tmp_path / "evolution" / "evolution.db",
        evolution_backup_dir=tmp_path / "evolution" / "backups",
    )
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()
    return runtime


@pytest.mark.parametrize(
    ("outcome", "failure_category"),
    [
        (ExperienceOutcome.SUCCESS, None),
        (ExperienceOutcome.PARTIAL, "verification"),
        (ExperienceOutcome.FAILURE, "implementation"),
    ],
)
def test_record_experience_outcomes(
    tmp_path: Path,
    outcome: ExperienceOutcome,
    failure_category: str | None,
) -> None:
    runtime = _runtime(tmp_path)

    result = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Implemented a safety test.",
        outcome=outcome,
        lesson="Use temporary databases.",
        failure_category=failure_category,
        metadata={"source": "unit-test"},
    )

    assert result.created is True
    assert result.experience.outcome == outcome
    assert runtime.recorder.get_experience(result.experience.experience_id) == result.experience
    assert runtime.experiences.list_experiences() == [result.experience]


def test_invalid_experience_input_is_rejected(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)

    with pytest.raises((ValidationError, EvolutionValidationError)):
        runtime.recorder.record_experience(
            task_type=" ",
            task_summary="Summary",
            outcome="success",
        )
    with pytest.raises((ValidationError, EvolutionValidationError)):
        runtime.recorder.record_experience(
            task_type="coding",
            task_summary="Summary",
            outcome="success",
            failure_category="should-not-exist",
        )
    with pytest.raises(ValidationError):
        runtime.recorder.record_experience(
            task_type="coding",
            task_summary="Summary",
            outcome="unknown",
        )


def test_idempotency_key_prevents_duplicate_records_and_detects_conflicts(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    first = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Summary",
        outcome="success",
        lesson="Lesson",
        metadata={"request": "one"},
        idempotency_key="same-request",
    )
    second = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Summary",
        outcome="success",
        lesson="Lesson",
        metadata={"request": "one"},
        idempotency_key="same-request",
    )

    assert first.created is True
    assert second.created is False
    assert second.experience.experience_id == first.experience.experience_id
    assert len(runtime.experiences.list_experiences()) == 1

    with pytest.raises(ConflictError):
        runtime.recorder.record_experience(
            task_type="coding",
            task_summary="Different summary",
            outcome="failure",
            lesson="Different lesson",
            failure_category="implementation",
            idempotency_key="same-request",
        )


def test_query_filters_and_time_window(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Coding success",
        outcome="success",
        idempotency_key="filter-1",
    )
    runtime.recorder.record_experience(
        task_type="research",
        task_summary="Research failure",
        outcome="failure",
        failure_category="source-error",
        idempotency_key="filter-2",
    )

    coding = runtime.recorder.list_experiences(task_type="coding")
    failures = runtime.recorder.list_experiences(outcome="failure")
    all_results = runtime.recorder.list_experiences(
        created_from="2000-01-01T00:00:00Z",
        created_to="2999-01-01T00:00:00Z",
    )

    assert [item.task_type for item in coding] == ["coding"]
    assert [item.outcome.value for item in failures] == ["failure"]
    assert len(all_results) == 2

    with pytest.raises(ValueError):
        runtime.recorder.list_experiences(created_from="not-a-time")
    with pytest.raises(ValueError):
        runtime.recorder.list_experiences(
            created_from="2026-02-01T00:00:00Z",
            created_to="2026-01-01T00:00:00Z",
        )
    with pytest.raises(ValueError):
        runtime.recorder.list_experiences(limit=0)


def test_recorded_experience_persists_after_runtime_reload(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    result = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Persist this.",
        outcome="partial",
        failure_category="verification",
    )
    reloaded = EvolutionRuntime.create(runtime.settings)

    assert reloaded.recorder.get_experience(result.experience.experience_id) == result.experience


def test_sensitive_fields_are_rejected(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)

    with pytest.raises((ValidationError, EvolutionValidationError)):
        runtime.recorder.record_experience(
            task_type="coding",
            task_summary="api_key=" + ("a" * 32),
            outcome="failure",
            failure_category="auth",
        )
    with pytest.raises((ValidationError, EvolutionValidationError)):
        runtime.recorder.record_experience(
            task_type="coding",
            task_summary="Safe summary",
            outcome="failure",
            failure_category="auth",
            metadata={"nested": {"token": "Bearer " + ("b" * 24)}},
        )


def test_experience_recording_does_not_modify_memory_database(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "memory",
        evolution_db_path=tmp_path / "evolution" / "evolution.db",
        evolution_backup_dir=tmp_path / "evolution" / "backups",
    )
    memory_runtime = Runtime.create(settings)
    memory_runtime.manager.create_memory(
        MemoryCreate(
            content="Evolution recorder isolation fixture.",
            category="episodic",
            tags=["recorder-isolation"],
        ),
        actor="test",
    )
    before = logical_snapshot(settings.db_path)
    evolution_runtime = EvolutionRuntime.create(settings)
    evolution_runtime.database.migrate()

    evolution_runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Memory isolation check.",
        outcome="success",
    )

    assert logical_snapshot(settings.db_path) == before


def test_failed_experience_insert_rolls_back(tmp_path: Path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)

    def fail_insert(*args, **kwargs):
        raise RuntimeError("simulated insert failure")

    monkeypatch.setattr(runtime.experiences, "insert_experience", fail_insert)
    with pytest.raises(RuntimeError):
        runtime.recorder.record_experience(
            task_type="coding",
            task_summary="This must roll back.",
            outcome="failure",
            failure_category="storage",
            idempotency_key="rollback-request",
        )

    assert runtime.experiences.list_experiences() == []


def test_update_non_audit_fields_preserves_audit_fields(tmp_path: Path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    recorded = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Update me.",
        outcome="failure",
        lesson="Original lesson.",
        failure_category="implementation",
        metadata={"version": 1},
    )
    original = recorded.experience
    monkeypatch.setattr(
        "memory_engine.evolution.services.experience_recorder.utc_now",
        lambda: "2026-12-10T00:00:05Z",
    )

    updated = runtime.recorder.update_experience(
        original.experience_id,
        ExperienceUpdate(
            lesson="Updated lesson.",
            failure_category=None,
            metadata={"version": 2},
        ),
    )

    assert updated.lesson == "Updated lesson."
    assert updated.failure_category is None
    assert updated.metadata == {"version": 2}
    assert updated.task_summary == original.task_summary
    assert updated.outcome == original.outcome
    assert updated.created_at == original.created_at
    assert updated.updated_at == "2026-12-10T00:00:05Z"

    success = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Successful task.",
        outcome="success",
    )
    with pytest.raises(ValueError):
        runtime.recorder.update_experience(
            success.experience.experience_id,
            ExperienceUpdate(failure_category="cannot-apply-to-success"),
        )

    with pytest.raises(ValidationError):
        ExperienceUpdate(outcome="success")
