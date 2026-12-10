from __future__ import annotations

import sqlite3
from hashlib import sha256
from pathlib import Path

import pytest

from memory_engine.evolution.database import EvolutionDatabase

HASH_A = sha256(b"a").hexdigest()
HASH_B = sha256(b"b").hexdigest()


def _database(tmp_path: Path) -> EvolutionDatabase:
    database = EvolutionDatabase(tmp_path / "evolution.db")
    database.migrate()
    return database


def _insert_chain(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        "INSERT INTO experiences("
        "experience_id, task_type, task_summary, outcome, failure_category, lesson, "
        "metadata_json, created_at, updated_at"
        ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "experience-1",
            "coding",
            "Implemented migration 2.",
            "success",
            None,
            "Keep schema changes transactional.",
            '{"source":"test"}',
            "2026-12-10T00:00:00Z",
            "2026-12-10T00:00:00Z",
        ),
    )
    connection.execute(
        "INSERT INTO evaluations("
        "evaluation_id, experience_id, evaluator_version, scores_json, findings, "
        "confidence, created_at"
        ") VALUES(?, ?, ?, ?, ?, ?, ?)",
        (
            "evaluation-1",
            "experience-1",
            "v1",
            '{"correctness":0.9,"reliability":0.8}',
            "No critical findings.",
            0.9,
            "2026-12-10T00:00:01Z",
        ),
    )
    connection.execute(
        "INSERT INTO proposals("
        "proposal_id, evaluation_id, title, description, rationale, patch_text, "
        "patch_sha256, affected_files_json, proposal_sha256, status, created_at, updated_at"
        ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "proposal-1",
            "evaluation-1",
            "Improve schema review",
            "Add a review checklist.",
            "Prevent malformed migrations.",
            None,
            None,
            "[]",
            HASH_A,
            "draft",
            "2026-12-10T00:00:02Z",
            "2026-12-10T00:00:02Z",
        ),
    )
    connection.execute(
        "INSERT INTO approvals("
        "approval_id, proposal_id, decision, proposal_hash, patch_hash, reviewer, "
        "comment, decided_at"
        ") VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "approval-1",
            "proposal-1",
            "approved",
            HASH_A,
            None,
            "user",
            "Approved for test.",
            "2026-12-10T00:00:03Z",
        ),
    )
    connection.commit()


def test_revision_2_creates_tables_indexes_and_triggers(tmp_path: Path) -> None:
    database = _database(tmp_path)
    status = database.status()
    assert status["current_version"] == 2
    assert status["pending_migrations"] == []

    with sqlite3.connect(database.path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_%'"
            )
        }
        triggers = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
        }

    assert tables == {
        "schema_meta",
        "schema_migrations",
        "experiences",
        "evaluations",
        "proposals",
        "approvals",
    }
    assert indexes == {
        "idx_experiences_task_type",
        "idx_experiences_outcome",
        "idx_evaluations_experience",
        "idx_proposals_evaluation",
        "idx_proposals_status",
        "idx_approvals_proposal",
    }
    assert triggers == {
        "experiences_no_delete",
        "evaluations_no_delete",
        "proposals_no_delete",
        "approvals_no_delete",
    }


def test_valid_entity_chain_can_be_inserted(tmp_path: Path) -> None:
    database = _database(tmp_path)
    with sqlite3.connect(database.path) as connection:
        _insert_chain(connection)
        counts = {
            table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("experiences", "evaluations", "proposals", "approvals")
        }
    assert counts == {
        "experiences": 1,
        "evaluations": 1,
        "proposals": 1,
        "approvals": 1,
    }


def test_foreign_keys_and_unique_constraints_are_enforced(tmp_path: Path) -> None:
    database = _database(tmp_path)
    with sqlite3.connect(database.path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO evaluations("
                "evaluation_id, experience_id, evaluator_version, scores_json, findings, "
                "confidence, created_at"
                ") VALUES(?, ?, ?, ?, ?, ?, ?)",
                ("evaluation-missing", "missing", "v1", "{}", "", 0.5, "now"),
            )

        _insert_chain(connection)
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO evaluations("
                "evaluation_id, experience_id, evaluator_version, scores_json, findings, "
                "confidence, created_at"
                ") VALUES(?, ?, ?, ?, ?, ?, ?)",
                ("evaluation-2", "experience-1", "v1", "{}", "", 0.5, "now"),
            )


def test_check_constraints_reject_invalid_values(tmp_path: Path) -> None:
    database = _database(tmp_path)
    with sqlite3.connect(database.path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        _insert_chain(connection)

        invalid_statements = [
            (
                (
                    "INSERT INTO experiences(experience_id, task_type, task_summary, outcome, "
                    "metadata_json, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?)"
                ),
                ("bad-outcome", "coding", "summary", "unknown", "{}", "now", "now"),
            ),
            (
                (
                    "INSERT INTO experiences(experience_id, task_type, task_summary, outcome, "
                    "metadata_json, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?)"
                ),
                ("bad-json", "coding", "summary", "success", "[]", "now", "now"),
            ),
            (
                (
                    "INSERT INTO evaluations(evaluation_id, experience_id, evaluator_version, "
                    "scores_json, findings, confidence, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)"
                ),
                ("bad-confidence", "experience-1", "v2", "{}", "", 1.5, "now"),
            ),
            (
                (
                    "INSERT INTO proposals(proposal_id, evaluation_id, title, description, "
                    "rationale, affected_files_json, proposal_sha256, status, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                ),
                (
                    "bad-status",
                    "evaluation-1",
                    "title",
                    "description",
                    "rationale",
                    "[]",
                    HASH_B,
                    "applied",
                    "now",
                    "now",
                ),
            ),
            (
                (
                    "INSERT INTO proposals(proposal_id, evaluation_id, title, description, "
                    "rationale, patch_text, patch_sha256, affected_files_json, proposal_sha256, "
                    "status, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                ),
                (
                    "bad-patch",
                    "evaluation-1",
                    "title",
                    "description",
                    "rationale",
                    "diff",
                    None,
                    "[]",
                    sha256(b"c").hexdigest(),
                    "draft",
                    "now",
                    "now",
                ),
            ),
            (
                (
                    "INSERT INTO approvals(approval_id, proposal_id, decision, proposal_hash, "
                    "patch_hash, reviewer, comment, decided_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)"
                ),
                ("bad-decision", "proposal-1", "maybe", HASH_A, None, "user", "", "now"),
            ),
            (
                (
                    "INSERT INTO evaluations(evaluation_id, experience_id, evaluator_version, "
                    "scores_json, findings, confidence, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)"
                ),
                ("bad-scores-json", "experience-1", "v3", "[]", "", 0.5, "now"),
            ),
            (
                (
                    "INSERT INTO proposals(proposal_id, evaluation_id, title, description, "
                    "rationale, affected_files_json, proposal_sha256, status, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                ),
                (
                    "bad-files-json",
                    "evaluation-1",
                    "title",
                    "description",
                    "rationale",
                    "{}",
                    sha256(b"d").hexdigest(),
                    "draft",
                    "now",
                    "now",
                ),
            ),
        ]
        for statement, values in invalid_statements:
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(statement, values)


def test_proposal_hash_is_unique(tmp_path: Path) -> None:
    database = _database(tmp_path)
    with sqlite3.connect(database.path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        _insert_chain(connection)
        connection.execute(
            "INSERT INTO experiences("
            "experience_id, task_type, task_summary, outcome, metadata_json, created_at, updated_at"
            ") VALUES(?, ?, ?, ?, ?, ?, ?)",
            ("experience-2", "coding", "Second task.", "success", "{}", "now", "now"),
        )
        connection.execute(
            "INSERT INTO evaluations("
            "evaluation_id, experience_id, evaluator_version, scores_json, findings, "
            "confidence, created_at"
            ") VALUES(?, ?, ?, ?, ?, ?, ?)",
            ("evaluation-2", "experience-2", "v1", "{}", "", 0.5, "now"),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO proposals("
                "proposal_id, evaluation_id, title, description, rationale, "
                "affected_files_json, proposal_sha256, status, created_at, updated_at"
                ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "proposal-duplicate-hash",
                    "evaluation-2",
                    "Duplicate",
                    "Duplicate hash",
                    "Must fail",
                    "[]",
                    HASH_A,
                    "draft",
                    "now",
                    "now",
                ),
            )


def test_delete_history_is_blocked(tmp_path: Path) -> None:
    database = _database(tmp_path)
    with sqlite3.connect(database.path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        _insert_chain(connection)
        for statement in (
            "DELETE FROM approvals WHERE approval_id = 'approval-1'",
            "DELETE FROM proposals WHERE proposal_id = 'proposal-1'",
            "DELETE FROM evaluations WHERE evaluation_id = 'evaluation-1'",
            "DELETE FROM experiences WHERE experience_id = 'experience-1'",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(statement)


def test_revision_1_upgrades_to_revision_2_with_backup(tmp_path: Path) -> None:
    database = EvolutionDatabase(tmp_path / "evolution.db")
    first = database.migrate(target_version=1)
    assert first["to_version"] == 1
    with sqlite3.connect(database.path) as connection:
        connection.execute("INSERT INTO schema_meta(key, value) VALUES('v1_fixture', 'kept')")
        connection.commit()

    backup_dir = tmp_path / "backups" / "evolution"
    second = database.migrate(backup_dir=backup_dir)

    assert second["from_version"] == 1
    assert second["to_version"] == 2
    assert second["applied_revisions"] == [2]
    assert second["backup"] is not None
    assert Path(second["backup"]).is_file()
    assert database.status()["current_version"] == 2
    with sqlite3.connect(database.path) as connection:
        assert connection.execute(
            "SELECT value FROM schema_meta WHERE key = 'v1_fixture'"
        ).fetchone() == ("kept",)
        assert connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 2
