from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from typing import Any

from ...errors import NotFoundError
from ..database import EvolutionDatabase
from ..models import Proposal, ProposalStatus

UPDATABLE_FIELDS = {
    "title",
    "description",
    "rationale",
    "patch_text",
    "patch_sha256",
    "affected_files",
    "proposal_sha256",
    "status",
    "updated_at",
}


class ProposalRepository:
    """Persistence adapter for immutable-history Proposal records."""

    def __init__(self, database: EvolutionDatabase) -> None:
        self.database = database

    def insert_proposal(
        self,
        proposal: Proposal,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                """
                INSERT INTO proposals(
                    proposal_id, evaluation_id, title, description, rationale,
                    patch_text, patch_sha256, affected_files_json, proposal_sha256,
                    status, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal.proposal_id,
                    proposal.evaluation_id,
                    proposal.title,
                    proposal.description,
                    proposal.rationale,
                    proposal.patch_text,
                    proposal.patch_sha256,
                    json.dumps(proposal.affected_files, ensure_ascii=False, sort_keys=True),
                    proposal.proposal_sha256,
                    proposal.status.value,
                    proposal.created_at,
                    proposal.updated_at,
                ),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def get_proposal(
        self,
        proposal_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> Proposal:
        connection = conn or self.database.connect(read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM proposals WHERE proposal_id = ?",
                (proposal_id,),
            ).fetchone()
        finally:
            if conn is None:
                connection.close()
        if row is None:
            raise NotFoundError(
                f"proposal {proposal_id!r} was not found",
                details={"proposal_id": proposal_id},
            )
        return _proposal_from_row(row)

    def find_proposal(
        self,
        proposal_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> Proposal | None:
        connection = conn or self.database.connect(read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM proposals WHERE proposal_id = ?",
                (proposal_id,),
            ).fetchone()
        finally:
            if conn is None:
                connection.close()
        return _proposal_from_row(row) if row is not None else None

    def list_proposals(
        self,
        *,
        evaluation_id: str | None = None,
        status: ProposalStatus | str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Proposal]:
        conditions: list[str] = []
        parameters: list[Any] = []
        if evaluation_id is not None:
            conditions.append("evaluation_id = ?")
            parameters.append(evaluation_id)
        if status is not None:
            conditions.append("status = ?")
            parameters.append(ProposalStatus(status).value)
        if created_from is not None:
            conditions.append("created_at >= ?")
            parameters.append(created_from)
        if created_to is not None:
            conditions.append("created_at <= ?")
            parameters.append(created_to)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        parameters.extend([limit, offset])
        query = (
            "SELECT * FROM proposals"
            f"{where} ORDER BY created_at DESC, proposal_id DESC LIMIT ? OFFSET ?"
        )
        with closing(self.database.connect(read_only=True)) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [_proposal_from_row(row) for row in rows]

    def update_proposal(
        self,
        proposal_id: str,
        *,
        fields: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> Proposal:
        unknown = set(fields) - UPDATABLE_FIELDS
        if unknown:
            raise ValueError(f"unsupported proposal fields: {sorted(unknown)}")
        if not fields:
            raise ValueError("no proposal fields were provided for update")

        assignments: list[str] = []
        values: list[Any] = []
        for field, value in fields.items():
            if field == "affected_files":
                assignments.append("affected_files_json = ?")
                values.append(json.dumps(value, ensure_ascii=False, sort_keys=True))
            elif field == "status":
                assignments.append("status = ?")
                values.append(ProposalStatus(value).value)
            else:
                assignments.append(f"{field} = ?")
                values.append(value)
        values.append(proposal_id)

        owned = conn is None
        connection = conn or self.database.connect()
        try:
            cursor = connection.execute(
                f"UPDATE proposals SET {', '.join(assignments)} WHERE proposal_id = ?",
                values,
            )
            if cursor.rowcount == 0:
                raise NotFoundError(
                    f"proposal {proposal_id!r} was not found",
                    details={"proposal_id": proposal_id},
                )
            if owned:
                connection.commit()
            return self.get_proposal(proposal_id, conn=connection)
        finally:
            if owned:
                connection.close()


def _proposal_from_row(row: sqlite3.Row) -> Proposal:
    return Proposal(
        proposal_id=row["proposal_id"],
        evaluation_id=row["evaluation_id"],
        title=row["title"],
        description=row["description"],
        rationale=row["rationale"],
        patch_text=row["patch_text"],
        patch_sha256=row["patch_sha256"],
        affected_files=json.loads(row["affected_files_json"]),
        proposal_sha256=row["proposal_sha256"],
        status=ProposalStatus(row["status"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
