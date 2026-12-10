from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Any


def logical_snapshot(path: Path) -> dict[str, Any]:
    """Create a WAL-safe logical snapshot using SQLite's backup API."""

    path = Path(path).resolve()
    with tempfile.TemporaryDirectory() as directory:
        snapshot_path = Path(directory) / "snapshot.db"
        source = sqlite3.connect(path)
        destination = sqlite3.connect(snapshot_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()

        connection = sqlite3.connect(snapshot_path)
        try:
            connection.row_factory = sqlite3.Row
            schema = [
                {
                    "type": row["type"],
                    "name": row["name"],
                    "table": row["tbl_name"],
                    "sql": row["sql"],
                }
                for row in connection.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master "
                    "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
                )
            ]
            tables = [
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            rows_by_table: dict[str, list[list[Any]]] = {}
            for table in tables:
                quoted = '"' + table.replace('"', '""') + '"'
                rows = [list(row) for row in connection.execute(f"SELECT * FROM {quoted}")]
                rows.sort(
                    key=lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)
                )
                rows_by_table[table] = rows
            user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        finally:
            connection.close()
        return {
            "schema": schema,
            "tables": rows_by_table,
            "user_version": user_version,
        }


QUALITY_PROPOSAL_DESCRIPTION = """Problem Description: A validation gap exists in the fixture.
Evidence: pytest reports 2 failures in the regression fixture.
Root Cause: The validation path is incomplete.
Proposed Improvement: Add the missing validation and regression test.
Expected Benefit: Invalid inputs are rejected without changing valid behavior.
Potential Risk: The change could reject valid inputs.
Validation Method: Run pytest and independent boundary checks.
Acceptance Criteria: All tests pass and invalid inputs are rejected.
Failure and Rollback Conditions: Revert the change if valid behavior regresses."""

QUALITY_PROPOSAL_RATIONALE = "The evidence and root cause are traceable to the fixture."
