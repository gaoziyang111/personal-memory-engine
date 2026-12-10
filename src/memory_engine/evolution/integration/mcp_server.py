from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from mcp.server.fastmcp import FastMCP

from ...errors import MemoryEngineError
from ..errors import EvolutionSchemaError
from ..runtime import EvolutionRuntime

logger = logging.getLogger(__name__)

INSTRUCTIONS = """
Personal Memory Evolution is the local Self-Evolving Agent evidence and proposal service.

Agent permissions:
- record experiences;
- evaluate experiences;
- create improvement proposals;
- read experiences, evaluations, proposals and pending approvals.

Safety rules:
- Approval is not available through this MCP server.
- A Proposal cannot approve itself.
- A Patch is never applied by these tools.
- A user must review proposal hashes and use the local interactive approval CLI.
"""

mcp = FastMCP("Personal Memory Evolution", instructions=INSTRUCTIONS.strip())


@lru_cache(maxsize=1)
def get_runtime() -> EvolutionRuntime:
    return EvolutionRuntime.create()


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
        logger.exception("Evolution MCP tool failed")
        return {"ok": False, "code": "unexpected_error", "error": str(exc)}


def _ready_runtime() -> EvolutionRuntime:
    runtime = get_runtime()
    status = runtime.database.status()
    if not status["ok"] or status["current_version"] != status["target_version"]:
        raise EvolutionSchemaError(
            "Evolution database is not ready; run personal-memory evolution migrate",
            details={
                "current_version": status["current_version"],
                "target_version": status["target_version"],
                "error": status["error"],
            },
        )
    return runtime


@mcp.tool()
def record_experience(
    task_type: str,
    task_summary: str,
    outcome: str,
    lesson: str = "",
    failure_category: str | None = None,
    metadata: dict | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Record a structured task Experience without calling an LLM."""

    def run() -> dict[str, Any]:
        result = _ready_runtime().recorder.record_experience(
            task_type=task_type,
            task_summary=task_summary,
            outcome=outcome,
            lesson=lesson,
            failure_category=failure_category,
            metadata=metadata,
            idempotency_key=idempotency_key,
        )
        return result.model_dump(mode="json")

    return _call(run)


@mcp.tool()
def list_experiences(
    task_type: str | None = None,
    outcome: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """List recorded Experiences with task, outcome and time filters."""
    return _call(
        lambda: {
            "experiences": [
                item.model_dump(mode="json")
                for item in _ready_runtime().recorder.list_experiences(
                    task_type=task_type,
                    outcome=outcome,
                    created_from=created_from,
                    created_to=created_to,
                    limit=limit,
                    offset=offset,
                )
            ]
        }
    )


@mcp.tool()
def get_experience(experience_id: str) -> dict[str, Any]:
    """Return one Experience by ID."""
    return _call(
        lambda: _ready_runtime().recorder.get_experience(experience_id).model_dump(mode="json")
    )


@mcp.tool()
def evaluate_experience(experience_id: str, use_llm: bool = False) -> dict[str, Any]:
    """Evaluate an Experience using rules, optionally enhanced by a validated LLM result."""
    return _call(
        lambda: (
            _ready_runtime()
            .evaluator.evaluate_experience(experience_id, use_llm=use_llm)
            .model_dump(mode="json")
        )
    )


@mcp.tool()
def list_evaluations(
    experience_id: str | None = None,
    evaluator_version: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """List immutable Evaluation history."""
    return _call(
        lambda: {
            "evaluations": [
                item.model_dump(mode="json")
                for item in _ready_runtime().evaluator.list_evaluations(
                    experience_id=experience_id,
                    evaluator_version=evaluator_version,
                    created_from=created_from,
                    created_to=created_to,
                    limit=limit,
                    offset=offset,
                )
            ]
        }
    )


@mcp.tool()
def create_proposal(
    evaluation_id: str,
    title: str,
    description: str,
    rationale: str,
    patch_text: str | None = None,
    affected_files: list[str] | None = None,
    submit_for_approval: bool = False,
) -> dict[str, Any]:
    """Create a hash-bound Proposal; optionally submit it for human approval."""

    def run() -> dict[str, Any]:
        runtime = _ready_runtime()
        result = runtime.proposals_service.create_draft(
            evaluation_id=evaluation_id,
            title=title,
            description=description,
            rationale=rationale,
            patch_text=patch_text,
            affected_files=affected_files,
        )
        proposal = result.proposal
        submitted = False
        if submit_for_approval:
            proposal = runtime.proposals_service.submit_for_approval(proposal.proposal_id)
            submitted = True
        return {
            "proposal": proposal.model_dump(mode="json"),
            "created": result.created,
            "submitted": submitted,
        }

    return _call(run)


@mcp.tool()
def get_proposal(proposal_id: str) -> dict[str, Any]:
    """Return one Proposal including its hashes and current status."""
    return _call(
        lambda: _ready_runtime().proposals_service.get_proposal(proposal_id).model_dump(mode="json")
    )


@mcp.tool()
def list_proposals(
    evaluation_id: str | None = None,
    status: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """List Proposals with evaluation, status and time filters."""
    return _call(
        lambda: {
            "proposals": [
                item.model_dump(mode="json")
                for item in _ready_runtime().proposals_service.list_proposals(
                    evaluation_id=evaluation_id,
                    status=status,
                    created_from=created_from,
                    created_to=created_to,
                    limit=limit,
                    offset=offset,
                )
            ]
        }
    )


@mcp.tool()
def list_pending_approvals(limit: int = 100) -> dict[str, Any]:
    """List Proposals waiting for a separate user-controlled approval action."""
    return _call(
        lambda: {
            "proposals": [
                item.model_dump(mode="json")
                for item in _ready_runtime().approval_service.list_pending_proposals(limit=limit)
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
