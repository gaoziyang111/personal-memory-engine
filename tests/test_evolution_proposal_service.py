from __future__ import annotations

from pathlib import Path

import pytest

from memory_engine.config import Settings
from memory_engine.errors import ConflictError, NotFoundError
from memory_engine.evolution.errors import EvolutionPatchPolicyError, EvolutionProposalQualityError
from memory_engine.evolution.models import ProposalStatus, ProposalUpdate
from memory_engine.evolution.runtime import EvolutionRuntime
from memory_engine.evolution.services.proposal_quality import ProposalQualityStatus


def _setup(tmp_path: Path) -> tuple[EvolutionRuntime, str, Path]:
    project_root = tmp_path / "project"
    project_root.mkdir()
    settings = Settings(
        data_dir=tmp_path / "memory",
        evolution_db_path=tmp_path / "evolution" / "evolution.db",
        evolution_backup_dir=tmp_path / "evolution" / "backups",
        project_root=project_root,
    )
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()
    experience = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Proposal service fixture.",
        outcome="partial",
        lesson="Create a safe proposal.",
        failure_category="verification",
    )
    evaluation = runtime.evaluator.evaluate_experience(experience.experience.experience_id)
    return runtime, evaluation.evaluation.evaluation_id, project_root


QUALITY_DESCRIPTION = """
Problem Description: Malformed records are accepted.
Evidence: pytest logs show 2 failures in test_records.py.
Root Cause: Validation is missing before persistence.
Proposed Improvement: Add stricter validation before persistence.
Expected Benefit: Invalid records will be rejected.
Potential Risk: A regression could reject valid records.
Validation Method: Run pytest and independent boundary checks.
Acceptance Criteria: All tests pass and invalid records are rejected.
Failure and Rollback Conditions: Revert the validation change if regressions appear.
"""


def _create(runtime: EvolutionRuntime, evaluation_id: str, **overrides):
    values = {
        "evaluation_id": evaluation_id,
        "title": "Improve validation",
        "description": QUALITY_DESCRIPTION,
        "rationale": "The evidence and root cause are traceable to the validation failure.",
    }
    values.update(overrides)
    return runtime.proposals_service.create_draft(**values)


def test_create_draft_without_patch_is_idempotent(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    first = _create(runtime, evaluation_id)
    second = _create(runtime, evaluation_id)

    assert first.created is True
    assert second.created is False
    proposal = first.proposal
    assert proposal.status == ProposalStatus.DRAFT
    assert proposal.patch_text is None
    assert proposal.patch_sha256 is None
    assert proposal.affected_files == []
    assert len(proposal.proposal_sha256) == 64
    assert runtime.proposals_service.get_proposal(proposal.proposal_id) == proposal


def test_create_draft_with_patch_applies_policy_and_hashes(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    patch = "*** Begin Patch\n*** Update File: src/example.py\n@@\n-old\n+new\n*** End Patch\n"

    result = _create(
        runtime,
        evaluation_id,
        patch_text=patch,
        affected_files=["src/example.py"],
    )

    proposal = result.proposal
    assert proposal.patch_text == patch
    assert proposal.patch_sha256 is not None
    assert len(proposal.patch_sha256) == 64
    assert proposal.affected_files == ["src/example.py"]
    assert len(proposal.proposal_sha256) == 64


@pytest.mark.parametrize(
    ("patch", "files"),
    [
        ("*** Begin Patch\n+new\n*** End Patch\n", ["../outside.py"]),
        ("*** Begin Patch\n+new\n*** End Patch\n", ["C:\\Windows\\system.ini"]),
        ("*** Begin Patch\n+api_key=" + ("a" * 32) + "\n*** End Patch\n", ["src/example.py"]),
    ],
)
def test_patch_policy_failures_are_rejected(
    tmp_path: Path,
    patch: str,
    files: list[str],
) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)

    with pytest.raises(EvolutionPatchPolicyError):
        _create(runtime, evaluation_id, patch_text=patch, affected_files=files)


def test_affected_files_require_patch_text(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)

    with pytest.raises(EvolutionPatchPolicyError):
        _create(runtime, evaluation_id, affected_files=["src/example.py"])


def test_update_draft_recomputes_hashes_and_blocks_non_drafts(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    proposal = _create(runtime, evaluation_id).proposal
    original_proposal_hash = proposal.proposal_sha256

    updated = runtime.proposals_service.update_draft(
        proposal.proposal_id,
        ProposalUpdate(
            title="Updated proposal",
            patch_text="*** Begin Patch\n+new\n*** End Patch\n",
            affected_files=["src/example.py"],
        ),
    )

    assert updated.title == "Updated proposal"
    assert updated.patch_sha256 is not None
    assert updated.proposal_sha256 != original_proposal_hash
    assert updated.status == ProposalStatus.DRAFT

    submitted = runtime.proposals_service.submit_for_approval(proposal.proposal_id)
    assert submitted.status == ProposalStatus.PENDING_APPROVAL
    with pytest.raises(ConflictError):
        runtime.proposals_service.update_draft(
            proposal.proposal_id,
            ProposalUpdate(title="Too late"),
        )


def test_submit_and_withdraw_state_transitions(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    proposal = _create(runtime, evaluation_id).proposal

    pending = runtime.proposals_service.submit_for_approval(proposal.proposal_id)
    assert pending.status == ProposalStatus.PENDING_APPROVAL
    with pytest.raises(ConflictError):
        runtime.proposals_service.submit_for_approval(proposal.proposal_id)

    withdrawn = runtime.proposals_service.withdraw_proposal(proposal.proposal_id)
    assert withdrawn.status == ProposalStatus.WITHDRAWN
    with pytest.raises(ConflictError):
        runtime.proposals_service.withdraw_proposal(proposal.proposal_id)

    draft = _create(runtime, evaluation_id, title="Second proposal").proposal
    assert runtime.proposals_service.withdraw_proposal(draft.proposal_id).status == "withdrawn"


def test_hash_mismatch_blocks_submission(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    proposal = _create(runtime, evaluation_id).proposal
    runtime.proposals.update_proposal(
        proposal.proposal_id,
        fields={"description": "Tampered without hash update"},
    )

    with pytest.raises(ConflictError):
        runtime.proposals_service.submit_for_approval(proposal.proposal_id)


@pytest.mark.parametrize("terminal_status", [ProposalStatus.APPROVED, ProposalStatus.REJECTED])
def test_terminal_proposals_are_not_mutable(
    tmp_path: Path,
    terminal_status: ProposalStatus,
) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    proposal = _create(runtime, evaluation_id).proposal
    runtime.proposals.update_proposal(
        proposal.proposal_id,
        fields={"status": terminal_status},
    )

    with pytest.raises(ConflictError):
        runtime.proposals_service.update_draft(proposal.proposal_id, ProposalUpdate(title="No"))
    with pytest.raises(ConflictError):
        runtime.proposals_service.withdraw_proposal(proposal.proposal_id)


def test_status_queries_and_persistence(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    first = _create(runtime, evaluation_id, title="First proposal").proposal
    second = _create(runtime, evaluation_id, title="Second proposal").proposal
    runtime.proposals_service.submit_for_approval(first.proposal_id)
    runtime.proposals_service.withdraw_proposal(second.proposal_id)

    pending = runtime.proposals_service.list_proposals(status="pending_approval")
    withdrawn = runtime.proposals_service.list_proposals(status="withdrawn")
    reloaded = EvolutionRuntime.create(runtime.settings)

    assert [item.proposal_id for item in pending] == [first.proposal_id]
    assert [item.proposal_id for item in withdrawn] == [second.proposal_id]
    assert reloaded.proposals_service.get_proposal(first.proposal_id).status == "pending_approval"


def test_missing_evaluation_and_insert_rollback(tmp_path: Path, monkeypatch) -> None:
    runtime, _, _ = _setup(tmp_path)
    with pytest.raises(NotFoundError):
        _create(runtime, "missing-evaluation")

    def fail_insert(*args, **kwargs):
        raise RuntimeError("simulated proposal insert failure")

    monkeypatch.setattr(runtime.proposals, "insert_proposal", fail_insert)
    with pytest.raises(RuntimeError):
        _create(runtime, runtime.evaluations.list_evaluations()[0].evaluation_id)
    assert runtime.proposals.list_proposals() == []


def test_proposal_service_does_not_create_memory_database(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    proposal = _create(runtime, evaluation_id).proposal

    runtime.proposals_service.submit_for_approval(proposal.proposal_id)

    assert not runtime.settings.db_path.exists()


def test_submit_blocks_generic_proposal_without_approval(tmp_path: Path) -> None:
    runtime, evaluation_id, _ = _setup(tmp_path)
    proposal = _create(
        runtime,
        evaluation_id,
        title="Improve code quality",
        description="Improve code quality.",
        rationale="Make things better.",
    ).proposal

    quality = runtime.proposals_service.assess_quality(proposal.proposal_id)
    assert quality.status == ProposalQualityStatus.REJECTED

    with pytest.raises(EvolutionProposalQualityError):
        runtime.proposals_service.submit_for_approval(proposal.proposal_id)

    assert (
        runtime.proposals_service.get_proposal(proposal.proposal_id).status == ProposalStatus.DRAFT
    )
