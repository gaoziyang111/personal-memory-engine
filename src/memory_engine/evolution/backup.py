from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .database import EvolutionDatabase
from .errors import EvolutionBackupError
from .migrations import EVOLUTION_SCHEMA_VERSION

BACKUP_FORMAT_VERSION = 1
BACKUP_DB_NAME = "evolution.db"
MANIFEST_NAME = "manifest.json"


class EvolutionBackupService:
    """Create and restore verified standalone Evolution database backups."""

    def __init__(self, database: EvolutionDatabase) -> None:
        self.database = database

    def create_backup(self, backup_dir: Path, *, label: str | None = None) -> Path:
        if not self.database.path.is_file():
            raise EvolutionBackupError("Evolution database does not exist")

        source_status = self.database.status()
        if not source_status["ok"] or not source_status["initialized"]:
            raise EvolutionBackupError(
                "Evolution database is not ready for backup",
                details={"status": source_status},
            )

        backup_dir = Path(backup_dir).expanduser().resolve()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        suffix = f"-{_safe_label(label)}" if label else ""
        target = backup_dir / f"evolution-backup-{stamp}{suffix}"
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            target.mkdir(parents=False, exist_ok=False)
            db_target = target / BACKUP_DB_NAME
            source = sqlite3.connect(self.database.path, timeout=self.database.timeout_seconds)
            destination = sqlite3.connect(db_target)
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()

            restored_status = EvolutionDatabase(db_target).status()
            if (
                not restored_status["ok"]
                or restored_status["current_version"] != source_status["current_version"]
            ):
                raise EvolutionBackupError(
                    "Evolution backup failed post-copy verification",
                    details={"status": restored_status},
                )

            manifest = {
                "format_version": BACKUP_FORMAT_VERSION,
                "created_at": _utc_now(),
                "schema_version": source_status["current_version"],
                "database_sha256": _sha256(db_target),
                "database_bytes": db_target.stat().st_size,
            }
            (target / MANIFEST_NAME).write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return target
        except EvolutionBackupError:
            shutil.rmtree(target, ignore_errors=True)
            raise
        except (OSError, sqlite3.Error) as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise EvolutionBackupError(
                "Unable to create Evolution backup",
                details={"reason": str(exc)},
            ) from exc

    def restore_backup(
        self,
        backup_path: Path,
        target_path: Path,
        *,
        confirmation: str,
    ) -> dict[str, Any]:
        if confirmation != "RESTORE":
            raise EvolutionBackupError('Evolution restore requires confirmation="RESTORE"')

        backup_path = Path(backup_path).expanduser().resolve()
        target_path = Path(target_path).expanduser().resolve()
        source_db = backup_path / BACKUP_DB_NAME
        manifest_path = backup_path / MANIFEST_NAME
        if not backup_path.is_dir() or not source_db.is_file():
            raise EvolutionBackupError("Evolution backup database was not found")
        if not manifest_path.is_file():
            raise EvolutionBackupError("Evolution backup manifest was not found")
        if target_path.exists():
            raise EvolutionBackupError(
                "Evolution restore target already exists",
                details={"target": str(target_path)},
            )

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise EvolutionBackupError("Evolution backup manifest is invalid") from exc
        if manifest.get("format_version") != BACKUP_FORMAT_VERSION:
            raise EvolutionBackupError(
                "Evolution backup format version is incompatible",
                details={"format_version": manifest.get("format_version")},
            )
        expected_hash = manifest.get("database_sha256")
        if not expected_hash or _sha256(source_db) != expected_hash:
            raise EvolutionBackupError("Evolution backup checksum does not match manifest")

        backup_status = EvolutionDatabase(source_db).status()
        manifest_schema_version = manifest.get("schema_version")
        if (
            not backup_status["ok"]
            or backup_status["current_version"] != EVOLUTION_SCHEMA_VERSION
            or backup_status["current_version"] != manifest_schema_version
        ):
            raise EvolutionBackupError(
                "Evolution backup schema version is incompatible",
                details={
                    "status": backup_status,
                    "manifest_schema_version": manifest_schema_version,
                    "supported_schema_version": EVOLUTION_SCHEMA_VERSION,
                },
            )

        target_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=".evolution-restore-",
            suffix=".db",
            dir=target_path.parent,
        )
        os.close(fd)
        temp_path = Path(temp_name)
        try:
            shutil.copy2(source_db, temp_path)
            if _sha256(temp_path) != expected_hash:
                raise EvolutionBackupError("Restored Evolution database checksum mismatch")
            restored_status = EvolutionDatabase(temp_path).status()
            if not restored_status["ok"] or not restored_status["integrity_ok"]:
                raise EvolutionBackupError(
                    "Restored Evolution database failed integrity verification",
                    details={"status": restored_status},
                )
            os.replace(temp_path, target_path)
            return {
                "ok": True,
                "restored_from": str(backup_path),
                "target": str(target_path),
                "schema_version": backup_status["current_version"],
                "integrity_ok": True,
            }
        except EvolutionBackupError:
            raise
        except OSError as exc:
            raise EvolutionBackupError(
                "Unable to restore Evolution backup",
                details={"reason": str(exc)},
            ) from exc
        finally:
            if temp_path.exists():
                temp_path.unlink()


def _safe_label(label: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_-]+", "-", label.strip())
    normalized = normalized.strip("-_")
    if not normalized:
        raise EvolutionBackupError("Backup label must contain a safe character")
    return normalized[:80]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
