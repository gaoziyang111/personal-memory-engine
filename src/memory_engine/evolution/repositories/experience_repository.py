from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from typing import Any

from ...errors import NotFoundError
from ..database import EvolutionDatabase
from ..models import Experience, ExperienceOutcome

UPDATABLE_FIELDS = {"lesson", "failure_category", "metadata"}


class ExperienceRepository:
    """Persistence adapter for append-only Experience records."""

    def __init__(self, database: EvolutionDatabase) -> None:
        self.database = database

    def insert_experience(
        self,
        experience: Experience,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                """
                INSERT INTO experiences(
                    experience_id, task_type, task_summary, outcome, failure_category,
                    lesson, metadata_json, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    experience.experience_id,
                    experience.task_type,
                    experience.task_summary,
                    experience.outcome.value,
                    experience.failure_category,
                    experience.lesson,
                    json.dumps(experience.metadata, ensure_ascii=False, sort_keys=True),
                    experience.created_at,
                    experience.updated_at,
                ),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def get_experience(
        self,
        experience_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> Experience:
        connection = conn or self.database.connect(read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM experiences WHERE experience_id = ?",
                (experience_id,),
            ).fetchone()
        finally:
            if conn is None:
                connection.close()
        if row is None:
            raise NotFoundError(
                f"experience {experience_id!r} was not found",
                details={"experience_id": experience_id},
            )
        return _experience_from_row(row)

    def find_experience(
        self,
        experience_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> Experience | None:
        connection = conn or self.database.connect(read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM experiences WHERE experience_id = ?",
                (experience_id,),
            ).fetchone()
        finally:
            if conn is None:
                connection.close()
        return _experience_from_row(row) if row is not None else None

    def list_experiences(
        self,
        *,
        task_type: str | None = None,
        outcome: ExperienceOutcome | str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Experience]:
        conditions: list[str] = []
        parameters: list[Any] = []
        if task_type is not None:
            conditions.append("task_type = ?")
            parameters.append(task_type)
        if outcome is not None:
            parsed_outcome = ExperienceOutcome(outcome)
            conditions.append("outcome = ?")
            parameters.append(parsed_outcome.value)
        if created_from is not None:
            conditions.append("created_at >= ?")
            parameters.append(created_from)
        if created_to is not None:
            conditions.append("created_at <= ?")
            parameters.append(created_to)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        parameters.extend([limit, offset])
        query = (
            "SELECT * FROM experiences"
            f"{where} ORDER BY created_at DESC, experience_id DESC LIMIT ? OFFSET ?"
        )
        with closing(self.database.connect(read_only=True)) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [_experience_from_row(row) for row in rows]

    def update_experience(
        self,
        experience_id: str,
        *,
        fields: dict[str, Any],
        updated_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> Experience:
        unknown = set(fields) - UPDATABLE_FIELDS
        if unknown:
            raise ValueError(f"unsupported experience fields: {sorted(unknown)}")
        if not fields:
            raise ValueError("no experience fields were provided for update")

        assignments: list[str] = []
        values: list[Any] = []
        for field, value in fields.items():
            if field == "metadata":
                assignments.append("metadata_json = ?")
                values.append(json.dumps(value, ensure_ascii=False, sort_keys=True))
            else:
                assignments.append(f"{field} = ?")
                values.append(value)
        assignments.append("updated_at = ?")
        values.extend([updated_at, experience_id])

        owned = conn is None
        connection = conn or self.database.connect()
        try:
            cursor = connection.execute(
                f"UPDATE experiences SET {', '.join(assignments)} WHERE experience_id = ?",
                values,
            )
            if cursor.rowcount == 0:
                raise NotFoundError(
                    f"experience {experience_id!r} was not found",
                    details={"experience_id": experience_id},
                )
            if owned:
                connection.commit()
            return self.get_experience(experience_id, conn=connection)
        finally:
            if owned:
                connection.close()


def _experience_from_row(row: sqlite3.Row) -> Experience:
    return Experience(
        experience_id=row["experience_id"],
        task_type=row["task_type"],
        task_summary=row["task_summary"],
        outcome=ExperienceOutcome(row["outcome"]),
        failure_category=row["failure_category"],
        lesson=row["lesson"],
        metadata=json.loads(row["metadata_json"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
