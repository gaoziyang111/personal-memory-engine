from __future__ import annotations

from pathlib import Path

from memory_engine.config import Settings
from memory_engine.evolution.integration import mcp_server as server
from memory_engine.evolution.models import REQUIRED_SCORE_DIMENSIONS
from memory_engine.evolution.runtime import EvolutionRuntime


class FakeLLM:
    configured = True

    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def chat_json(self, **kwargs) -> dict:
        return self.payload


def _runtime(tmp_path: Path) -> EvolutionRuntime:
    project_root = tmp_path / "project"
    project_root.mkdir()
    runtime = EvolutionRuntime.create(
        Settings(
            data_dir=tmp_path / "memory",
            evolution_db_path=tmp_path / "evolution" / "evolution.db",
            project_root=project_root,
        )
    )
    runtime.database.migrate()
    return runtime


def test_evolution_mcp_tool_workflow_and_output_shapes(tmp_path: Path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    monkeypatch.setattr(server, "get_runtime", lambda: runtime)

    recorded = server.record_experience(
        task_type="coding",
        task_summary="MCP tool workflow fixture.",
        outcome="partial",
        lesson="Use strict schemas.",
        failure_category="verification",
        metadata={"source": "mcp-test"},
        idempotency_key="mcp-workflow-1",
    )
    assert recorded["ok"] is True
    assert recorded["created"] is True
    experience_id = recorded["experience"]["experience_id"]

    fetched = server.get_experience(experience_id)
    assert fetched["ok"] is True
    assert fetched["experience_id"] == experience_id

    listed = server.list_experiences(task_type="coding", outcome="partial")
    assert listed["ok"] is True
    assert [item["experience_id"] for item in listed["experiences"]] == [experience_id]

    evaluated = server.evaluate_experience(experience_id)
    assert evaluated["ok"] is True
    assert evaluated["fallback_used"] is False
    evaluation_id = evaluated["evaluation"]["evaluation_id"]

    runtime.evaluator.llm = FakeLLM(
        {
            "scores": {dimension: 0.8 for dimension in REQUIRED_SCORE_DIMENSIONS},
            "findings": "MCP Fake LLM evaluation.",
            "confidence": 0.8,
        }
    )
    llm_evaluated = server.evaluate_experience(experience_id, use_llm=True)
    assert llm_evaluated["ok"] is True
    assert llm_evaluated["evaluation"]["evaluator_version"] == "llm-v1"

    evaluations = server.list_evaluations(experience_id=experience_id)
    assert evaluations["ok"] is True
    assert len(evaluations["evaluations"]) == 2

    proposal = server.create_proposal(
        evaluation_id=evaluation_id,
        title="MCP proposal",
        description=QUALITY_PROPOSAL_DESCRIPTION,
        rationale=QUALITY_PROPOSAL_RATIONALE,
        submit_for_approval=True,
    )
    assert proposal["ok"] is True
    assert proposal["created"] is True
    assert proposal["submitted"] is True
    proposal_id = proposal["proposal"]["proposal_id"]
    assert proposal["proposal"]["status"] == "pending_approval"

    fetched_proposal = server.get_proposal(proposal_id)
    assert fetched_proposal["ok"] is True
    assert fetched_proposal["proposal_sha256"] == proposal["proposal"]["proposal_sha256"]

    proposals = server.list_proposals(status="pending_approval")
    assert proposals["ok"] is True
    assert [item["proposal_id"] for item in proposals["proposals"]] == [proposal_id]

    pending = server.list_pending_approvals()
    assert pending["ok"] is True
    assert [item["proposal_id"] for item in pending["proposals"]] == [proposal_id]


def test_evolution_mcp_tool_errors_and_policy_failures(tmp_path: Path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    monkeypatch.setattr(server, "get_runtime", lambda: runtime)

    invalid = server.record_experience(
        task_type="coding",
        task_summary="Invalid outcome",
        outcome="unknown",
    )
    assert invalid["ok"] is False
    assert "code" in invalid

    experience = server.record_experience(
        task_type="coding",
        task_summary="Policy error fixture.",
        outcome="partial",
        failure_category="verification",
    )
    evaluation = server.evaluate_experience(experience["experience"]["experience_id"])
    rejected = server.create_proposal(
        evaluation_id=evaluation["evaluation"]["evaluation_id"],
        title="Unsafe proposal",
        description="Unsafe patch.",
        rationale="Policy must reject.",
        patch_text="*** Begin Patch\n+new\n*** End Patch\n",
        affected_files=["../outside.py"],
    )
    assert rejected["ok"] is False
    assert rejected["code"] == "storage_error"


from evolution_test_utils import QUALITY_PROPOSAL_DESCRIPTION, QUALITY_PROPOSAL_RATIONALE
