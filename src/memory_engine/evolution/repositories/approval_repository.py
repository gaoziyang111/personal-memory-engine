from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

from ...errors import NotFoundError
from ..database import EvolutionDatabase
from ..models import Approval, ApprovalDecision


class ApprovalRepository:
    """Append-only persistence for human approval decisions."""

    def __init__(self, database: EvolutionDatabase) -> None:
        self.database = database

    def insert_approval(
        self,
        approval: Approval,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        owned = conn is None
        connection = conn or self.database.connect()
        try:
            connection.execute(
                """
                INSERT INTO approvals(
                    approval_id, proposal_id, decision, proposal_hash, patch_hash,
                    reviewer, comment, decided_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval.approval_id,
                    approval.proposal_id,
                    approval.decision.value,
                    approval.proposal_hash,
                    approval.patch_hash,
                    approval.reviewer,
                    approval.comment,
                    approval.decided_at,
                ),
            )
            if owned:
                connection.commit()
        finally:
            if owned:
                connection.close()

    def get_approval(
        self,
        approval_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> Approval:
        connection = conn or self.database.connect(read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM approvals WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()
        finally:
            if conn is None:
                connection.close()
        if row is None:
            raise NotFoundError(
                f"approval {approval_id!r} was not found",
                details={"approval_id": approval_id},
            )
        return _approval_from_row(row)

    def list_approvals(
        self,
        *,
        proposal_id: str | None = None,
        decision: ApprovalDecision | str | None = None,
        decided_from: str | None = None,
        decided_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Approval]:
        conditions: list[str] = []
        parameters: list[Any] = []
        if proposal_id is not None:
            conditions.append("proposal_id = ?")
            parameters.append(proposal_id)
        if decision is not None:
            conditions.append("decision = ?")
            parameters.append(ApprovalDecision(decision).value)
        if decided_from is not None:
            conditions.append("decided_at >= ?")
            parameters.append(decided_from)
        if decided_to is not None:
            conditions.append("decided_at <= ?")
            parameters.append(decided_to)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        parameters.extend([limit, offset])
        query = (
            "SELECT * FROM approvals"
            f"{where} ORDER BY decided_at DESC, approval_id DESC LIMIT ? OFFSET ?"
        )
        with closing(self.database.connect(read_only=True)) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [_approval_from_row(row) for row in rows]


def _approval_from_row(row: sqlite3.Row) -> Approval:
    return Approval(
        approval_id=row["approval_id"],
        proposal_id=row["proposal_id"],
        decision=ApprovalDecision(row["decision"]),
        proposal_hash=row["proposal_hash"],
        patch_hash=row["patch_hash"],
        reviewer=row["reviewer"],
        comment=row["comment"],
        decided_at=row["decided_at"],
    )
