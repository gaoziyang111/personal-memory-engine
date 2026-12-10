from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class EvolutionMigration:
    revision: int
    name: str
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        payload = f"{self.revision}\0{self.name}\0" + "\0".join(self.statements)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


EVOLUTION_SCHEMA_VERSION = 2

EVOLUTION_MIGRATIONS = (
    EvolutionMigration(
        revision=1,
        name="evolution-metadata-baseline",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                revision INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                checksum TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """,
        ),
    ),
    EvolutionMigration(
        revision=2,
        name="evolution-mvp-data-model",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS experiences (
                experience_id TEXT PRIMARY KEY,
                task_type TEXT NOT NULL CHECK (length(trim(task_type)) > 0),
                task_summary TEXT NOT NULL CHECK (length(trim(task_summary)) > 0),
                outcome TEXT NOT NULL CHECK (outcome IN ('success', 'partial', 'failure')),
                failure_category TEXT,
                lesson TEXT NOT NULL DEFAULT '',
                metadata_json TEXT NOT NULL DEFAULT '{}'
                    CHECK (json_valid(metadata_json) AND json_type(metadata_json) = 'object'),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS evaluations (
                evaluation_id TEXT PRIMARY KEY,
                experience_id TEXT NOT NULL,
                evaluator_version TEXT NOT NULL CHECK (length(trim(evaluator_version)) > 0),
                scores_json TEXT NOT NULL
                    CHECK (json_valid(scores_json) AND json_type(scores_json) = 'object'),
                findings TEXT NOT NULL DEFAULT '',
                confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
                created_at TEXT NOT NULL,
                FOREIGN KEY (experience_id) REFERENCES experiences(experience_id)
                    ON DELETE RESTRICT ON UPDATE RESTRICT,
                UNIQUE (experience_id, evaluator_version)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS proposals (
                proposal_id TEXT PRIMARY KEY,
                evaluation_id TEXT NOT NULL,
                title TEXT NOT NULL CHECK (length(trim(title)) > 0),
                description TEXT NOT NULL,
                rationale TEXT NOT NULL,
                patch_text TEXT,
                patch_sha256 TEXT
                    CHECK (patch_sha256 IS NULL OR (
                        length(patch_sha256) = 64 AND patch_sha256 NOT GLOB '*[^0-9a-f]*'
                    )),
                affected_files_json TEXT NOT NULL DEFAULT '[]'
                    CHECK (json_valid(affected_files_json)
                        AND json_type(affected_files_json) = 'array'),
                proposal_sha256 TEXT NOT NULL
                    CHECK (length(proposal_sha256) = 64
                        AND proposal_sha256 NOT GLOB '*[^0-9a-f]*'),
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN (
                        'draft', 'pending_approval', 'approved', 'rejected', 'withdrawn'
                    )),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (evaluation_id) REFERENCES evaluations(evaluation_id)
                    ON DELETE RESTRICT ON UPDATE RESTRICT,
                UNIQUE (proposal_sha256),
                CHECK (
                    (patch_text IS NULL
                        AND patch_sha256 IS NULL
                        AND json_array_length(affected_files_json) = 0)
                    OR
                    (patch_text IS NOT NULL
                        AND length(trim(patch_text)) > 0
                        AND patch_sha256 IS NOT NULL
                        AND json_array_length(affected_files_json) > 0)
                )
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS approvals (
                approval_id TEXT PRIMARY KEY,
                proposal_id TEXT NOT NULL,
                decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
                proposal_hash TEXT NOT NULL
                    CHECK (length(proposal_hash) = 64
                        AND proposal_hash NOT GLOB '*[^0-9a-f]*'),
                patch_hash TEXT
                    CHECK (patch_hash IS NULL OR (
                        length(patch_hash) = 64 AND patch_hash NOT GLOB '*[^0-9a-f]*'
                    )),
                reviewer TEXT NOT NULL CHECK (length(trim(reviewer)) > 0),
                comment TEXT NOT NULL DEFAULT '',
                decided_at TEXT NOT NULL,
                FOREIGN KEY (proposal_id) REFERENCES proposals(proposal_id)
                    ON DELETE RESTRICT ON UPDATE RESTRICT
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_experiences_task_type ON experiences(task_type, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_experiences_outcome ON experiences(outcome, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_evaluations_experience ON evaluations(experience_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_proposals_evaluation ON proposals(evaluation_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_proposals_status ON proposals(status, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_approvals_proposal ON approvals(proposal_id, decided_at DESC)",
            """
            CREATE TRIGGER IF NOT EXISTS experiences_no_delete
            BEFORE DELETE ON experiences
            BEGIN
                SELECT RAISE(ABORT, 'experiences are immutable');
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS evaluations_no_delete
            BEFORE DELETE ON evaluations
            BEGIN
                SELECT RAISE(ABORT, 'evaluations are immutable');
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS proposals_no_delete
            BEFORE DELETE ON proposals
            BEGIN
                SELECT RAISE(ABORT, 'proposals are immutable');
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS approvals_no_delete
            BEFORE DELETE ON approvals
            BEGIN
                SELECT RAISE(ABORT, 'approvals are immutable');
            END
            """,
        ),
    ),
)
