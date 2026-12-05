from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def structured_payload(result):
    payload = getattr(result, "structuredContent", None)
    if payload is None:
        payload = getattr(result, "structured_content", None)
    if payload is not None:
        return payload
    return json.loads(result.content[0].text)


async def open_session():
    project = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=str(project / ".venv" / "Scripts" / "personal-memory-mcp.exe"),
        args=[],
        env={**os.environ, "PME_DATA_DIR": os.environ["SMOKE_DATA"]},
    )
    return params


async def main() -> None:
    params = await open_session()

    # Session 1: write through MCP, then terminate the server process.
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert len(tools.tools) >= 10
        print(f"1. MCP tools discovered: {len(tools.tools)}")
        saved = await session.call_tool(
            "save_memory",
            {
                "content": "MCP smoke test memory uses local SQLite.",
                "category": "episodic",
                "tags": ["smoke-test"],
                "importance": 0.5,
                "subject": "mcp-smoke",
            },
        )
        assert not saved.isError
        saved_payload = structured_payload(saved)
        print(f"2. Session A saved via MCP: {saved_payload['memory']['content']}")
        extracted = await session.call_tool(
            "extract_memories",
            {
                "conversation": "User: I'm currently learning Rust and completed chapter four.\nAssistant: Noted.",
                "source_ref": "conv://mcp-smoke-learning",
                "observed_at": "2026-12-04T08:00:00Z",
            },
        )
        assert not extracted.isError
        assert "pending_review" in extracted.content[0].text
        assert "conv://mcp-smoke-learning" in extracted.content[0].text
        extracted_payload = structured_payload(extracted)
        print(f"3. Session A extracted pending candidates: {len(extracted_payload['candidates'])}")

    print("4. Session A and its MCP server process exited")

    # Session 2: a fresh server process must retrieve the persisted memory.
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        found = await session.call_tool(
            "search_memories", {"query": "MCP smoke SQLite", "top_k": 3}
        )
        assert not found.isError
        assert "MCP smoke test memory" in found.content[0].text
        found_payload = structured_payload(found)
        print(f"5. New MCP session retrieved: {found_payload['results'][0]['memory']['content']}")
        stats = await session.call_tool("get_memory_stats", {})
        assert not stats.isError
        assert '"active_total": 1' in stats.content[0].text
        assert '"pending_candidates": 1' in stats.content[0].text
        stats_payload = structured_payload(stats)
        print(
            "6. Persisted state: "
            f"active_memories={stats_payload['active_total']}, "
            f"pending_candidates={stats_payload['pending_candidates']}"
        )
        print(f"MCP restart persistence passed with {len(tools.tools)} tools")


asyncio.run(main())
