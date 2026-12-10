from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from memory_engine.config import Settings
from memory_engine.evolution.runtime import EvolutionRuntime


def _structured_payload(result):
    payload = getattr(result, "structuredContent", None)
    if payload is None:
        payload = getattr(result, "structured_content", None)
    if payload is not None:
        return payload
    return json.loads(result.content[0].text)


def test_evolution_mcp_stdio_closed_workflow(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    project_root = tmp_path / "project"
    project_root.mkdir()
    settings = Settings(data_dir=data_dir, project_root=project_root)
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "memory_engine.evolution.integration.mcp_server"],
        env={
            **os.environ,
            "PME_DATA_DIR": str(data_dir),
            "PME_PROJECT_ROOT": str(project_root),
            "PYTHONPATH": str(Path.cwd() / "src"),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        },
    )

    async def run() -> str:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            assert "record_experience" in names
            assert "approve_proposal" not in names
            assert "apply_patch" not in names

            recorded = await session.call_tool(
                "record_experience",
                {
                    "task_type": "coding",
                    "task_summary": "stdio workflow fixture",
                    "outcome": "partial",
                    "failure_category": "verification",
                    "idempotency_key": "stdio-workflow",
                },
            )
            assert not recorded.isError
            recorded_payload = _structured_payload(recorded)
            experience_id = recorded_payload["experience"]["experience_id"]

            evaluated = await session.call_tool(
                "evaluate_experience",
                {"experience_id": experience_id},
            )
            assert not evaluated.isError
            evaluated_payload = _structured_payload(evaluated)
            evaluation_id = evaluated_payload["evaluation"]["evaluation_id"]

            created = await session.call_tool(
                "create_proposal",
                {
                    "evaluation_id": evaluation_id,
                    "title": "stdio proposal",
                    "description": QUALITY_PROPOSAL_DESCRIPTION,
                    "rationale": QUALITY_PROPOSAL_RATIONALE,
                    "submit_for_approval": True,
                },
            )
            assert not created.isError
            created_payload = _structured_payload(created)
            proposal_id = created_payload["proposal"]["proposal_id"]

            pending = await session.call_tool("list_pending_approvals", {})
            assert not pending.isError
            pending_payload = _structured_payload(pending)
            assert [item["proposal_id"] for item in pending_payload["proposals"]] == [proposal_id]
            return proposal_id

    proposal_id = asyncio.run(run())

    approved = EvolutionRuntime.create(settings)
    assert approved.proposals.get_proposal(proposal_id).status == "pending_approval"
    assert not settings.db_path.exists()


from evolution_test_utils import QUALITY_PROPOSAL_DESCRIPTION, QUALITY_PROPOSAL_RATIONALE
