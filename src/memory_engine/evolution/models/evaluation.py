from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .common import ensure_no_secrets, utc_now

REQUIRED_SCORE_DIMENSIONS = (
    "task_completion",
    "correctness",
    "efficiency",
    "reliability",
    "instruction_following",
)


class Evaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_id: str = Field(min_length=1, max_length=200)
    experience_id: str = Field(min_length=1, max_length=200)
    evaluator_version: str = Field(min_length=1, max_length=100)
    scores: dict[str, float] = Field(min_length=1)
    findings: str = Field(default="", max_length=20000)
    confidence: float = Field(ge=0.0, le=1.0)
    created_at: str = Field(default_factory=utc_now)

    @field_validator("findings")
    @classmethod
    def reject_secrets(cls, value: str) -> str:
        ensure_no_secrets(value)
        return value

    @model_validator(mode="after")
    def validate_scores(self) -> Evaluation:
        _validate_score_values(self.scores)
        return self


class EvaluationLLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scores: dict[str, float]
    findings: str = Field(min_length=1, max_length=20000)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("findings")
    @classmethod
    def reject_secrets(cls, value: str) -> str:
        ensure_no_secrets(value)
        return value

    @model_validator(mode="after")
    def validate_dimensions(self) -> EvaluationLLMOutput:
        _validate_score_values(self.scores)
        if set(self.scores) != set(REQUIRED_SCORE_DIMENSIONS):
            raise ValueError(
                "LLM scores must contain exactly: " + ", ".join(REQUIRED_SCORE_DIMENSIONS)
            )
        return self


class EvaluateExperienceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation: Evaluation
    created: bool
    fallback_used: bool = False
    fallback_reason: str | None = None


def _validate_score_values(scores: dict[str, float]) -> None:
    for name, score in scores.items():
        if not name.strip():
            raise ValueError("score names must be non-empty")
        if score < 0.0 or score > 1.0:
            raise ValueError("all scores must be between 0 and 1")
