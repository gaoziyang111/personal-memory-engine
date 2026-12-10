from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .errors import EvolutionMigrationError, EvolutionSchemaError
from .migrations import EVOLUTION_MIGRATIONS, EvolutionMigration


@dataclass(frozen=True)
class EvolutionMigrationState:
    initialized: bool
    version: int
    applied: tuple[tuple[int, str, str], ...]


class EvolutionDatabase:
    """Dedicated SQLite database for Evolution data.

    The class never imports or connects to the Memory database. Migration is an
    explicit operation; status checks open the database read-only and never create
    or modify it.
    """

    def __init__(self, path: Path, *, timeout_seconds: float = 5.0) -> None:
        self.path = Path(path).expanduser().resolve()
        self.timeout_seconds = timeout_seconds

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    def status(self, *, migrations: Sequence[EvolutionMigration] | None = None) -> dict[str, Any]:
        registry = self._validate_registry(migrations or EVOLUTION_MIGRATIONS)
        target_version = registry[-1].revision
        result: dict[str, Any] = {
            "ok": True,
            "database": str(self.path),
            "exists": self.path.is_file(),
            "initialized": False,
            "current_version": 0,
            "target_version": target_version,
            "compatible": True,
            "pending_migrations": [migration.revision for migration in registry],
            "applied_migrations": [],
            "journal_mode": None,
            "integrity_ok": None,
            "error": None,
        }
        if not self.path.exists() or self.path.stat().st_size == 0:
            return result

        connection: sqlite3.Connection | None = None
        try:
            connection = self._connect(read_only=True)
            state = self._inspect_connection(connection)
            result.update(
                {
                    "initialized": state.initialized,
                    "current_version": state.version,
                    "applied_migrations": [
                        {"revision": revision, "name": name, "checksum": checksum}
                        for revision, name, checksum in state.applied
                    ],
                    "pending_migrations": [
                        migration.revision
                        for migration in registry
                        if migration.revision > state.version
                    ],
                }
            )
            if state.version > target_version:
                raise EvolutionSchemaError(
                    "Evolution database schema version is newer than this application",
                    details={"current_version": state.version, "target_version": target_version},
                )
            self._validate_applied_migrations(state, registry)
            result["compatible"] = state.version <= target_version
            result["journal_mode"] = self._journal_mode(connection)
            row = connection.execute("PRAGMA quick_check").fetchone()
            result["integrity_ok"] = bool(row and row[0] == "ok")
        except (EvolutionSchemaError, sqlite3.Error) as exc:
            result["ok"] = False
            result["compatible"] = False
            result["error"] = str(exc)
        finally:
            if connection is not None:
                connection.close()
        return result

    def connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        return self._connect(read_only=read_only)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if not self.path.is_file():
            raise EvolutionSchemaError("Evolution database has not been initialized")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def migrate(
        self,
        *,
        target_version: int | None = None,
        migrations: Sequence[EvolutionMigration] | None = None,
        backup_dir: Path | None = None,
        backup_before_migration: bool = True,
    ) -> dict[str, Any]:
        registry = self._validate_registry(migrations or EVOLUTION_MIGRATIONS)
        supported_version = registry[-1].revision
        target = supported_version if target_version is None else target_version
        if target < 1 or target > supported_version:
            raise EvolutionSchemaError(
                "Requested Evolution schema version is unavailable",
                details={"target_version": target, "supported_version": supported_version},
            )

        before = self._read_state()
        if before.version > supported_version:
            raise EvolutionSchemaError(
                "Evolution database schema version is newer than this application",
                details={"current_version": before.version, "supported_version": supported_version},
            )
        if before.version > target:
            raise EvolutionSchemaError(
                "Evolution database is newer than the requested target",
                details={"current_version": before.version, "target_version": target},
            )
        self._validate_applied_migrations(before, registry)
        pending_before = [
            migration for migration in registry if migration.revision > before.version
        ]
        pending_before = [migration for migration in pending_before if migration.revision <= target]
        if not pending_before:
            return self._migration_result(
                before_version=before.version,
                target_version=target,
                applied_revisions=[],
                backup_path=None,
                changed=False,
            )

        backup_path: Path | None = None
        if backup_before_migration and before.version > 0:
            backup_path = self._create_backup(
                backup_dir=backup_dir or self.path.parent / "backups" / "evolution",
                source_version=before.version,
                target_version=target,
            )

        connection: sqlite3.Connection | None = None
        applied_revisions: list[int] = []
        try:
            connection = self._connect(create_parent=True)
            connection.execute("BEGIN IMMEDIATE")
            transaction_state = self._inspect_connection(connection)
            if transaction_state.version > supported_version:
                raise EvolutionSchemaError(
                    "Evolution database schema version is newer than this application",
                    details={
                        "current_version": transaction_state.version,
                        "supported_version": supported_version,
                    },
                )
            if transaction_state.version > target:
                raise EvolutionSchemaError(
                    "Evolution database is newer than the requested target",
                    details={
                        "current_version": transaction_state.version,
                        "target_version": target,
                    },
                )
            self._validate_applied_migrations(transaction_state, registry)
            pending = [
                migration
                for migration in registry
                if migration.revision > transaction_state.version and migration.revision <= target
            ]
            for migration in pending:
                expected_revision = transaction_state.version + len(applied_revisions) + 1
                if migration.revision != expected_revision:
                    raise EvolutionMigrationError(
                        "Evolution migration sequence contains a gap",
                        details={
                            "expected_revision": expected_revision,
                            "actual_revision": migration.revision,
                        },
                    )
                for statement in migration.statements:
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations(revision, name, checksum, applied_at) "
                    "VALUES(?, ?, ?, ?)",
                    (
                        migration.revision,
                        migration.name,
                        migration.checksum,
                        _utc_now(),
                    ),
                )
                applied_revisions.append(migration.revision)

            if not applied_revisions:
                connection.rollback()
                return self._migration_result(
                    before_version=before.version,
                    target_version=target,
                    applied_revisions=[],
                    backup_path=None,
                    changed=False,
                )

            final_version = applied_revisions[-1]
            connection.execute(
                "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(final_version),),
            )
            foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise EvolutionMigrationError(
                    "Evolution migration produced foreign key violations",
                    details={"violations": len(foreign_key_errors)},
                )
            row = connection.execute("PRAGMA quick_check").fetchone()
            if not row or row[0] != "ok":
                raise EvolutionMigrationError(
                    "Evolution migration failed SQLite integrity check",
                    details={"result": row[0] if row else None},
                )
            connection.commit()
        except Exception as exc:
            if connection is not None:
                connection.rollback()
            if isinstance(exc, (EvolutionMigrationError, EvolutionSchemaError)):
                raise
            if isinstance(exc, sqlite3.Error):
                raise EvolutionMigrationError(
                    "Unable to migrate Evolution database",
                    details={"reason": str(exc)},
                ) from exc
            raise
        finally:
            if connection is not None:
                connection.close()

        after = self.status(migrations=registry)
        if not after["ok"] or after["current_version"] != target:
            raise EvolutionMigrationError(
                "Evolution migration completed but post-migration verification failed",
                details={"status": after, "backup": str(backup_path) if backup_path else None},
            )

        return self._migration_result(
            before_version=before.version,
            target_version=target,
            applied_revisions=applied_revisions,
            backup_path=backup_path,
            changed=True,
            journal_mode=after["journal_mode"],
        )

    def _connect(
        self, *, read_only: bool = False, create_parent: bool = False
    ) -> sqlite3.Connection:
        if read_only:
            if not self.path.is_file():
                raise FileNotFoundError(self.path)
            uri = self.path.resolve().as_uri() + "?mode=ro"
            connection = sqlite3.connect(uri, uri=True, timeout=self.timeout_seconds)
        else:
            if create_parent:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=self.timeout_seconds)
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout = {max(0, int(self.timeout_seconds * 1000))}")
        if not read_only:
            connection.execute("PRAGMA foreign_keys = ON")
            _enable_wal(connection, timeout_seconds=self.timeout_seconds)
            connection.execute("PRAGMA synchronous = NORMAL")
        return connection

    def _read_state(self) -> EvolutionMigrationState:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return EvolutionMigrationState(initialized=False, version=0, applied=())
        connection = self._connect(read_only=True)
        try:
            return self._inspect_connection(connection)
        finally:
            connection.close()

    def _inspect_connection(self, connection: sqlite3.Connection) -> EvolutionMigrationState:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        if not tables:
            return EvolutionMigrationState(initialized=False, version=0, applied=())

        has_meta = "schema_meta" in tables
        has_migrations = "schema_migrations" in tables
        if not has_meta or not has_migrations:
            raise EvolutionSchemaError(
                "Evolution database has unrecognized or partially initialized schema",
                details={"tables": sorted(tables)},
            )

        row = connection.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            raise EvolutionSchemaError("Evolution database schema_version is missing")
        try:
            version = int(row["value"])
        except (TypeError, ValueError) as exc:
            raise EvolutionSchemaError(
                "Evolution database schema_version is not a valid integer",
                details={"value": row["value"]},
            ) from exc
        if version < 1:
            raise EvolutionSchemaError(
                "Evolution database schema_version is invalid",
                details={"version": version},
            )
        applied = tuple(
            (
                int(applied_row["revision"]),
                str(applied_row["name"]),
                str(applied_row["checksum"]),
            )
            for applied_row in connection.execute(
                "SELECT revision, name, checksum FROM schema_migrations ORDER BY revision"
            )
        )
        return EvolutionMigrationState(initialized=True, version=version, applied=applied)

    @staticmethod
    def _validate_registry(
        migrations: Sequence[EvolutionMigration],
    ) -> tuple[EvolutionMigration, ...]:
        registry = tuple(sorted(migrations, key=lambda migration: migration.revision))
        if not registry:
            raise EvolutionSchemaError("Evolution migration registry is empty")
        expected = list(range(1, len(registry) + 1))
        actual = [migration.revision for migration in registry]
        if actual != expected:
            raise EvolutionSchemaError(
                "Evolution migration revisions must be contiguous from 1",
                details={"revisions": actual},
            )
        return registry

    @staticmethod
    def _validate_applied_migrations(
        state: EvolutionMigrationState,
        migrations: Sequence[EvolutionMigration],
    ) -> None:
        by_revision = {migration.revision: migration for migration in migrations}
        for revision, name, checksum in state.applied:
            migration = by_revision.get(revision)
            if migration is None:
                raise EvolutionSchemaError(
                    "Evolution database contains an unknown applied migration",
                    details={"revision": revision, "name": name},
                )
            if migration.name != name or migration.checksum != checksum:
                raise EvolutionSchemaError(
                    "Evolution migration checksum or name mismatch",
                    details={
                        "revision": revision,
                        "expected_name": migration.name,
                        "actual_name": name,
                        "expected_checksum": migration.checksum,
                        "actual_checksum": checksum,
                    },
                )
        expected_revisions = list(range(1, state.version + 1))
        actual_revisions = [revision for revision, _name, _checksum in state.applied]
        if actual_revisions != expected_revisions:
            raise EvolutionSchemaError(
                "Evolution database applied migrations do not match schema_version",
                details={
                    "schema_version": state.version,
                    "expected_revisions": expected_revisions,
                    "actual_revisions": actual_revisions,
                },
            )

    @staticmethod
    def _journal_mode(connection: sqlite3.Connection) -> str | None:
        try:
            row = connection.execute("PRAGMA journal_mode").fetchone()
            return str(row[0]).lower() if row else None
        except sqlite3.Error:
            return None

    def _migration_result(
        self,
        *,
        before_version: int,
        target_version: int,
        applied_revisions: list[int],
        backup_path: Path | None,
        changed: bool,
        journal_mode: str | None = None,
    ) -> dict[str, Any]:
        return {
            "ok": True,
            "database": str(self.path),
            "from_version": before_version,
            "to_version": target_version,
            "changed": changed,
            "applied_revisions": applied_revisions,
            "backup": str(backup_path) if backup_path else None,
            "journal_mode": journal_mode,
        }

    def _create_backup(
        self,
        *,
        backup_dir: Path,
        source_version: int,
        target_version: int,
    ) -> Path:
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
            backup_path = (
                backup_dir / f"evolution-v{source_version}-to-v{target_version}-{stamp}.db"
            )
            source = sqlite3.connect(self.path, timeout=self.timeout_seconds)
            destination = sqlite3.connect(backup_path)
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()
            manifest = {
                "format_version": 1,
                "source_version": source_version,
                "target_version": target_version,
                "created_at": _utc_now(),
                "database_sha256": _sha256(backup_path),
            }
            backup_path.with_suffix(".json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return backup_path
        except (OSError, sqlite3.Error) as exc:
            raise EvolutionMigrationError(
                "Unable to create Evolution pre-migration backup",
                details={"reason": str(exc)},
            ) from exc


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _enable_wal(connection: sqlite3.Connection, *, timeout_seconds: float) -> None:
    deadline = time.monotonic() + timeout_seconds
    while True:
        try:
            row = connection.execute("PRAGMA journal_mode").fetchone()
            if row and str(row[0]).lower() == "wal":
                return
            row = connection.execute("PRAGMA journal_mode = WAL").fetchone()
            if row and str(row[0]).lower() == "wal":
                return
            raise sqlite3.OperationalError("SQLite did not enable WAL journal mode")
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)
