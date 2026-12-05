from __future__ import annotations

import asyncio

from memory_engine.mcp_server.server import mcp


def test_mcp_server_registers_required_tools():
    async def list_names():
        tools = await mcp.list_tools()
        return {tool.name for tool in tools}

    names = asyncio.run(list_names())
    required = {
        "search_memories",
        "get_user_profile",
        "get_project_context",
        "save_memory",
        "update_memory",
        "delete_memory",
        "get_learning_progress",
        "extract_memories",
        "review_pending_memories",
        "get_memory_stats",
    }
    assert required.issubset(names)
    assert len(names) >= 15
