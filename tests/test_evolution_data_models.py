from __future__ import annotations

from hashlib import sha256

import pytest
from pydantic import ValidationError

from memory_engine.evolution.errors import EvolutionValidationError
from memory_engine.evolution.models import (
    Approval,
    ApprovalDecision,
    Evaluation,
    Experience,
    ExperienceOutcome,
    Proposal,
    ProposalStatus,
    compute_patch_hash,
    compute_proposal_hash,
)

HASH_A = sha256(b"a").hexdigest()


def _proposal_kwargs() -> dict:
    return {
        "proposal_id": "proposal-1",
        "evaluation_id": "evaluation-1",
        "title": "Improve validation",
        "description": "Add stricter data validation.",
        "rationale": "Reduce malformed records.",
        "proposal_sha256": HASH_A,
    }


def test_core_models_accept_valid_records() -> None:
    experience = Experience(
        experience_id="experience-1",
        task_type="coding",
        task_summary="Implemented a migration.",
        outcome=ExperienceOutcome.SUCCESS,
        lesson="Use explicit transactions.",
        metadata={"source": "test"},
    )
    evaluation = Evaluation(
        evaluation_id="evaluation-1",
        experience_id=experience.experience_id,
        evaluator_version="v1",
        scores={"correctness": 0.9, "reliability": 0.8},
        findings="No critical issues.",
        confidence=0.85,
    )
    proposal = Proposal(**_proposal_kwargs(), status=ProposalStatus.DRAFT)
    approval = Approval(
        approval_id="approval-1",
        proposal_id=proposal.proposal_id,
        decision=ApprovalDecision.APPROVED,
        proposal_hash=proposal.proposal_sha256,
        patch_hash=None,
        reviewer="user",
        comment="Approved without patch.",
    )

    assert experience.outcome == "success"
    assert evaluation.scores["correctness"] == 0.9
    assert proposal.status == "draft"
    assert approval.decision == "approved"


def test_evaluation_rejects_invalid_confidence_and_scores() -> None:
    with pytest.raises(ValidationError):
        Evaluation(
            evaluation_id="evaluation-1",
            experience_id="experience-1",
            evaluator_version="v1",
            scores={"correctness": 1.2},
            confidence=0.9,
        )

    with pytest.raises(ValidationError):
        Evaluation(
            evaluation_id="evaluation-1",
            experience_id="experience-1",
            evaluator_version="v1",
            scores={"correctness": 0.8},
            confidence=1.1,
        )


def test_proposal_patch_fields_must_be_consistent() -> None:
    with pytest.raises(ValidationError):
        Proposal(
            **_proposal_kwargs(),
            patch_text="diff content",
            patch_sha256=None,
            affected_files=["src/example.py"],
        )

    with pytest.raises(ValidationError):
        Proposal(
            **_proposal_kwargs(),
            patch_text=None,
            patch_sha256=HASH_A,
            affected_files=[],
        )

    patch_hash = compute_patch_hash("diff content", ["src/example.py"])
    proposal = Proposal(
        **_proposal_kwargs(),
        patch_text="diff content",
        patch_sha256=patch_hash,
        affected_files=["src/example.py"],
    )
    assert patch_hash is not None
    assert len(patch_hash) == 64
    assert proposal.patch_sha256 == patch_hash


def test_proposal_and_patch_hashes_are_stable_and_content_bound() -> None:
    files = ["tests/example.py", "src/example.py"]
    patch = "*** Begin Patch\n+new\n*** End Patch\n"
    patch_hash = compute_patch_hash(patch, files)
    proposal_hash_a = compute_proposal_hash(
        evaluation_id="evaluation-1",
        title="Improve validation",
        description="Add stricter data validation.",
        rationale="Reduce malformed records.",
        patch_sha256=patch_hash,
        affected_files=files,
    )
    proposal_hash_b = compute_proposal_hash(
        evaluation_id="evaluation-1",
        title="Improve validation",
        description="Add stricter data validation.",
        rationale="Reduce malformed records.",
        patch_sha256=patch_hash,
        affected_files=list(reversed(files)),
    )
    proposal_hash_changed = compute_proposal_hash(
        evaluation_id="evaluation-1",
        title="Improve validation",
        description="Add stricter data validation.",
        rationale="Reduce malformed records and review.",
        patch_sha256=patch_hash,
        affected_files=files,
    )

    assert proposal_hash_a == proposal_hash_b
    assert proposal_hash_a != proposal_hash_changed
    assert compute_patch_hash(patch + "changed", files) != patch_hash


def test_models_reject_credential_like_text() -> None:
    with pytest.raises((ValidationError, EvolutionValidationError)):
        Experience(
            experience_id="experience-1",
            task_type="coding",
            task_summary="api_key=" + ("a" * 32),
            outcome="failure",
        )
