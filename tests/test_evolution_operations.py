from __future__ import annotations

from pathlib import Path

from evolution_test_utils import logical_snapshot

from memory_engine.config import Settings
from memory_engine.evolution.models import ExperienceOutcome
from memory_engine.evolution.runtime import EvolutionRuntime
from memory_engine.evolution.services.operations import EvolutionOperationsService


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "memory",
        evolution_db_path=tmp_path / "evolution" / "evolution.db",
        evolution_backup_dir=tmp_path / "evolution" / "backups",
    )


def test_health_report_summarizes_counts_quality_and_backup(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()
    runtime.recorder.record_experience(
        task_type="ops-test",
        task_summary="Verified operation fixture.",
        outcome=ExperienceOutcome.SUCCESS,
        metadata={
            "verification_status": "verified",
            "evidence_refs": ["pytest"],
            "scope": "general",
        },
    )
    runtime.recorder.record_experience(
        task_type="ops-test",
        task_summary="Unverified operation fixture.",
        outcome=ExperienceOutcome.SUCCESS,
        metadata={},
    )
    runtime.evaluator.evaluate_experience(runtime.experiences.list_experiences()[0].experience_id)
    runtime.backup.create_backup(settings.evolution_backup_dir)
    before = logical_snapshot(settings.evolution_db_path)
    report = EvolutionOperationsService(settings).health_report(now="2026-12-10T00:00:00Z")
    after = logical_snapshot(settings.evolution_db_path)
    assert report["ok"] is True
    assert report["schema_version"] == 2
    assert report["integrity_ok"] is True
    assert report["counts"]["experiences"] == 2
    assert report["counts"]["evaluations"] == 1
    assert report["counts"]["proposals"] == 0
    assert report["quality"]["verified"] == 1
    assert report["quality"]["unverified"] == 1
    assert report["backups"]["count"] == 1
    assert report["backups"]["manifest_present"] is True
    assert report["cost"]["llm_usage_available"] is False
    assert before == after
    assert not settings.db_path.exists()


def test_uninitialized_database_report_is_read_only(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    report = EvolutionOperationsService(settings).health_report()
    assert report["initialized"] is False
    assert report["counts"] is None
    assert settings.evolution_db_path.exists() is False
