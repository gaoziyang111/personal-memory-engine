from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .common import ensure_no_secrets, utc_now, validate_sha256
from .proposal import Proposal


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str = Field(min_length=1, max_length=200)
    proposal_id: str = Field(min_length=1, max_length=200)
    decision: ApprovalDecision
    proposal_hash: str
    patch_hash: str | None = None
    reviewer: str = Field(min_length=1, max_length=200)
    comment: str = Field(default="", max_length=8000)
    decided_at: str = Field(default_factory=utc_now)

    @field_validator("proposal_hash", "patch_hash")
    @classmethod
    def validate_hash(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        return validate_sha256(value, field_name=info.field_name)

    @field_validator("comment")
    @classmethod
    def reject_secrets(cls, value: str) -> str:
        ensure_no_secrets(value)
        return value


class ApprovalResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval: Approval
    proposal: Proposal
