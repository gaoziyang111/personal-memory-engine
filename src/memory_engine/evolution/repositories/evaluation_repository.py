from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from typing import Any

from ...errors import NotFoundError
from ..database import EvolutionDatabase
from ..models import Evaluation


class EvaluationRepository:
    """Persistence adapter for immutable Evaluation records."""

    def __init__(self, database: EvolutionDatabase) -> None:
        self.database = database

    def insert_evaluation(
        self,
        evaluation: Evaluation,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                """
                INSERT INTO evaluations(
                    evaluation_id, experience_id, evaluator_version, scores_json,
                    findings, confidence, created_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evaluation.evaluation_id,
                    evaluation.experience_id,
                    evaluation.evaluator_version,
                    json.dumps(evaluation.scores, ensure_ascii=False, sort_keys=True),
                    evaluation.findings,
                    evaluation.confidence,
                    evaluation.created_at,
                ),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def get_evaluation(
        self,
        evaluation_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> Evaluation:
        connection = conn or self.database.connect(read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM evaluations WHERE evaluation_id = ?",
                (evaluation_id,),
            ).fetchone()
        finally:
            if conn is None:
                connection.close()
        if row is None:
            raise NotFoundError(
                f"evaluation {evaluation_id!r} was not found",
                details={"evaluation_id": evaluation_id},
            )
        return _evaluation_from_row(row)

    def find_evaluation(
        self,
        evaluation_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> Evaluation | None:
        connection = conn or self.database.connect(read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM evaluations WHERE evaluation_id = ?",
                (evaluation_id,),
            ).fetchone()
        finally:
            if conn is None:
                connection.close()
        return _evaluation_from_row(row) if row is not None else None

    def list_evaluations(
        self,
        *,
        experience_id: str | None = None,
        evaluator_version: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Evaluation]:
        conditions: list[str] = []
        parameters: list[Any] = []
        if experience_id is not None:
            conditions.append("experience_id = ?")
            parameters.append(experience_id)
        if evaluator_version is not None:
            conditions.append("evaluator_version = ?")
            parameters.append(evaluator_version)
        if created_from is not None:
            conditions.append("created_at >= ?")
            parameters.append(created_from)
        if created_to is not None:
            conditions.append("created_at <= ?")
            parameters.append(created_to)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        parameters.extend([limit, offset])
        query = (
            "SELECT * FROM evaluations"
            f"{where} ORDER BY created_at DESC, evaluation_id DESC LIMIT ? OFFSET ?"
        )
        with closing(self.database.connect(read_only=True)) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [_evaluation_from_row(row) for row in rows]


def _evaluation_from_row(row: sqlite3.Row) -> Evaluation:
    return Evaluation(
        evaluation_id=row["evaluation_id"],
        experience_id=row["experience_id"],
        evaluator_version=row["evaluator_version"],
        scores=json.loads(row["scores_json"]),
        findings=row["findings"],
        confidence=float(row["confidence"]),
        created_at=row["created_at"],
    )
