from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from memory_engine.cli import main
from memory_engine.config import Settings
from memory_engine.evolution.database import EvolutionDatabase
from memory_engine.evolution.errors import EvolutionMigrationError, EvolutionSchemaError
from memory_engine.evolution.migrations import EVOLUTION_MIGRATIONS, EvolutionMigration


def _table_names(path: Path) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }


def _registry_with_marker() -> tuple[EvolutionMigration, ...]:
    return (
        *EVOLUTION_MIGRATIONS,
        EvolutionMigration(
            revision=3,
            name="test-marker-v3",
            statements=(
                "CREATE TABLE evolution_test_marker (marker_id INTEGER PRIMARY KEY)",
                "INSERT INTO evolution_test_marker(marker_id) VALUES(1)",
            ),
        ),
    )


def test_evolution_paths_are_distinct_and_not_created_by_memory_settings(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    settings = Settings(data_dir=data_dir)
    settings.ensure_directories()

    assert settings.evolution_db_path != settings.db_path
    assert settings.evolution_db_path.name == "evolution.db"
    assert settings.evolution_backup_dir == data_dir / "backups" / "evolution"
    assert not settings.evolution_db_path.exists()
    assert not settings.evolution_backup_dir.exists()


def test_status_is_read_only_before_first_migration(tmp_path: Path) -> None:
    path = tmp_path / "data" / "evolution.db"
    database = EvolutionDatabase(path)

    status = database.status()

    assert status["ok"] is True
    assert status["exists"] is False
    assert status["initialized"] is False
    assert status["current_version"] == 0
    assert status["target_version"] == 2
    assert status["pending_migrations"] == [1, 2]
    assert not path.exists()


def test_first_migration_creates_independent_database(tmp_path: Path) -> None:
    path = tmp_path / "data" / "evolution.db"
    database = EvolutionDatabase(path)

    result = database.migrate()

    assert result["ok"] is True
    assert result["changed"] is True
    assert result["from_version"] == 0
    assert result["to_version"] == 2
    assert result["applied_revisions"] == [1, 2]
    assert result["database"] == str(path.resolve())
    assert path.is_file()

    status = database.status()
    assert status["ok"] is True
    assert status["initialized"] is True
    assert status["current_version"] == 2
    assert status["pending_migrations"] == []
    assert status["journal_mode"] == "wal"
    assert status["integrity_ok"] is True

    assert _table_names(path) == {
        "schema_meta",
        "schema_migrations",
        "experiences",
        "evaluations",
        "proposals",
        "approvals",
    }
    with sqlite3.connect(path) as connection:
        version = connection.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
        migrations = connection.execute(
            "SELECT revision, name FROM schema_migrations ORDER BY revision"
        ).fetchall()
    assert version == ("2",)
    assert migrations == [
        (1, "evolution-metadata-baseline"),
        (2, "evolution-mvp-data-model"),
    ]


def test_repeated_migration_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    database = EvolutionDatabase(path)
    first = database.migrate()
    second = database.migrate()

    assert first["changed"] is True
    assert second["changed"] is False
    assert second["applied_revisions"] == []
    assert second["backup"] is None
    assert database.status()["current_version"] == 2
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 2
    assert not (tmp_path / "backups" / "evolution").exists()


def test_sequential_migration_creates_pre_migration_backup(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    registry = _registry_with_marker()
    backup_dir = tmp_path / "backups" / "evolution"
    database = EvolutionDatabase(path)
    database.migrate()

    result = database.migrate(migrations=registry, backup_dir=backup_dir)

    assert result["changed"] is True
    assert result["from_version"] == 2
    assert result["to_version"] == 3
    assert result["applied_revisions"] == [3]
    assert result["backup"] is not None
    backup_path = Path(result["backup"])
    assert backup_path.is_file()
    assert backup_path.with_suffix(".json").is_file()
    manifest = json.loads(backup_path.with_suffix(".json").read_text(encoding="utf-8"))
    assert manifest["source_version"] == 2
    assert manifest["target_version"] == 3
    assert manifest["database_sha256"]
    assert database.status(migrations=registry)["current_version"] == 3
    assert "evolution_test_marker" in _table_names(path)


def test_failed_migration_rolls_back_all_changes(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    database = EvolutionDatabase(path)
    database.migrate()
    failing = EvolutionMigration(
        revision=3,
        name="test-failure-v3",
        statements=(
            "CREATE TABLE evolution_rollback_probe (probe_id INTEGER PRIMARY KEY)",
            "THIS IS NOT VALID SQL",
        ),
    )

    with pytest.raises(EvolutionMigrationError):
        database.migrate(
            migrations=(*EVOLUTION_MIGRATIONS, failing),
            backup_dir=tmp_path / "backups" / "evolution",
        )

    status = database.status()
    assert status["ok"] is True
    assert status["current_version"] == 2
    assert "evolution_rollback_probe" not in _table_names(path)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 2
    assert (tmp_path / "backups" / "evolution").is_dir()


def test_unknown_schema_version_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    database = EvolutionDatabase(path)
    database.migrate()
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE schema_meta SET value = '999' WHERE key = 'schema_version'")
        connection.commit()

    status = database.status()
    assert status["ok"] is False
    assert status["compatible"] is False
    assert status["current_version"] == 999

    with pytest.raises(EvolutionSchemaError):
        database.migrate()


def test_database_lock_fails_without_partial_migration(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    EvolutionDatabase(path).migrate()
    registry = _registry_with_marker()
    lock = sqlite3.connect(path, timeout=1)
    try:
        lock.execute("BEGIN IMMEDIATE")
        with pytest.raises(EvolutionMigrationError):
            EvolutionDatabase(path, timeout_seconds=0.05).migrate(
                migrations=registry,
                backup_before_migration=False,
            )
    finally:
        lock.rollback()
        lock.close()

    status = EvolutionDatabase(path).status()
    assert status["ok"] is True
    assert status["current_version"] == 2
    assert "evolution_test_marker" not in _table_names(path)


def test_applied_migration_checksum_mismatch_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    database = EvolutionDatabase(path)
    database.migrate()
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE schema_migrations SET checksum = 'invalid' WHERE revision = 1")
        connection.commit()

    status = database.status()
    assert status["ok"] is False
    assert status["compatible"] is False

    with pytest.raises(EvolutionSchemaError):
        database.migrate()


def test_cli_status_does_not_create_databases_and_migrate_skips_memory_db(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "pme"
    memory_db = data_dir / "memory.db"
    evolution_db = data_dir / "evolution.db"

    assert main(["--data-dir", str(data_dir), "evolution", "status"]) == 0
    status_output = json.loads(capsys.readouterr().out)
    assert status_output["exists"] is False
    assert not memory_db.exists()
    assert not evolution_db.exists()

    assert main(["--data-dir", str(data_dir), "evolution", "migrate"]) == 0
    migrate_output = json.loads(capsys.readouterr().out)
    assert migrate_output["changed"] is True
    assert not memory_db.exists()
    assert evolution_db.exists()

    assert main(["--data-dir", str(data_dir), "evolution", "status"]) == 0
    status_output = json.loads(capsys.readouterr().out)
    assert status_output["current_version"] == 2
    assert status_output["journal_mode"] == "wal"
    assert not memory_db.exists()


def test_existing_cli_init_still_creates_only_memory_db(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "pme"

    assert main(["--data-dir", str(data_dir), "init"]) == 0
    output = json.loads(capsys.readouterr().out)

    assert output["ok"] is True
    assert (data_dir / "memory.db").is_file()
    assert not (data_dir / "evolution.db").exists()
