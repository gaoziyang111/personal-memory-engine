from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..patch_policy import patch_content_hash
from .common import ensure_no_secrets, utc_now, validate_sha256


class ProposalStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


def compute_patch_hash(patch_text: str | None, affected_files: Sequence[str]) -> str | None:
    if patch_text is None:
        return None
    return patch_content_hash(patch_text, affected_files)


def compute_proposal_hash(
    *,
    evaluation_id: str,
    title: str,
    description: str,
    rationale: str,
    patch_sha256: str | None,
    affected_files: Sequence[str],
) -> str:
    payload = json.dumps(
        {
            "evaluation_id": evaluation_id,
            "title": title,
            "description": description,
            "rationale": rationale,
            "patch_sha256": patch_sha256,
            "affected_files": sorted(affected_files),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal_id: str = Field(min_length=1, max_length=200)
    evaluation_id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=20000)
    rationale: str = Field(min_length=1, max_length=20000)
    patch_text: str | None = None
    patch_sha256: str | None = None
    affected_files: list[str] = Field(default_factory=list)
    proposal_sha256: str
    status: ProposalStatus = ProposalStatus.DRAFT
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)

    @field_validator("proposal_sha256", "patch_sha256")
    @classmethod
    def validate_hash(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        return validate_sha256(value, field_name=info.field_name)

    @field_validator("title", "description", "rationale", "patch_text")
    @classmethod
    def reject_secrets(cls, value: str | None) -> str | None:
        ensure_no_secrets(value)
        return value

    @model_validator(mode="after")
    def validate_patch_fields(self) -> Proposal:
        if self.patch_text is None:
            if self.patch_sha256 is not None:
                raise ValueError("patch_sha256 must be null when patch_text is null")
            if self.affected_files:
                raise ValueError("affected_files must be empty when patch_text is null")
        else:
            if not self.patch_text.strip():
                raise ValueError("patch_text must not be blank")
            if self.patch_sha256 is None:
                raise ValueError("patch_sha256 is required when patch_text is present")
            if not self.affected_files:
                raise ValueError("affected_files is required when patch_text is present")
        return self


class ProposalUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, min_length=1, max_length=20000)
    rationale: str | None = Field(default=None, min_length=1, max_length=20000)
    patch_text: str | None = None
    affected_files: list[str] | None = None

    @field_validator("title", "description", "rationale", "patch_text")
    @classmethod
    def reject_secrets(cls, value: str | None) -> str | None:
        ensure_no_secrets(value)
        return value

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> ProposalUpdate:
        if not self.model_fields_set:
            raise ValueError("at least one proposal field must be provided")
        return self


class CreateProposalResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal: Proposal
    created: bool
