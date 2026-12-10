from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from evolution_test_utils import logical_snapshot

from memory_engine.evolution.backup import EvolutionBackupService
from memory_engine.evolution.database import EvolutionDatabase
from memory_engine.evolution.errors import EvolutionBackupError


def _prepare_database(tmp_path: Path) -> tuple[EvolutionDatabase, EvolutionBackupService, Path]:
    database = EvolutionDatabase(tmp_path / "evolution.db")
    database.migrate()
    with sqlite3.connect(database.path) as connection:
        connection.execute("INSERT INTO schema_meta(key, value) VALUES('fixture', 'backup-test')")
        connection.commit()
    return database, EvolutionBackupService(database), tmp_path / "backups"


def test_backup_and_restore_round_trip(tmp_path: Path) -> None:
    database, service, backup_dir = _prepare_database(tmp_path)
    snapshot_before = logical_snapshot(database.path)

    backup_path = service.create_backup(backup_dir)
    manifest = json.loads((backup_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format_version"] == 1
    assert manifest["schema_version"] == 2
    assert manifest["database_sha256"]
    assert (backup_path / "evolution.db").is_file()

    restored_path = tmp_path / "restored" / "evolution.db"
    result = service.restore_backup(
        backup_path,
        restored_path,
        confirmation="RESTORE",
    )
    assert result["ok"] is True
    assert result["schema_version"] == 2
    assert result["integrity_ok"] is True
    assert logical_snapshot(restored_path) == snapshot_before
    restored_status = EvolutionDatabase(restored_path).status()
    assert restored_status["ok"] is True
    assert restored_status["current_version"] == 2


def test_backup_database_missing_is_rejected(tmp_path: Path) -> None:
    _, service, _ = _prepare_database(tmp_path)
    missing_backup = tmp_path / "missing-backup"
    missing_backup.mkdir()

    with pytest.raises(EvolutionBackupError):
        service.restore_backup(
            missing_backup,
            tmp_path / "restored.db",
            confirmation="RESTORE",
        )


def test_manifest_missing_is_rejected(tmp_path: Path) -> None:
    _, service, backup_dir = _prepare_database(tmp_path)
    backup_path = service.create_backup(backup_dir)
    broken = tmp_path / "backup-without-manifest"
    shutil.copytree(backup_path, broken)
    (broken / "manifest.json").unlink()

    with pytest.raises(EvolutionBackupError):
        service.restore_backup(broken, tmp_path / "restored.db", confirmation="RESTORE")


def test_corrupted_backup_is_rejected(tmp_path: Path) -> None:
    _, service, backup_dir = _prepare_database(tmp_path)
    backup_path = service.create_backup(backup_dir)
    broken = tmp_path / "corrupted-backup"
    shutil.copytree(backup_path, broken)
    with (broken / "evolution.db").open("ab") as handle:
        handle.write(b"corruption")

    with pytest.raises(EvolutionBackupError):
        service.restore_backup(broken, tmp_path / "restored.db", confirmation="RESTORE")


def test_incompatible_backup_version_is_rejected(tmp_path: Path) -> None:
    _, service, backup_dir = _prepare_database(tmp_path)
    backup_path = service.create_backup(backup_dir)
    incompatible = tmp_path / "incompatible-backup"
    shutil.copytree(backup_path, incompatible)
    manifest_path = incompatible / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["schema_version"] = 999
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(EvolutionBackupError):
        service.restore_backup(
            incompatible,
            tmp_path / "restored.db",
            confirmation="RESTORE",
        )


def test_existing_restore_target_is_preserved(tmp_path: Path) -> None:
    _, service, backup_dir = _prepare_database(tmp_path)
    backup_path = service.create_backup(backup_dir)
    target = tmp_path / "existing.db"
    target.write_bytes(b"do-not-overwrite")

    with pytest.raises(EvolutionBackupError):
        service.restore_backup(backup_path, target, confirmation="RESTORE")

    assert target.read_bytes() == b"do-not-overwrite"


def test_restore_requires_explicit_confirmation(tmp_path: Path) -> None:
    _, service, backup_dir = _prepare_database(tmp_path)
    backup_path = service.create_backup(backup_dir)

    with pytest.raises(EvolutionBackupError):
        service.restore_backup(backup_path, tmp_path / "restored.db", confirmation="yes")
