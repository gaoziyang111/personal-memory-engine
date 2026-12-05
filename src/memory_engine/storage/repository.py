from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from ..errors import NotFoundError
from ..models import (
    AssertionType,
    CandidateStatus,
    Memory,
    MemoryCandidate,
    MemoryCategory,
    MemoryHistoryEntry,
    MemoryStability,
    MemoryStatus,
    utc_now,
)
from ..text import extract_subject, normalize_text
from .database import Database


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load_json(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def _hash_content(category: MemoryCategory, content: str) -> str:
    return hashlib.sha256(f"{category.value}\0{normalize_text(content)}".encode()).hexdigest()


def _memory_from_row(row: sqlite3.Row) -> Memory:
    metadata = _load_json(row["metadata_json"], {})
    return Memory(
        memory_id=row["memory_id"],
        category=MemoryCategory(row["category"]),
        content=row["content"],
        tags=_load_json(row["tags_json"], []),
        importance=float(row["importance"]),
        confidence=float(row["confidence"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        last_accessed_at=row["last_accessed_at"],
        source=row["source"],
        status=MemoryStatus(row["status"]),
        version=int(row["version"]),
        subject=row["subject"],
        project=row["project"],
        metadata=metadata,
        assertion_type=AssertionType(metadata.get("assertion_type", "user_fact")),
        stability=MemoryStability(metadata.get("stability", "unknown")),
        quality_score=float(metadata.get("quality_score", 0.5)),
        observed_at=metadata.get("observed_at") or row["created_at"],
        source_ref=metadata.get("source_ref"),
        deleted_at=row["deleted_at"],
    )


def _candidate_from_row(row: sqlite3.Row) -> MemoryCandidate:
    metadata = _load_json(row["metadata_json"], {})
    return MemoryCandidate(
        candidate_id=row["candidate_id"],
        category=MemoryCategory(row["category"]),
        content=row["content"],
        tags=_load_json(row["tags_json"], []),
        importance=float(row["importance"]),
        confidence=float(row["confidence"]),
        reason=row["reason"],
        evidence_quote=row["evidence_quote"],
        source=row["source"],
        subject=row["subject"],
        project=row["project"],
        status=CandidateStatus(row["status"]),
        created_at=row["created_at"],
        reviewed_at=row["reviewed_at"],
        accepted_memory_id=row["accepted_memory_id"],
        metadata=metadata,
        assertion_type=AssertionType(metadata.get("assertion_type", "user_fact")),
        stability=MemoryStability(metadata.get("stability", "unknown")),
        quality_score=float(metadata.get("quality_score", 0.5)),
        observed_at=metadata.get("observed_at") or row["created_at"],
        source_ref=metadata.get("source_ref"),
        uncertainty_reasons=metadata.get("uncertainty_reasons", []),
    )


class MemoryRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def initialize(self) -> None:
        self.database.initialize()

    def transaction(self):
        return self.database.transaction()

    def connection(self):
        return self.database.connect()

    def insert_memory(
        self,
        memory: Memory,
        *,
        normalized_content: str,
        content_hash: str,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                """
                INSERT INTO memories(
                    memory_id, category, content, normalized_content, content_hash,
                    tags_json, importance, confidence, created_at, updated_at,
                    last_accessed_at, source, status, version, subject, project,
                    metadata_json, deleted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory.memory_id,
                    memory.category.value,
                    memory.content,
                    normalized_content,
                    content_hash,
                    _json(memory.tags),
                    memory.importance,
                    memory.confidence,
                    memory.created_at,
                    memory.updated_at,
                    memory.last_accessed_at,
                    memory.source,
                    memory.status.value,
                    memory.version,
                    memory.subject,
                    memory.project,
                    _json(memory.metadata),
                    memory.deleted_at,
                ),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def update_memory(
        self,
        memory: Memory,
        *,
        normalized_content: str | None = None,
        content_hash: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            values: list[Any] = [
                memory.category.value,
                memory.content,
                _json(memory.tags),
                memory.importance,
                memory.confidence,
                memory.updated_at,
                memory.last_accessed_at,
                memory.source,
                memory.status.value,
                memory.version,
                memory.subject,
                memory.project,
                _json(memory.metadata),
                memory.deleted_at,
            ]
            normalized_sql = ""
            if normalized_content is not None:
                normalized_sql = ", normalized_content = ?, content_hash = ?"
                values.extend([normalized_content, content_hash])
            values.append(memory.memory_id)
            connection.execute(
                f"""
                UPDATE memories SET
                    category = ?, content = ?, tags_json = ?, importance = ?,
                    confidence = ?, updated_at = ?, last_accessed_at = ?, source = ?,
                    status = ?, version = ?, subject = ?, project = ?, metadata_json = ?,
                    deleted_at = ?{normalized_sql}
                WHERE memory_id = ?
                """,
                values,
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def get_memory(self, memory_id: str, *, conn: sqlite3.Connection | None = None) -> Memory:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            row = connection.execute(
                "SELECT * FROM memories WHERE memory_id = ?", (memory_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"memory {memory_id!r} was not found", details={"memory_id": memory_id}
                )
            return _memory_from_row(row)
        finally:
            if owned:
                connection.close()

    def find_active_exact(
        self, category: MemoryCategory, content_hash: str, *, conn: sqlite3.Connection | None = None
    ) -> Memory | None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            row = connection.execute(
                "SELECT * FROM memories WHERE category = ? AND content_hash = ? AND status = 'active' LIMIT 1",
                (category.value, content_hash),
            ).fetchone()
            return _memory_from_row(row) if row else None
        finally:
            if owned:
                connection.close()

    def list_memories(
        self,
        *,
        category: MemoryCategory | None = None,
        status: MemoryStatus | None = MemoryStatus.ACTIVE,
        tags: list[str] | None = None,
        project: str | None = None,
        subject: str | None = None,
        limit: int = 100,
        conn: sqlite3.Connection | None = None,
    ) -> list[Memory]:
        owned = conn is None
        connection = conn or self.database.connect()
        clauses: list[str] = []
        params: list[Any] = []
        if category is not None:
            clauses.append("category = ?")
            params.append(category.value)
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)
        if project:
            clauses.append("(project = ? OR lower(project) = lower(?))")
            params.extend([project, project])
        if subject:
            clauses.append("(subject = ? OR lower(subject) = lower(?))")
            params.extend([subject, subject])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 1000)))
        try:
            rows = connection.execute(
                f"SELECT * FROM memories {where} ORDER BY importance DESC, updated_at DESC LIMIT ?",
                params,
            ).fetchall()
            memories = [_memory_from_row(row) for row in rows]
            if tags:
                wanted = {tag.lower() for tag in tags}
                memories = [
                    memory
                    for memory in memories
                    if wanted.issubset({tag.lower() for tag in memory.tags})
                ]
            return memories
        finally:
            if owned:
                connection.close()

    def mark_accessed(self, memory_ids: Iterable[str]) -> None:
        ids = list(dict.fromkeys(memory_ids))
        if not ids:
            return
        now = utc_now()
        with self.database.connect() as connection:
            connection.executemany(
                "UPDATE memories SET last_accessed_at = ? WHERE memory_id = ? AND status = 'active'",
                [(now, memory_id) for memory_id in ids],
            )
            connection.commit()

    def delete_memory_row(self, memory_id: str, *, conn: sqlite3.Connection | None = None) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute("DELETE FROM memories WHERE memory_id = ?", (memory_id,))
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def add_history(
        self,
        *,
        memory_id: str,
        operation: str,
        actor: str,
        reason: str | None = None,
        snapshot: Memory | None = None,
        previous_snapshot: Memory | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                """
                INSERT INTO memory_history(
                    memory_id, operation, actor, reason, snapshot_json,
                    previous_snapshot_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory_id,
                    operation,
                    actor,
                    reason,
                    _json(snapshot.model_dump(mode="json")) if snapshot else None,
                    _json(previous_snapshot.model_dump(mode="json")) if previous_snapshot else None,
                    utc_now(),
                ),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def get_history(self, memory_id: str, limit: int = 100) -> list[MemoryHistoryEntry]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM memory_history WHERE memory_id = ? ORDER BY history_id DESC LIMIT ?",
                (memory_id, max(1, min(limit, 500))),
            ).fetchall()
        return [
            MemoryHistoryEntry(
                history_id=row["history_id"],
                memory_id=row["memory_id"],
                operation=row["operation"],
                actor=row["actor"],
                reason=row["reason"],
                snapshot=_load_json(row["snapshot_json"], None),
                previous_snapshot=_load_json(row["previous_snapshot_json"], None),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def add_audit(
        self,
        *,
        action: str,
        actor: str,
        memory_id: str | None = None,
        candidate_id: str | None = None,
        details: dict[str, Any] | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                "INSERT INTO audit_log(action, memory_id, candidate_id, actor, details_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (action, memory_id, candidate_id, actor, _json(details or {}), utc_now()),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def add_candidate(
        self,
        candidate: MemoryCandidate,
        *,
        content_hash: str,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                """
                INSERT INTO memory_candidates(
                    candidate_id, category, content, content_hash, tags_json, importance,
                    confidence, reason, evidence_quote, source, subject, project, status,
                    created_at, reviewed_at, accepted_memory_id, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate.candidate_id,
                    candidate.category.value,
                    candidate.content,
                    content_hash,
                    _json(candidate.tags),
                    candidate.importance,
                    candidate.confidence,
                    candidate.reason,
                    candidate.evidence_quote,
                    candidate.source,
                    candidate.subject,
                    candidate.project,
                    candidate.status.value,
                    candidate.created_at,
                    candidate.reviewed_at,
                    candidate.accepted_memory_id,
                    _json(candidate.metadata),
                ),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def find_pending_candidate(
        self, category: MemoryCategory, content_hash: str
    ) -> MemoryCandidate | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM memory_candidates WHERE category = ? AND content_hash = ? AND status = 'pending' LIMIT 1",
                (category.value, content_hash),
            ).fetchone()
        return _candidate_from_row(row) if row else None

    def get_candidate(self, candidate_id: str) -> MemoryCandidate:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM memory_candidates WHERE candidate_id = ?", (candidate_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError(
                f"candidate {candidate_id!r} was not found", details={"candidate_id": candidate_id}
            )
        return _candidate_from_row(row)

    def list_candidates(
        self, *, status: CandidateStatus | None = CandidateStatus.PENDING, limit: int = 50
    ) -> list[MemoryCandidate]:
        with self.database.connect() as connection:
            if status is None:
                rows = connection.execute(
                    "SELECT * FROM memory_candidates ORDER BY created_at DESC LIMIT ?",
                    (max(1, min(limit, 500)),),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM memory_candidates WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status.value, max(1, min(limit, 500))),
                ).fetchall()
        return [_candidate_from_row(row) for row in rows]

    def set_candidate_status(
        self,
        candidate_id: str,
        status: CandidateStatus,
        *,
        accepted_memory_id: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                "UPDATE memory_candidates SET status = ?, reviewed_at = ?, accepted_memory_id = ? "
                "WHERE candidate_id = ?",
                (status.value, utc_now(), accepted_memory_id, candidate_id),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def upsert_embedding(self, memory_id: str, model: str, vector: list[float]) -> None:
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO memory_embeddings(memory_id, model, dimensions, vector_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(memory_id, model) DO UPDATE SET
                    dimensions = excluded.dimensions,
                    vector_json = excluded.vector_json,
                    updated_at = excluded.updated_at
                """,
                (memory_id, model, len(vector), _json(vector), utc_now()),
            )
            connection.commit()

    def get_embeddings(self, model: str) -> list[tuple[Memory, list[float]]]:
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT m.*, e.vector_json FROM memory_embeddings e
                JOIN memories m ON m.memory_id = e.memory_id
                WHERE e.model = ? AND m.status = 'active'
                """,
                (model,),
            ).fetchall()
        return [(_memory_from_row(row), _load_json(row["vector_json"], [])) for row in rows]

    def stats(self) -> dict[str, Any]:
        with self.database.connect() as connection:
            by_category = {
                row["category"]: int(row["count"])
                for row in connection.execute(
                    "SELECT category, count(*) AS count FROM memories WHERE status = 'active' GROUP BY category"
                )
            }
            by_status = {
                row["status"]: int(row["count"])
                for row in connection.execute(
                    "SELECT status, count(*) AS count FROM memories GROUP BY status"
                )
            }
            by_assertion_type = {
                row["assertion_type"]: int(row["count"])
                for row in connection.execute(
                    "SELECT coalesce(json_extract(metadata_json, '$.assertion_type'), 'user_fact') "
                    "AS assertion_type, count(*) AS count FROM memories "
                    "WHERE status = 'active' GROUP BY assertion_type"
                )
            }
            by_stability = {
                row["stability"]: int(row["count"])
                for row in connection.execute(
                    "SELECT coalesce(json_extract(metadata_json, '$.stability'), 'unknown') "
                    "AS stability, count(*) AS count FROM memories "
                    "WHERE status = 'active' GROUP BY stability"
                )
            }
            pending = int(
                connection.execute(
                    "SELECT count(*) FROM memory_candidates WHERE status = 'pending'"
                ).fetchone()[0]
            )
            history_count = int(
                connection.execute("SELECT count(*) FROM memory_history").fetchone()[0]
            )
        return {
            "database": str(self.database.path),
            "database_bytes": self.database.path.stat().st_size
            if self.database.path.exists()
            else 0,
            "active_total": by_status.get("active", 0),
            "by_category": by_category,
            "by_status": by_status,
            "by_assertion_type": by_assertion_type,
            "by_stability": by_stability,
            "pending_candidates": pending,
            "history_entries": history_count,
            "integrity_ok": self.database.integrity_check(),
        }

    def export_data(self) -> dict[str, Any]:
        with self.database.connect() as connection:
            memories = [
                dict(row)
                for row in connection.execute("SELECT * FROM memories ORDER BY created_at")
            ]
            history = [
                dict(row)
                for row in connection.execute("SELECT * FROM memory_history ORDER BY history_id")
            ]
            candidates = [
                dict(row)
                for row in connection.execute("SELECT * FROM memory_candidates ORDER BY created_at")
            ]
            audit = [
                dict(row) for row in connection.execute("SELECT * FROM audit_log ORDER BY audit_id")
            ]
        return {
            "exported_at": datetime.now(UTC).isoformat(),
            "schema_version": 1,
            "memories": memories,
            "history": history,
            "candidates": candidates,
            "audit": audit,
        }


def make_memory(
    *,
    content: str,
    category: MemoryCategory,
    tags: list[str],
    importance: float,
    confidence: float,
    source: str,
    subject: str | None,
    project: str | None,
    metadata: dict[str, Any],
    assertion_type: AssertionType = AssertionType.USER_FACT,
    stability: MemoryStability = MemoryStability.UNKNOWN,
    quality_score: float = 0.5,
    observed_at: str | None = None,
    source_ref: str | None = None,
) -> tuple[Memory, str, str]:
    normalized = normalize_text(content)
    digest = _hash_content(category, content)
    now = utc_now()
    enriched_metadata = {
        **metadata,
        "assertion_type": assertion_type.value,
        "stability": stability.value,
        "quality_score": quality_score,
        "observed_at": observed_at or now,
        "source_ref": source_ref,
    }
    memory = Memory(
        memory_id=f"mem_{uuid.uuid4().hex}",
        category=category,
        content=content.strip(),
        tags=tags,
        importance=importance,
        confidence=confidence,
        created_at=now,
        updated_at=now,
        last_accessed_at=None,
        source=source,
        status=MemoryStatus.ACTIVE,
        version=1,
        subject=extract_subject(subject, tags, project),
        project=project.strip()[:160] if project else None,
        metadata=enriched_metadata,
        assertion_type=assertion_type,
        stability=stability,
        quality_score=quality_score,
        observed_at=observed_at or now,
        source_ref=source_ref,
    )
    return memory, normalized, digest


def make_candidate(
    *,
    content: str,
    category: MemoryCategory,
    tags: list[str],
    importance: float,
    confidence: float,
    reason: str,
    evidence_quote: str,
    source: str,
    subject: str | None,
    project: str | None,
    metadata: dict[str, Any] | None = None,
    assertion_type: AssertionType = AssertionType.USER_FACT,
    stability: MemoryStability = MemoryStability.UNKNOWN,
    quality_score: float = 0.5,
    observed_at: str | None = None,
    source_ref: str | None = None,
    uncertainty_reasons: list[str] | None = None,
) -> tuple[MemoryCandidate, str]:
    digest = _hash_content(category, content)
    now = utc_now()
    enriched_metadata = {
        **(metadata or {}),
        "assertion_type": assertion_type.value,
        "stability": stability.value,
        "quality_score": quality_score,
        "observed_at": observed_at or now,
        "source_ref": source_ref,
        "uncertainty_reasons": uncertainty_reasons or [],
    }
    candidate = MemoryCandidate(
        candidate_id=f"cand_{uuid.uuid4().hex}",
        category=category,
        content=content.strip(),
        tags=tags,
        importance=importance,
        confidence=confidence,
        reason=reason,
        evidence_quote=evidence_quote,
        source=source,
        subject=extract_subject(subject, tags, project),
        project=project.strip()[:160] if project else None,
        status=CandidateStatus.PENDING,
        created_at=now,
        metadata=enriched_metadata,
        assertion_type=assertion_type,
        stability=stability,
        quality_score=quality_score,
        observed_at=observed_at or now,
        source_ref=source_ref,
        uncertainty_reasons=uncertainty_reasons or [],
    )
    return candidate, digest
