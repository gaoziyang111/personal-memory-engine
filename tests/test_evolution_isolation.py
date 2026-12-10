from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from evolution_test_utils import logical_snapshot

from memory_engine.config import Settings
from memory_engine.evolution.runtime import EvolutionRuntime
from memory_engine.models import MemoryCreate
from memory_engine.runtime import Runtime


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "memory",
        evolution_db_path=tmp_path / "evolution" / "evolution.db",
        evolution_backup_dir=tmp_path / "evolution" / "backups",
    )


def test_evolution_operations_do_not_change_memory_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    memory_runtime = Runtime.create(settings)
    memory_runtime.manager.create_memory(
        MemoryCreate(
            content="Evolution isolation fixture memory.",
            category="episodic",
            tags=["isolation"],
            subject="evolution-isolation",
        ),
        actor="isolation-test",
    )
    memory_before = logical_snapshot(settings.db_path)

    evolution_runtime = EvolutionRuntime.create(settings)
    assert set(vars(evolution_runtime)) == {
        "settings",
        "database",
        "backup",
        "experiences",
        "recorder",
        "evaluations",
        "evaluator",
        "proposals",
        "proposals_service",
        "approvals",
        "approval_service",
        "llm",
    }
    assert not hasattr(evolution_runtime, "repository")
    assert not hasattr(evolution_runtime, "manager")
    assert not hasattr(evolution_runtime, "memory_manager")

    status_before = evolution_runtime.database.status()
    assert status_before["exists"] is False
    assert logical_snapshot(settings.db_path) == memory_before
    assert not settings.evolution_db_path.exists()

    migration = evolution_runtime.database.migrate()
    assert migration["changed"] is True
    assert logical_snapshot(settings.db_path) == memory_before

    status_after = evolution_runtime.database.status()
    assert status_after["current_version"] == 2
    assert logical_snapshot(settings.db_path) == memory_before

    backup_path = evolution_runtime.backup.create_backup(settings.evolution_backup_dir)
    assert backup_path.is_dir()
    assert logical_snapshot(settings.db_path) == memory_before


def test_evolution_import_does_not_create_databases(tmp_path: Path) -> None:
    data_dir = tmp_path / "unused-data"
    project_root = Path.cwd()
    environment = os.environ.copy()
    environment["PME_DATA_DIR"] = str(data_dir)
    environment["PYTHONPATH"] = str(project_root / "src")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import memory_engine.evolution.cli; import memory_engine.evolution.runtime",
        ],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert not (data_dir / "memory.db").exists()
    assert not (data_dir / "evolution.db").exists()


def test_evolution_can_initialize_without_memory_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    evolution_runtime = EvolutionRuntime.create(settings)

    evolution_runtime.database.migrate()
    backup_path = evolution_runtime.backup.create_backup(settings.evolution_backup_dir)

    assert evolution_runtime.database.status()["current_version"] == 2
    assert backup_path.is_dir()
    assert not settings.db_path.exists()
