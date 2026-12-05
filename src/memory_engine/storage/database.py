from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..errors import StorageError


class ClosingConnection(sqlite3.Connection):
    """Commit/rollback in a with block, then close to avoid Windows file locks."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


SCHEMA_VERSION = 1

SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
    memory_id TEXT PRIMARY KEY,
    category TEXT NOT NULL CHECK (category IN ('profile', 'goal', 'state', 'episodic')),
    content TEXT NOT NULL,
    normalized_content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    importance REAL NOT NULL CHECK (importance >= 0 AND importance <= 1),
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_accessed_at TEXT,
    source TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'deleted')),
    version INTEGER NOT NULL DEFAULT 1,
    subject TEXT,
    project TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_memories_category_status
    ON memories(category, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_memories_hash
    ON memories(category, content_hash, status);
CREATE INDEX IF NOT EXISTS idx_memories_subject
    ON memories(subject, status);
CREATE INDEX IF NOT EXISTS idx_memories_project
    ON memories(project, status);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    memory_id UNINDEXED,
    content,
    tags,
    subject,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories
WHEN new.status = 'active'
BEGIN
    INSERT INTO memory_fts(memory_id, content, tags, subject)
    VALUES (new.memory_id, new.content, new.tags_json, coalesce(new.subject, ''));
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories
BEGIN
    DELETE FROM memory_fts WHERE memory_id = old.memory_id;
END;

CREATE TRIGGER IF NOT EXISTS memories_au
AFTER UPDATE OF content, tags_json, subject, status ON memories
BEGIN
    DELETE FROM memory_fts WHERE memory_id = old.memory_id;
    INSERT INTO memory_fts(memory_id, content, tags, subject)
    SELECT new.memory_id, new.content, new.tags_json, coalesce(new.subject, '')
    WHERE new.status = 'active';
END;

CREATE TABLE IF NOT EXISTS memory_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    actor TEXT NOT NULL,
    reason TEXT,
    snapshot_json TEXT,
    previous_snapshot_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_memory ON memory_history(memory_id, history_id DESC);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    memory_id TEXT,
    candidate_id TEXT,
    actor TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_memory ON audit_log(memory_id, audit_id DESC);

CREATE TABLE IF NOT EXISTS memory_candidates (
    candidate_id TEXT PRIMARY KEY,
    category TEXT NOT NULL CHECK (category IN ('profile', 'goal', 'state', 'episodic')),
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    importance REAL NOT NULL CHECK (importance >= 0 AND importance <= 1),
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    reason TEXT NOT NULL,
    evidence_quote TEXT NOT NULL,
    source TEXT NOT NULL,
    subject TEXT,
    project TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected')),
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    accepted_memory_id TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_candidates_status ON memory_candidates(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_candidates_hash ON memory_candidates(category, content_hash, status);

CREATE TABLE IF NOT EXISTS memory_embeddings (
    memory_id TEXT NOT NULL,
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    vector_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(memory_id, model),
    FOREIGN KEY(memory_id) REFERENCES memories(memory_id) ON DELETE CASCADE
);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser().resolve()

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10, factory=ClosingConnection)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        return connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        try:
            with self.connect() as connection:
                connection.executescript(SCHEMA_SQL)
                connection.execute(
                    "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(SCHEMA_VERSION),),
                )
                connection.commit()
        except sqlite3.Error as exc:
            raise StorageError(
                "Unable to initialize SQLite memory database", details={"reason": str(exc)}
            ) from exc

    def integrity_check(self) -> bool:
        try:
            with self.connect() as connection:
                row = connection.execute("PRAGMA integrity_check").fetchone()
                return bool(row and row[0] == "ok")
        except sqlite3.Error as exc:
            raise StorageError(
                "SQLite integrity check failed", details={"reason": str(exc)}
            ) from exc

    def rebuild_fts(self) -> None:
        with self.connect() as connection:
            connection.execute("DELETE FROM memory_fts")
            connection.execute(
                "INSERT INTO memory_fts(memory_id, content, tags, subject) "
                "SELECT memory_id, content, tags_json, coalesce(subject, '') "
                "FROM memories WHERE status = 'active'"
            )
            connection.commit()
