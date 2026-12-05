from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from mcp.server.fastmcp import FastMCP

from ..errors import MemoryEngineError
from ..models import MemoryCreate, MemoryStatus
from ..runtime import Runtime

logger = logging.getLogger(__name__)

INSTRUCTIONS = """
Personal Memory Engine is the user's local, persistent long-term memory.

Use it proactively but conservatively:
- At the start of a task that depends on user background, preferences, goals, projects, or prior
  decisions, call search_memories or build_memory_context with a focused query. Do not dump all memories.
- Use get_user_profile for stable background, get_project_context for project continuity, and
  get_learning_progress for learning state.
- Use save_memory only for information the user explicitly stated and that has durable value.
- Use extract_memories for conversation candidates. Extracted candidates stay pending and must not be
  treated as confirmed facts until the user confirms and accept_candidate is called with user_confirmed=true.
- Never save passwords, API keys, tokens, private keys, or transient calculations.
- Deletion is soft by default. Hard deletion requires the exact memory_id as confirmation.
"""

mcp = FastMCP("Personal Memory Engine", instructions=INSTRUCTIONS.strip())


@lru_cache(maxsize=1)
def get_runtime() -> Runtime:
    return Runtime.create()


def _call(operation: Callable[[], Any]) -> dict[str, Any]:
    try:
        value = operation()
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        if isinstance(value, dict):
            return {"ok": True, **value}
        return {"ok": True, "result": value}
    except MemoryEngineError as exc:
        return exc.to_dict()
    except Exception as exc:
        logger.exception("MCP tool failed")
        return {"ok": False, "code": "unexpected_error", "error": str(exc)}


@mcp.tool()
def search_memories(
    query: str,
    category: str | None = None,
    top_k: int = 8,
) -> dict[str, Any]:
    """Search relevant active memories using hybrid retrieval (keyword fallback when embeddings are absent)."""
    from ..models import MemoryCategory

    def run() -> dict[str, Any]:
        parsed = MemoryCategory.parse(category) if category else None
        return (
            get_runtime()
            .retriever.search(query, category=parsed, top_k=top_k)
            .model_dump(mode="json")
        )

    return _call(run)


@mcp.tool()
def get_user_profile() -> dict[str, Any]:
    """Return active profile memories such as background, capabilities, and stable preferences."""
    return _call(
        lambda: {
            "memories": [
                item.model_dump(mode="json") for item in get_runtime().manager.get_user_profile()
            ]
        }
    )


@mcp.tool()
def get_project_context(project_name: str) -> dict[str, Any]:
    """Return relevant state, goals, decisions, and episodes for a named project."""
    return _call(
        lambda: {
            "project": project_name,
            "memories": [
                item.model_dump(mode="json")
                for item in get_runtime().manager.get_project_context(project_name)
            ],
        }
    )


@mcp.tool()
def save_memory(
    content: str,
    category: str,
    tags: list[str] | None = None,
    importance: float = 0.6,
    confidence: float = 0.9,
    subject: str | None = None,
    project: str | None = None,
    assertion_type: str = "user_fact",
    stability: str = "unknown",
    quality_score: float = 0.7,
    observed_at: str | None = None,
    source_ref: str | None = None,
) -> dict[str, Any]:
    """Explicitly save durable information stated by the user. Duplicate/conflict rules run locally."""
    return _call(
        lambda: (
            get_runtime()
            .manager.create_memory(
                MemoryCreate(
                    content=content,
                    category=category,
                    tags=tags or [],
                    importance=importance,
                    confidence=confidence,
                    source="codex-mcp",
                    subject=subject,
                    project=project,
                    assertion_type=assertion_type,
                    stability=stability,
                    quality_score=quality_score,
                    observed_at=observed_at,
                    source_ref=source_ref,
                ),
                actor="codex-mcp",
            )
            .model_dump(mode="json")
        )
    )


@mcp.tool()
def update_memory(
    memory_id: str, content: str, expected_version: int | None = None
) -> dict[str, Any]:
    """Update content of an existing memory. Pass expected_version to protect against stale overwrites."""
    from ..models import MemoryUpdate

    return _call(
        lambda: (
            get_runtime()
            .manager.update_memory(
                memory_id,
                MemoryUpdate(content=content, expected_version=expected_version),
                actor="codex-mcp",
            )
            .model_dump(mode="json")
        )
    )


@mcp.tool()
def delete_memory(memory_id: str, hard: bool = False, confirmation: str = "") -> dict[str, Any]:
    """Soft-delete by default. Hard deletion requires confirmation equal to the exact memory_id."""
    return _call(
        lambda: get_runtime().manager.delete_memory(
            memory_id, hard=hard, confirmation=confirmation, actor="codex-mcp"
        )
    )


@mcp.tool()
def get_learning_progress(subject: str) -> dict[str, Any]:
    """Find current and historical learning progress for a subject."""
    return _call(
        lambda: {
            "subject": subject,
            "memories": [
                item.model_dump(mode="json")
                for item in get_runtime().manager.get_learning_progress(subject)
            ],
        }
    )


@mcp.tool()
def extract_memories(
    conversation: str,
    source_ref: str | None = None,
    observed_at: str | None = None,
) -> dict[str, Any]:
    """Extract quality-gated pending candidates; never writes directly into confirmed memory."""
    return _call(
        lambda: (
            get_runtime()
            .extractor.extract(
                conversation,
                source="codex-mcp",
                source_ref=source_ref,
                observed_at=observed_at,
            )
            .model_dump(mode="json")
        )
    )


@mcp.tool()
def review_pending_memories(limit: int = 20) -> dict[str, Any]:
    """List extracted candidates awaiting user confirmation."""
    return _call(
        lambda: {
            "candidates": [
                item.model_dump(mode="json")
                for item in get_runtime().extractor.review_pending(limit)
            ]
        }
    )


@mcp.tool()
def accept_candidate(candidate_id: str, user_confirmed: bool = False) -> dict[str, Any]:
    """Accept a pending candidate only after explicit user confirmation."""
    return _call(
        lambda: get_runtime().extractor.accept_candidate(
            candidate_id, user_confirmed=user_confirmed, actor="codex-mcp"
        )
    )


@mcp.tool()
def reject_candidate(candidate_id: str, reason: str = "rejected by user") -> dict[str, Any]:
    """Reject a pending extraction candidate while retaining an audit trail."""
    return _call(
        lambda: (
            get_runtime()
            .extractor.reject_candidate(candidate_id, reason=reason, actor="codex-mcp")
            .model_dump(mode="json")
        )
    )


@mcp.tool()
def get_memory_history(memory_id: str, limit: int = 50) -> dict[str, Any]:
    """Show immutable history snapshots for a memory."""
    return _call(
        lambda: {
            "memory_id": memory_id,
            "history": [
                entry.model_dump(mode="json")
                for entry in get_runtime().manager.get_history(memory_id, limit)
            ],
        }
    )


@mcp.tool()
def get_memory_stats() -> dict[str, Any]:
    """Return local storage, category, candidate, history, and integrity statistics."""
    return _call(lambda: get_runtime().manager.get_stats())


@mcp.tool()
def build_memory_context(
    query: str, category: str | None = None, top_k: int = 8, max_chars: int = 6000
) -> dict[str, Any]:
    """Return a bounded, ready-to-inject memory context block rather than the entire store."""
    from ..models import MemoryCategory

    return _call(
        lambda: get_runtime().context.build_context(
            query,
            category=MemoryCategory.parse(category) if category else None,
            top_k=top_k,
            max_chars=max_chars,
        )
    )


@mcp.tool()
def list_memories(
    category: str | None = None,
    status: str = "active",
    tags: list[str] | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """List memories with optional category, status, and tag filters."""
    from ..models import MemoryCategory

    return _call(
        lambda: {
            "memories": [
                item.model_dump(mode="json")
                for item in get_runtime().manager.list_memories(
                    category=MemoryCategory.parse(category) if category else None,
                    status=MemoryStatus(status),
                    tags=tags,
                    limit=limit,
                )
            ]
        }
    )


def main() -> None:
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(
        level=getattr(logging, get_runtime().settings.log_level, logging.INFO),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
