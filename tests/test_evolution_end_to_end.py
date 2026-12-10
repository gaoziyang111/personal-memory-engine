from __future__ import annotations

import builtins
import json
import sys
from pathlib import Path

from memory_engine.cli import main
from memory_engine.config import Settings
from memory_engine.evolution.integration import mcp_server
from memory_engine.evolution.models import REQUIRED_SCORE_DIMENSIONS
from memory_engine.evolution.runtime import EvolutionRuntime

QUALITY_DESCRIPTION = """Problem Description: The workflow needs a safe validation.
Evidence: pytest fixture records 1 validation requirement in tests/test_evolution_end_to_end.py.
Root Cause: The current fixture does not exercise the new validation path.
Proposed Improvement: Add one safe validation and its regression test.
Expected Benefit: The workflow becomes traceable and testable.
Potential Risk: The validation could reject an existing valid patch.
Validation Method: Run pytest and the end-to-end approval workflow.
Acceptance Criteria: All tests pass and approval is completed exactly once.
Failure and Rollback Conditions: Revert the validation if the workflow regresses.
"""


class FakeTTY:
    def isatty(self) -> bool:
        return True

    def read(self, *args, **kwargs) -> str:
        return ""

    def readline(self, *args, **kwargs) -> str:
        return ""


class FakeLLM:
    configured = True

    def chat_json(self, **kwargs) -> dict:
        return {
            "scores": {dimension: 0.8 for dimension in REQUIRED_SCORE_DIMENSIONS},
            "findings": "Fake model found no critical issue.",
            "confidence": 0.8,
        }


def test_full_evolution_workflow_with_local_human_approval(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    settings = Settings(
        data_dir=tmp_path / "data",
        project_root=project_root,
    )
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()
    runtime.evaluator.llm = FakeLLM()
    monkeypatch.setattr(mcp_server, "get_runtime", lambda: runtime)
    monkeypatch.setenv("PME_PROJECT_ROOT", str(project_root))

    recorded = mcp_server.record_experience(
        task_type="coding",
        task_summary="End-to-end workflow fixture.",
        outcome="partial",
        lesson="Require hash-bound approval.",
        failure_category="verification",
        metadata={"source": "e2e"},
        idempotency_key="e2e-experience",
    )
    assert recorded["ok"] is True
    experience_id = recorded["experience"]["experience_id"]

    evaluated = mcp_server.evaluate_experience(experience_id, use_llm=True)
    assert evaluated["ok"] is True
    assert evaluated["evaluation"]["evaluator_version"] == "llm-v1"
    evaluation_id = evaluated["evaluation"]["evaluation_id"]

    created = mcp_server.create_proposal(
        evaluation_id=evaluation_id,
        title="End-to-end proposal",
        description=QUALITY_DESCRIPTION,
        rationale="Exercise the full workflow.",
        patch_text="*** Begin Patch\n+new\n*** End Patch\n",
        affected_files=["src/example.py"],
        submit_for_approval=True,
    )
    assert created["ok"] is True
    proposal = created["proposal"]
    assert proposal["status"] == "pending_approval"

    pending = mcp_server.list_pending_approvals()
    assert [item["proposal_id"] for item in pending["proposals"]] == [proposal["proposal_id"]]

    monkeypatch.setattr(sys, "stdin", FakeTTY())
    monkeypatch.setattr(
        builtins,
        "input",
        lambda prompt: f"APPROVE {proposal['proposal_id']}",
    )
    result = main(
        [
            "--data-dir",
            str(settings.data_dir),
            "evolution",
            "approve",
            proposal["proposal_id"],
            "--proposal-hash",
            proposal["proposal_sha256"],
            "--patch-hash",
            proposal["patch_sha256"],
            "--reviewer",
            "local-user",
            "--comment",
            "Approved after end-to-end review.",
        ]
    )
    assert result == 0
    approval_output = json.loads(capsys.readouterr().out)
    assert approval_output["proposal"]["status"] == "approved"

    approved = mcp_server.get_proposal(proposal["proposal_id"])
    assert approved["ok"] is True
    assert approved["status"] == "approved"
    assert mcp_server.list_pending_approvals()["proposals"] == []

    reloaded = EvolutionRuntime.create(settings)
    approvals = reloaded.approvals.list_approvals(proposal_id=proposal["proposal_id"])
    assert len(approvals) == 1
    assert approvals[0].decision == "approved"
    assert approvals[0].proposal_hash == proposal["proposal_sha256"]
    assert approvals[0].patch_hash == proposal["patch_sha256"]
    assert not settings.db_path.exists()
