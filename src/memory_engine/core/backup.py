from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..config import Settings
from ..errors import BackupError, ProtectedOperationError
from ..storage import Database, MemoryRepository


class BackupService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        repository: MemoryRepository,
        markdown_sync: Any,
    ) -> None:
        self.settings = settings
        self.database = database
        self.repository = repository
        self.markdown_sync = markdown_sync

    def create_backup(self, *, label: str | None = None) -> Path:
        self.settings.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        suffix = f"-{label}" if label else ""
        target = self.settings.backup_dir / f"backup-{stamp}{suffix}"
        target.mkdir(parents=False, exist_ok=False)
        db_target = target / "memory.db"
        try:
            source = sqlite3.connect(self.database.path)
            destination = sqlite3.connect(db_target)
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()

            if self.settings.markdown_dir.exists():
                shutil.copytree(self.settings.markdown_dir, target / "markdown")

            manifest = {
                "format_version": 1,
                "created_at": datetime.now(UTC).isoformat(),
                "database_sha256": self._sha256(db_target),
                "database_bytes": db_target.stat().st_size,
            }
            (target / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return target
        except Exception as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise BackupError("Unable to create backup", details={"reason": str(exc)}) from exc

    def list_backups(self) -> list[dict[str, Any]]:
        if not self.settings.backup_dir.exists():
            return []
        result = []
        for path in sorted(self.settings.backup_dir.glob("backup-*"), reverse=True):
            if not path.is_dir():
                continue
            manifest_path = path / "manifest.json"
            manifest = {}
            if manifest_path.exists():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    manifest = {"error": "invalid manifest"}
            result.append({"path": str(path), **manifest})
        return result

    def restore_backup(self, backup_path: str | Path, *, confirmation: str) -> dict[str, Any]:
        if confirmation != "RESTORE":
            raise ProtectedOperationError('restore requires confirmation="RESTORE"')
        source_path = Path(backup_path).expanduser().resolve()
        source_db = source_path / "memory.db"
        if not source_path.is_dir() or not source_db.is_file():
            raise BackupError("backup database was not found", details={"path": str(source_path)})
        manifest_path = source_path / "manifest.json"
        if not manifest_path.is_file():
            raise BackupError("backup manifest was not found", details={"path": str(source_path)})
        expected_hash = json.loads(manifest_path.read_text(encoding="utf-8")).get("database_sha256")
        if not expected_hash or self._sha256(source_db) != expected_hash:
            raise BackupError("backup database checksum does not match manifest")

        pre_restore = self.create_backup(label="pre-restore")
        target_dir = self.database.path.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".restore-", suffix=".db", dir=target_dir)
        os.close(fd)
        temp_path = Path(temp_name)
        try:
            source = sqlite3.connect(source_db)
            destination = sqlite3.connect(temp_path)
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()
            check = sqlite3.connect(temp_path)
            try:
                integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                check.close()
            if integrity != "ok":
                raise BackupError(
                    "backup failed SQLite integrity check", details={"result": integrity}
                )

            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(self.database.path) + suffix)
                if sidecar.exists():
                    sidecar.unlink()
            os.replace(temp_path, self.database.path)
            self.database.initialize()
            self.database.rebuild_fts()
            sync = self.markdown_sync()
            return {
                "restored_from": str(source_path),
                "pre_restore_backup": str(pre_restore),
                "integrity_ok": True,
                "markdown": sync,
            }
        except Exception as exc:
            if temp_path.exists():
                temp_path.unlink()
            if isinstance(exc, BackupError):
                raise
            raise BackupError("Unable to restore backup", details={"reason": str(exc)}) from exc

    def export_json(self, destination: str | Path | None = None) -> Path:
        if destination is None:
            export_dir = self.settings.data_dir / "exports"
            export_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            destination = export_dir / f"memory-export-{stamp}.json"
        path = Path(destination).expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.repository.export_data()
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
