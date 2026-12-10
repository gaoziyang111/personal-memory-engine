from __future__ import annotations

import sqlite3
from pathlib import Path

from ...config import Settings
from ..backup import MANIFEST_NAME
from ..database import EvolutionDatabase
from ..repositories import ExperienceRepository
from .experience_management import ExperienceManagementService


class EvolutionOperationsService:
    """Read-only health and operational metrics for the Evolution store."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.database = EvolutionDatabase(settings.evolution_db_path)
        self.experiences = ExperienceRepository(self.database)
        self.management = ExperienceManagementService(self.experiences)

    def health_report(self, *, now: str | None = None) -> dict:
        status = self.database.status()
        report: dict = {
            "ok": status["ok"],
            "database": str(self.settings.evolution_db_path),
            "schema_version": status.get("current_version"),
            "target_version": status.get("target_version"),
            "initialized": status.get("initialized", False),
            "integrity_ok": status.get("integrity_ok"),
            "journal_mode": status.get("journal_mode"),
            "sizes_bytes": self._sizes(),
            "counts": None,
            "proposal_statuses": {},
            "quality": None,
            "backups": self._backup_summary(),
            "cost": {
                "llm_usage_available": False,
                "reason": "No token/cost telemetry is recorded in the current Evolution schema.",
            },
        }
        if not status["ok"] or not status.get("initialized"):
            return report
        with self.database.connect(read_only=True) as connection:
            report["counts"] = {
                table: self._count(connection, table)
                for table in ("experiences", "evaluations", "proposals", "approvals")
            }
            report["proposal_statuses"] = {
                row["status"]: row["count"]
                for row in connection.execute(
                    "SELECT status, COUNT(*) AS count FROM proposals GROUP BY status ORDER BY status"
                ).fetchall()
            }
        assessments = [
            self.management.assess_credibility(item.experience_id, now=now)
            for item in self.management._all_experiences()
        ]
        report["quality"] = {
            "verified": sum(item.level.value == "verified" for item in assessments),
            "supported": sum(item.level.value == "supported" for item in assessments),
            "unverified": sum(item.level.value == "unverified" for item in assessments),
            "stale": sum(item.level.value == "stale" for item in assessments),
            "conflicting": sum(item.level.value == "conflicting" for item in assessments),
            "deprecated": sum(item.level.value == "deprecated" for item in assessments),
            "duplicate_groups": len(self.management.duplicate_groups()),
            "conflict_pairs": len(self.management.conflict_pairs()),
        }
        return report

    def _sizes(self) -> dict[str, int]:
        path = Path(self.settings.evolution_db_path)
        wal = path.with_name(path.name + "-wal")
        shm = path.with_name(path.name + "-shm")
        return {
            "database": path.stat().st_size if path.exists() else 0,
            "wal": wal.stat().st_size if wal.exists() else 0,
            "shm": shm.stat().st_size if shm.exists() else 0,
        }

    def _backup_summary(self) -> dict:
        root = Path(self.settings.evolution_backup_dir)
        if not root.exists():
            return {"count": 0, "latest": None, "manifest_present": False}
        backups = sorted(item for item in root.iterdir() if item.is_dir())
        latest = backups[-1] if backups else None
        manifest = latest / MANIFEST_NAME if latest else None
        return {
            "count": len(backups),
            "latest": str(latest) if latest else None,
            "manifest_present": bool(manifest and manifest.is_file()),
        }

    @staticmethod
    def _count(connection: sqlite3.Connection, table: str) -> int:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
