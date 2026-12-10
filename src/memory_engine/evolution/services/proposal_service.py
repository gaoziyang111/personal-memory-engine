from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

from ...errors import ConflictError
from ..errors import EvolutionPatchPolicyError, EvolutionProposalQualityError
from ..models import (
    CreateProposalResult,
    Proposal,
    ProposalStatus,
    ProposalUpdate,
    compute_patch_hash,
    compute_proposal_hash,
)
from ..models.common import utc_now
from ..patch_policy import validate_patch_text
from ..repositories import EvaluationRepository, ProposalRepository
from .proposal_quality import ProposalQualityResult, ProposalQualityService, ProposalQualityStatus


class ProposalService:
    """Create and manage Proposal drafts without approval or Patch application."""

    def __init__(
        self,
        evaluation_repository: EvaluationRepository,
        proposal_repository: ProposalRepository,
        project_root: Path,
    ) -> None:
        self.evaluation_repository = evaluation_repository
        self.proposal_repository = proposal_repository
        self.project_root = Path(project_root).expanduser().resolve()
        self.quality_service = ProposalQualityService()

    def create_draft(
        self,
        *,
        evaluation_id: str,
        title: str,
        description: str,
        rationale: str,
        patch_text: str | None = None,
        affected_files: list[str] | None = None,
    ) -> CreateProposalResult:
        self.evaluation_repository.get_evaluation(evaluation_id)
        patch_hash, normalized_files = self._validated_patch(patch_text, affected_files or [])
        proposal_hash = compute_proposal_hash(
            evaluation_id=evaluation_id,
            title=title,
            description=description,
            rationale=rationale,
            patch_sha256=patch_hash,
            affected_files=normalized_files,
        )
        proposal_id = _proposal_id(evaluation_id, proposal_hash)
        now = utc_now()
        proposal = Proposal(
            proposal_id=proposal_id,
            evaluation_id=evaluation_id,
            title=title,
            description=description,
            rationale=rationale,
            patch_text=patch_text,
            patch_sha256=patch_hash,
            affected_files=list(normalized_files),
            proposal_sha256=proposal_hash,
            status=ProposalStatus.DRAFT,
            created_at=now,
            updated_at=now,
        )

        with self.proposal_repository.database.transaction() as connection:
            existing = self.proposal_repository.find_proposal(proposal_id, conn=connection)
            if existing is not None:
                return CreateProposalResult(proposal=existing, created=False)
            self.proposal_repository.insert_proposal(proposal, conn=connection)
        return CreateProposalResult(proposal=proposal, created=True)

    def update_draft(
        self,
        proposal_id: str,
        update: ProposalUpdate | dict,
    ) -> Proposal:
        payload = (
            update if isinstance(update, ProposalUpdate) else ProposalUpdate.model_validate(update)
        )
        with self.proposal_repository.database.transaction() as connection:
            existing = self.proposal_repository.get_proposal(proposal_id, conn=connection)
            if existing.status != ProposalStatus.DRAFT:
                raise ConflictError(
                    "only draft proposals can be updated",
                    details={"proposal_id": proposal_id, "status": existing.status.value},
                )

            fields = payload.model_fields_set
            for field_name in ("title", "description", "rationale"):
                if field_name in fields and getattr(payload, field_name) is None:
                    raise ValueError(f"{field_name} cannot be null")
            title = payload.title if "title" in fields else existing.title
            description = payload.description if "description" in fields else existing.description
            rationale = payload.rationale if "rationale" in fields else existing.rationale
            patch_text = payload.patch_text if "patch_text" in fields else existing.patch_text
            if "affected_files" in fields:
                affected_files = payload.affected_files or []
            elif "patch_text" in fields and payload.patch_text is None:
                affected_files = []
            else:
                affected_files = existing.affected_files

            assert title is not None
            assert description is not None
            assert rationale is not None
            patch_hash, normalized_files = self._validated_patch(patch_text, affected_files)
            proposal_hash = compute_proposal_hash(
                evaluation_id=existing.evaluation_id,
                title=title,
                description=description,
                rationale=rationale,
                patch_sha256=patch_hash,
                affected_files=normalized_files,
            )
            return self.proposal_repository.update_proposal(
                proposal_id,
                fields={
                    "title": title,
                    "description": description,
                    "rationale": rationale,
                    "patch_text": patch_text,
                    "patch_sha256": patch_hash,
                    "affected_files": list(normalized_files),
                    "proposal_sha256": proposal_hash,
                    "updated_at": utc_now(),
                },
                conn=connection,
            )

    def assess_quality(self, proposal_id: str) -> ProposalQualityResult:
        return self.quality_service.assess(self.get_proposal(proposal_id))

    def submit_for_approval(self, proposal_id: str) -> Proposal:
        with self.proposal_repository.database.transaction() as connection:
            proposal = self.proposal_repository.get_proposal(proposal_id, conn=connection)
            if proposal.status != ProposalStatus.DRAFT:
                raise ConflictError(
                    "only draft proposals can be submitted for approval",
                    details={"proposal_id": proposal_id, "status": proposal.status.value},
                )
            patch_hash, normalized_files = self._validated_patch(
                proposal.patch_text,
                proposal.affected_files,
            )
            proposal_hash = compute_proposal_hash(
                evaluation_id=proposal.evaluation_id,
                title=proposal.title,
                description=proposal.description,
                rationale=proposal.rationale,
                patch_sha256=patch_hash,
                affected_files=normalized_files,
            )
            if (
                patch_hash != proposal.patch_sha256
                or proposal_hash != proposal.proposal_sha256
                or list(normalized_files) != proposal.affected_files
            ):
                raise ConflictError(
                    "proposal or patch hash verification failed before submission",
                    details={"proposal_id": proposal_id},
                )
            quality = self.quality_service.assess(proposal)
            if quality.status != ProposalQualityStatus.PASS:
                raise EvolutionProposalQualityError(
                    "proposal failed quality control",
                    details={
                        "proposal_id": proposal_id,
                        "status": quality.status.value,
                        "hard_failures": quality.hard_failures,
                        "soft_warnings": quality.soft_warnings,
                    },
                )
            return self.proposal_repository.update_proposal(
                proposal_id,
                fields={
                    "status": ProposalStatus.PENDING_APPROVAL,
                    "updated_at": utc_now(),
                },
                conn=connection,
            )

    def withdraw_proposal(self, proposal_id: str) -> Proposal:
        with self.proposal_repository.database.transaction() as connection:
            proposal = self.proposal_repository.get_proposal(proposal_id, conn=connection)
            if proposal.status not in {ProposalStatus.DRAFT, ProposalStatus.PENDING_APPROVAL}:
                raise ConflictError(
                    "proposal cannot be withdrawn from its current status",
                    details={"proposal_id": proposal_id, "status": proposal.status.value},
                )
            return self.proposal_repository.update_proposal(
                proposal_id,
                fields={
                    "status": ProposalStatus.WITHDRAWN,
                    "updated_at": utc_now(),
                },
                conn=connection,
            )

    def get_proposal(self, proposal_id: str) -> Proposal:
        return self.proposal_repository.get_proposal(proposal_id)

    def list_proposals(
        self,
        *,
        evaluation_id: str | None = None,
        status: ProposalStatus | str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Proposal]:
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        if offset < 0:
            raise ValueError("offset must be non-negative")
        from_time = _normalize_time(created_from, "created_from")
        to_time = _normalize_time(created_to, "created_to")
        if from_time and to_time and from_time > to_time:
            raise ValueError("created_from must not be after created_to")
        return self.proposal_repository.list_proposals(
            evaluation_id=evaluation_id,
            status=ProposalStatus(status) if status is not None else None,
            created_from=from_time,
            created_to=to_time,
            limit=limit,
            offset=offset,
        )

    def _validated_patch(
        self,
        patch_text: str | None,
        affected_files: list[str],
    ) -> tuple[str | None, tuple[str, ...]]:
        if patch_text is None:
            if affected_files:
                raise EvolutionPatchPolicyError("affected_files require a non-null patch_text")
            return None, ()
        normalized = validate_patch_text(patch_text, affected_files, self.project_root)
        return compute_patch_hash(patch_text, normalized), normalized


def _proposal_id(evaluation_id: str, proposal_hash: str) -> str:
    digest = hashlib.sha256(f"{evaluation_id}\0{proposal_hash}".encode()).hexdigest()[:32]
    return f"prop_{digest}"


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
