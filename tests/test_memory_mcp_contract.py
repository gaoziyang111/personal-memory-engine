from __future__ import annotations

import asyncio
import json
from pathlib import Path

from memory_engine.mcp_server.server import mcp

CONTRACT_PATH = Path(__file__).parent / "contracts" / "memory_mcp_tools.json"


def _dump_tools(tools: list[object]) -> list[dict]:
    return [tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in tools]


def _load_contract() -> dict:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def test_memory_mcp_protocol_contract_matches_baseline() -> None:
    baseline = _load_contract()
    tools = asyncio.run(mcp.list_tools())
    actual_tools = _dump_tools(tools)

    assert baseline["format_version"] == 1
    assert baseline["tool_count"] == len(baseline["tools"])
    assert len(actual_tools) == baseline["tool_count"]

    expected_names = [tool["name"] for tool in baseline["tools"]]
    actual_names = [tool["name"] for tool in actual_tools]
    assert set(actual_names) == set(expected_names)
    assert len(actual_names) == len(set(actual_names))
    assert len(expected_names) == len(set(expected_names))

    actual_by_name = {tool["name"]: tool for tool in actual_tools}
    for expected_tool in baseline["tools"]:
        name = expected_tool["name"]
        assert actual_by_name[name] == expected_tool, f"MCP contract changed: {name}"


def test_memory_mcp_contract_covers_every_exposed_tool() -> None:
    baseline = _load_contract()
    tools = asyncio.run(mcp.list_tools())

    assert {tool.name for tool in tools} == {tool["name"] for tool in baseline["tools"]}
