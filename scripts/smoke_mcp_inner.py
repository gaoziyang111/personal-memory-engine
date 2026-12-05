from __future__ import annotations

import asyncio
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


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

    # Session 2: a fresh server process must retrieve the persisted memory.
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        found = await session.call_tool(
            "search_memories", {"query": "MCP smoke SQLite", "top_k": 3}
        )
        assert not found.isError
        assert "MCP smoke test memory" in found.content[0].text
        stats = await session.call_tool("get_memory_stats", {})
        assert not stats.isError
        assert '"active_total": 1' in stats.content[0].text
        assert '"pending_candidates": 1' in stats.content[0].text
        print(f"MCP restart persistence passed with {len(tools.tools)} tools")


asyncio.run(main())
