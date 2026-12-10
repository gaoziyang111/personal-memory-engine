from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

from ...errors import ConflictError
from ..errors import EvolutionPatchPolicyError
from ..models import (
    Approval,
    ApprovalDecision,
    ApprovalResult,
    Proposal,
    ProposalStatus,
    compute_patch_hash,
    compute_proposal_hash,
)
from ..models.common import utc_now
from ..patch_policy import validate_patch_text
from ..repositories import ApprovalRepository, ProposalRepository


class ApprovalService:
    """Explicit local approval boundary with hash revalidation."""

    def __init__(
        self,
        proposal_repository: ProposalRepository,
        approval_repository: ApprovalRepository,
        project_root: Path,
    ) -> None:
        self.proposal_repository = proposal_repository
        self.approval_repository = approval_repository
        self.project_root = Path(project_root).expanduser().resolve()

    def list_pending_proposals(self, *, limit: int = 100) -> list[Proposal]:
        return self.proposal_repository.list_proposals(
            status=ProposalStatus.PENDING_APPROVAL,
            limit=limit,
        )

    def approve_proposal(
        self,
        proposal_id: str,
        *,
        user_confirmed: bool,
        expected_proposal_hash: str,
        expected_patch_hash: str | None = None,
        reviewer: str = "local-user",
        comment: str = "",
    ) -> ApprovalResult:
        return self._decide(
            proposal_id,
            decision=ApprovalDecision.APPROVED,
            user_confirmed=user_confirmed,
            expected_proposal_hash=expected_proposal_hash,
            expected_patch_hash=expected_patch_hash,
            reviewer=reviewer,
            comment=comment,
        )

    def reject_proposal(
        self,
        proposal_id: str,
        *,
        user_confirmed: bool,
        expected_proposal_hash: str,
        expected_patch_hash: str | None = None,
        reviewer: str = "local-user",
        comment: str = "",
    ) -> ApprovalResult:
        return self._decide(
            proposal_id,
            decision=ApprovalDecision.REJECTED,
            user_confirmed=user_confirmed,
            expected_proposal_hash=expected_proposal_hash,
            expected_patch_hash=expected_patch_hash,
            reviewer=reviewer,
            comment=comment,
        )

    def get_approval(self, approval_id: str) -> Approval:
        return self.approval_repository.get_approval(approval_id)

    def list_approvals(
        self,
        *,
        proposal_id: str | None = None,
        decision: ApprovalDecision | str | None = None,
        decided_from: str | None = None,
        decided_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Approval]:
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        if offset < 0:
            raise ValueError("offset must be non-negative")
        from_time = _normalize_time(decided_from, "decided_from")
        to_time = _normalize_time(decided_to, "decided_to")
        if from_time and to_time and from_time > to_time:
            raise ValueError("decided_from must not be after decided_to")
        return self.approval_repository.list_approvals(
            proposal_id=proposal_id,
            decision=ApprovalDecision(decision) if decision is not None else None,
            decided_from=from_time,
            decided_to=to_time,
            limit=limit,
            offset=offset,
        )

    def _decide(
        self,
        proposal_id: str,
        *,
        decision: ApprovalDecision,
        user_confirmed: bool,
        expected_proposal_hash: str,
        expected_patch_hash: str | None,
        reviewer: str,
        comment: str,
    ) -> ApprovalResult:
        if not user_confirmed:
            raise ConflictError("approval requires explicit user confirmation")

        with self.proposal_repository.database.transaction() as connection:
            proposal = self.proposal_repository.get_proposal(proposal_id, conn=connection)
            if proposal.status != ProposalStatus.PENDING_APPROVAL:
                raise ConflictError(
                    "proposal is not pending approval",
                    details={"proposal_id": proposal_id, "status": proposal.status.value},
                )

            current_patch_hash, normalized_files = _current_patch_hash(
                proposal,
                self.project_root,
            )
            current_proposal_hash = compute_proposal_hash(
                evaluation_id=proposal.evaluation_id,
                title=proposal.title,
                description=proposal.description,
                rationale=proposal.rationale,
                patch_sha256=current_patch_hash,
                affected_files=normalized_files,
            )
            if (
                current_proposal_hash != proposal.proposal_sha256
                or current_patch_hash != proposal.patch_sha256
                or list(normalized_files) != proposal.affected_files
                or expected_proposal_hash != current_proposal_hash
                or expected_patch_hash != current_patch_hash
            ):
                raise ConflictError(
                    "approval hashes do not match the current proposal content",
                    details={"proposal_id": proposal_id},
                )

            approval = Approval(
                approval_id=_approval_id(
                    proposal_id=proposal_id,
                    proposal_hash=current_proposal_hash,
                    patch_hash=current_patch_hash,
                    decision=decision,
                    reviewer=reviewer,
                ),
                proposal_id=proposal_id,
                decision=decision,
                proposal_hash=current_proposal_hash,
                patch_hash=current_patch_hash,
                reviewer=reviewer,
                comment=comment,
                decided_at=utc_now(),
            )
            self.approval_repository.insert_approval(approval, conn=connection)
            updated = self.proposal_repository.update_proposal(
                proposal_id,
                fields={
                    "status": decision.value,
                    "updated_at": utc_now(),
                },
                conn=connection,
            )
            return ApprovalResult(approval=approval, proposal=updated)


def _current_patch_hash(
    proposal: Proposal,
    project_root: Path,
) -> tuple[str | None, tuple[str, ...]]:
    if proposal.patch_text is None:
        if proposal.affected_files:
            raise EvolutionPatchPolicyError("affected_files require a non-null patch_text")
        return None, ()
    normalized = validate_patch_text(
        proposal.patch_text,
        proposal.affected_files,
        project_root,
    )
    return compute_patch_hash(proposal.patch_text, normalized), normalized


def _approval_id(
    *,
    proposal_id: str,
    proposal_hash: str,
    patch_hash: str | None,
    decision: ApprovalDecision,
    reviewer: str,
) -> str:
    payload = "\0".join([proposal_id, proposal_hash, patch_hash or "", decision.value, reviewer])
    return f"appr_{hashlib.sha256(payload.encode()).hexdigest()[:32]}"


def _normalize_time(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
