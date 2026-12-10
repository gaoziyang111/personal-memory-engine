from __future__ import annotations

import asyncio
import json
from pathlib import Path

from memory_engine.evolution.integration.mcp_server import mcp as evolution_mcp
from memory_engine.mcp_server.server import mcp as memory_mcp

CONTRACT_PATH = Path(__file__).parent / "contracts" / "evolution_mcp_tools.json"


def _dump_tools(tools) -> list[dict]:
    return [tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in tools]


def test_evolution_mcp_contract_matches_baseline() -> None:
    baseline = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    actual_tools = _dump_tools(asyncio.run(evolution_mcp.list_tools()))

    assert baseline["format_version"] == 1
    assert baseline["tool_count"] == 9
    assert len(actual_tools) == baseline["tool_count"]
    expected_names = [tool["name"] for tool in baseline["tools"]]
    actual_names = [tool["name"] for tool in actual_tools]
    assert set(actual_names) == set(expected_names)
    assert len(actual_names) == len(set(actual_names))

    actual_by_name = {tool["name"]: tool for tool in actual_tools}
    for expected_tool in baseline["tools"]:
        assert actual_by_name[expected_tool["name"]] == expected_tool


def test_evolution_server_has_no_approval_or_apply_tools() -> None:
    names = {tool.name for tool in asyncio.run(evolution_mcp.list_tools())}

    assert "approve_proposal" not in names
    assert "reject_proposal" not in names
    assert "approve_improvement_proposal" not in names
    assert "apply_proposal" not in names
    assert "apply_patch" not in names


def test_memory_and_evolution_mcp_tools_are_isolated() -> None:
    memory_names = {tool.name for tool in asyncio.run(memory_mcp.list_tools())}
    evolution_names = {tool.name for tool in asyncio.run(evolution_mcp.list_tools())}

    assert len(memory_names) == 15
    assert len(evolution_names) == 9
    assert memory_names.isdisjoint(evolution_names)


def test_evolution_mcp_entry_point_is_isolated() -> None:
    pyproject = (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")

    assert (
        'personal-memory-evolution-mcp = "memory_engine.evolution.integration.mcp_server:main"'
        in pyproject
    )
    assert 'personal-memory-mcp = "memory_engine.mcp_server.server:main"' in pyproject
