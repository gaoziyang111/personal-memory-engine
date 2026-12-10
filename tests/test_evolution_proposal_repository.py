from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from memory_engine.evolution.database import EvolutionDatabase
from memory_engine.evolution.models import (
    Evaluation,
    Experience,
    ExperienceOutcome,
    Proposal,
    ProposalStatus,
    compute_proposal_hash,
)
from memory_engine.evolution.repositories import (
    EvaluationRepository,
    ExperienceRepository,
    ProposalRepository,
)


def _repositories(
    tmp_path: Path,
) -> tuple[ExperienceRepository, EvaluationRepository, ProposalRepository]:
    database = EvolutionDatabase(tmp_path / "evolution.db")
    database.migrate()
    return (
        ExperienceRepository(database),
        EvaluationRepository(database),
        ProposalRepository(database),
    )


def _seed_evaluation(
    experiences: ExperienceRepository,
    evaluations: EvaluationRepository,
) -> str:
    experience = Experience(
        experience_id="experience-1",
        task_type="coding",
        task_summary="Proposal repository fixture.",
        outcome=ExperienceOutcome.PARTIAL,
        failure_category="verification",
        lesson="Need a proposal.",
        created_at="2026-12-10T00:00:00Z",
        updated_at="2026-12-10T00:00:00Z",
    )
    experiences.insert_experience(experience)
    evaluation = Evaluation(
        evaluation_id="evaluation-1",
        experience_id="experience-1",
        evaluator_version="rules-v1",
        scores={"task_completion": 0.6},
        findings="Fixture.",
        confidence=0.6,
        created_at="2026-12-10T00:00:01Z",
    )
    evaluations.insert_evaluation(evaluation)
    return evaluation.evaluation_id


def _proposal(evaluation_id: str, proposal_id: str = "proposal-1") -> Proposal:
    proposal_hash = compute_proposal_hash(
        evaluation_id=evaluation_id,
        title="Improve validation",
        description="Add validation.",
        rationale="Reduce malformed data.",
        patch_sha256=None,
        affected_files=[],
    )
    return Proposal(
        proposal_id=proposal_id,
        evaluation_id=evaluation_id,
        title="Improve validation",
        description="Add validation.",
        rationale="Reduce malformed data.",
        proposal_sha256=proposal_hash,
        created_at="2026-12-10T00:00:02Z",
        updated_at="2026-12-10T00:00:02Z",
    )


def test_insert_get_list_and_persist_proposal(tmp_path: Path) -> None:
    experiences, evaluations, proposals = _repositories(tmp_path)
    evaluation_id = _seed_evaluation(experiences, evaluations)
    proposal = _proposal(evaluation_id)
    proposals.insert_proposal(proposal)

    reopened = ProposalRepository(EvolutionDatabase(tmp_path / "evolution.db"))

    assert reopened.get_proposal("proposal-1") == proposal
    assert reopened.list_proposals(evaluation_id=evaluation_id) == [proposal]
    assert reopened.list_proposals(status=ProposalStatus.DRAFT) == [proposal]


def test_update_and_foreign_key_constraints(tmp_path: Path) -> None:
    experiences, evaluations, proposals = _repositories(tmp_path)
    evaluation_id = _seed_evaluation(experiences, evaluations)
    proposal = _proposal(evaluation_id)
    proposals.insert_proposal(proposal)

    updated = proposals.update_proposal(
        proposal.proposal_id,
        fields={
            "title": "Updated title",
            "updated_at": "2026-12-10T00:00:03Z",
            "status": ProposalStatus.PENDING_APPROVAL,
        },
    )
    assert updated.title == "Updated title"
    assert updated.status == ProposalStatus.PENDING_APPROVAL

    with pytest.raises(sqlite3.IntegrityError):
        proposals.insert_proposal(_proposal("missing-evaluation", "proposal-missing"))
