from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from memory_engine.config import Settings
from memory_engine.evolution.models import Approval, ApprovalDecision
from memory_engine.evolution.runtime import EvolutionRuntime


def _pending_proposal(tmp_path: Path) -> tuple[EvolutionRuntime, str]:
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
    experience = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Approval repository fixture.",
        outcome="partial",
        failure_category="verification",
    )
    evaluation = runtime.evaluator.evaluate_experience(experience.experience.experience_id)
    proposal = runtime.proposals_service.create_draft(
        evaluation_id=evaluation.evaluation.evaluation_id,
        title="Approval repository proposal",
        description=QUALITY_PROPOSAL_DESCRIPTION,
        rationale=QUALITY_PROPOSAL_RATIONALE,
    ).proposal
    proposal = runtime.proposals_service.submit_for_approval(proposal.proposal_id)
    return runtime, proposal.proposal_id


def test_insert_get_list_and_persist_approval(tmp_path: Path) -> None:
    runtime, proposal_id = _pending_proposal(tmp_path)
    proposal = runtime.proposals.get_proposal(proposal_id)
    approval = Approval(
        approval_id="approval-1",
        proposal_id=proposal_id,
        decision=ApprovalDecision.REJECTED,
        proposal_hash=proposal.proposal_sha256,
        patch_hash=proposal.patch_sha256,
        reviewer="local-user",
        comment="Rejected for fixture.",
        decided_at="2026-12-10T00:00:00Z",
    )
    runtime.approvals.insert_approval(approval)

    reopened = EvolutionRuntime.create(runtime.settings)

    assert reopened.approvals.get_approval("approval-1") == approval
    assert reopened.approvals.list_approvals(proposal_id=proposal_id) == [approval]
    assert reopened.approvals.list_approvals(decision="rejected") == [approval]


def test_approval_foreign_key_and_history_are_protected(tmp_path: Path) -> None:
    runtime, proposal_id = _pending_proposal(tmp_path)
    proposal = runtime.proposals.get_proposal(proposal_id)
    with pytest.raises(sqlite3.IntegrityError):
        runtime.approvals.insert_approval(
            Approval(
                approval_id="approval-missing",
                proposal_id="missing",
                decision="approved",
                proposal_hash=proposal.proposal_sha256,
                reviewer="local-user",
            )
        )

    approval = Approval(
        approval_id="approval-1",
        proposal_id=proposal_id,
        decision="approved",
        proposal_hash=proposal.proposal_sha256,
        reviewer="local-user",
    )
    runtime.approvals.insert_approval(approval)
    assert not hasattr(runtime.approvals, "update_approval")
    assert not hasattr(runtime.approvals, "delete_approval")
    with sqlite3.connect(runtime.database.path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM approvals WHERE approval_id = 'approval-1'")


from evolution_test_utils import QUALITY_PROPOSAL_DESCRIPTION, QUALITY_PROPOSAL_RATIONALE
