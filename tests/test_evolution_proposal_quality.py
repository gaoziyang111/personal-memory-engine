from __future__ import annotations

from memory_engine.evolution.models import Proposal
from memory_engine.evolution.services.proposal_quality import (
    ProposalQualityService,
    ProposalQualityStatus,
)

SERVICE = ProposalQualityService()
HASH = "a" * 64


def _proposal(description: str, title: str = "Improve validation") -> Proposal:
    return Proposal(
        proposal_id="prop_quality_fixture",
        evaluation_id="eval_quality_fixture",
        title=title,
        description=description,
        rationale="Quality-control test fixture.",
        proposal_sha256=HASH,
    )


def test_specific_proposal_passes_quality_checks() -> None:
    result = SERVICE.assess(
        _proposal(
            """
Problem Description: Invalid records are accepted.
Evidence: pytest logs show 2 failures in test_records.py.
Root Cause: Validation is missing before persistence.
Proposed Improvement: Add explicit validation before persistence.
Expected Benefit: Invalid records will be rejected.
Potential Risk: A regression could reject valid records.
Validation Method: Run pytest and boundary checks.
Acceptance Criteria: All tests pass and invalid records are rejected.
Failure and Rollback Conditions: Revert the validation change if regressions appear.
"""
        )
    )
    assert result.status == ProposalQualityStatus.PASS
    assert result.hard_failures == []


def test_generic_proposal_is_rejected() -> None:
    result = SERVICE.assess(_proposal("Improve code quality.", title="Improve code quality"))
    assert result.status == ProposalQualityStatus.REJECTED


def test_missing_evidence_is_insufficient() -> None:
    result = SERVICE.assess(
        _proposal(
            """
Problem Description: Invalid records are accepted.
Root Cause: Validation is missing.
Proposed Improvement: Add validation.
Expected Benefit: Invalid records are rejected.
Potential Risk: A regression could reject valid records.
Validation Method: Run pytest.
Acceptance Criteria: Invalid records are rejected.
Failure and Rollback Conditions: Revert if tests regress.
"""
        )
    )
    assert result.status == ProposalQualityStatus.INSUFFICIENT_EVIDENCE


def test_missing_solution_is_rejected() -> None:
    result = SERVICE.assess(
        _proposal(
            """
Problem Description: Invalid records are accepted.
Evidence: pytest logs show 2 failures in test_records.py.
Root Cause: Validation is missing.
Expected Benefit: Invalid records are rejected.
Potential Risk: A regression could reject valid records.
Validation Method: Run pytest.
Acceptance Criteria: Invalid records are rejected.
Failure and Rollback Conditions: Revert if tests regress.
"""
        )
    )
    assert result.status == ProposalQualityStatus.REJECTED


def test_missing_acceptance_criteria_needs_revision() -> None:
    result = SERVICE.assess(
        _proposal(
            """
Problem Description: Invalid records are accepted.
Evidence: pytest logs show 2 failures in test_records.py.
Root Cause: Validation is missing.
Proposed Improvement: Add validation.
Expected Benefit: Invalid records are rejected.
Potential Risk: A regression could reject valid records.
Validation Method: Run pytest.
Failure and Rollback Conditions: Revert if tests regress.
"""
        )
    )
    assert result.status == ProposalQualityStatus.NEEDS_REVISION


def test_high_risk_without_rollback_needs_revision() -> None:
    result = SERVICE.assess(
        _proposal(
            """
Problem Description: Invalid records are accepted.
Evidence: pytest logs show 2 failures in test_records.py.
Root Cause: Validation is missing.
Proposed Improvement: Add validation.
Expected Benefit: Invalid records are rejected.
Potential Risk: This high-risk change may affect production.
Validation Method: Run pytest.
Acceptance Criteria: Invalid records are rejected.
"""
        )
    )
    assert result.status == ProposalQualityStatus.NEEDS_REVISION


def test_mismatched_evidence_is_insufficient() -> None:
    result = SERVICE.assess(
        _proposal(
            """
Problem Description: The parser accepts invalid ports.
Evidence: An unrelated dashboard screenshot was reviewed.
Root Cause: Range validation is missing.
Proposed Improvement: Add range validation.
Expected Benefit: Invalid ports are rejected.
Potential Risk: A regression could reject valid ports.
Validation Method: Run parser tests.
Acceptance Criteria: Out-of-range ports are rejected.
Failure and Rollback Conditions: Revert if valid ports regress.
"""
        )
    )
    assert result.status == ProposalQualityStatus.INSUFFICIENT_EVIDENCE
