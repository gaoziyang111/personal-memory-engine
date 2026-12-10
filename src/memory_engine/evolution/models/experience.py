from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .common import ensure_no_secrets, ensure_no_secrets_deep, utc_now


class ExperienceOutcome(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILURE = "failure"


class Experience(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experience_id: str = Field(min_length=1, max_length=200)
    task_type: str = Field(min_length=1, max_length=160)
    task_summary: str = Field(min_length=1, max_length=8000)
    outcome: ExperienceOutcome
    failure_category: str | None = Field(default=None, max_length=200)
    lesson: str = Field(default="", max_length=8000)
    metadata: dict = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)

    @field_validator("task_summary", "lesson", "failure_category")
    @classmethod
    def reject_secrets(cls, value: str | None) -> str | None:
        ensure_no_secrets(value)
        return value

    @model_validator(mode="after")
    def validate_consistency(self) -> Experience:
        ensure_no_secrets_deep(self.metadata)
        if self.outcome == ExperienceOutcome.SUCCESS and self.failure_category:
            raise ValueError("failure_category must be empty for successful experiences")
        return self


class ExperienceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_type: str = Field(min_length=1, max_length=160)
    task_summary: str = Field(min_length=1, max_length=8000)
    outcome: ExperienceOutcome
    failure_category: str | None = Field(default=None, max_length=200)
    lesson: str = Field(default="", max_length=8000)
    metadata: dict = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("task_summary", "lesson", "failure_category", "idempotency_key")
    @classmethod
    def reject_secrets(cls, value: str | None) -> str | None:
        ensure_no_secrets(value)
        return value

    @model_validator(mode="after")
    def validate_consistency(self) -> ExperienceCreate:
        ensure_no_secrets_deep(self.metadata)
        if self.outcome == ExperienceOutcome.SUCCESS and self.failure_category:
            raise ValueError("failure_category must be empty for successful experiences")
        return self


class ExperienceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lesson: str | None = Field(default=None, max_length=8000)
    failure_category: str | None = Field(default=None, max_length=200)
    metadata: dict | None = None

    @field_validator("lesson", "failure_category")
    @classmethod
    def reject_secrets(cls, value: str | None) -> str | None:
        ensure_no_secrets(value)
        return value

    @model_validator(mode="after")
    def reject_metadata_secrets(self) -> ExperienceUpdate:
        if self.metadata is not None:
            ensure_no_secrets_deep(self.metadata)
        if not self.model_fields_set:
            raise ValueError("at least one updatable field must be provided")
        return self


class RecordExperienceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experience: Experience
    created: bool
