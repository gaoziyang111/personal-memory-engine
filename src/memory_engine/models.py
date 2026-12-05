from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .text import canonical_category, clean_tags


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class MemoryCategory(StrEnum):
    PROFILE = "profile"
    GOAL = "goal"
    STATE = "state"
    EPISODIC = "episodic"

    @classmethod
    def parse(cls, value: str | MemoryCategory) -> MemoryCategory:
        if isinstance(value, cls):
            return value
        return cls(canonical_category(value))

    @classmethod
    def _missing_(cls, value: object) -> MemoryCategory | None:
        if isinstance(value, str):
            try:
                return cls(canonical_category(value))
            except ValueError:
                return None
        return None


class MemoryStatus(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    DELETED = "deleted"


class CandidateStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class AssertionType(StrEnum):
    USER_FACT = "user_fact"
    USER_PREFERENCE = "user_preference"
    USER_PLAN = "user_plan"
    USER_STATE = "user_state"
    EPISODIC_EVENT = "episodic_event"
    MODEL_INFERENCE = "model_inference"


class MemoryStability(StrEnum):
    LONG_TERM = "long_term"
    CURRENT = "current"
    TRANSIENT = "transient"
    UNKNOWN = "unknown"


class Memory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_id: str
    category: MemoryCategory
    content: str
    tags: list[str] = Field(default_factory=list)
    importance: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    created_at: str
    updated_at: str
    last_accessed_at: str | None = None
    source: str
    status: MemoryStatus = MemoryStatus.ACTIVE
    version: int = 1
    subject: str | None = None
    project: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    assertion_type: AssertionType = AssertionType.USER_FACT
    stability: MemoryStability = MemoryStability.UNKNOWN
    quality_score: float = Field(default=0.5, ge=0.0, le=1.0)
    observed_at: str | None = None
    source_ref: str | None = None
    deleted_at: str | None = None


class MemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=20_000)
    category: MemoryCategory
    tags: list[str] = Field(default_factory=list)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    source: str = Field(default="codex", min_length=1, max_length=500)
    subject: str | None = Field(default=None, max_length=160)
    project: str | None = Field(default=None, max_length=160)
    metadata: dict[str, Any] = Field(default_factory=dict)
    assertion_type: AssertionType = AssertionType.USER_FACT
    stability: MemoryStability = MemoryStability.UNKNOWN
    quality_score: float = Field(default=0.5, ge=0.0, le=1.0)
    observed_at: str | None = None
    source_ref: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=200)

    @field_validator("category", mode="before")
    @classmethod
    def parse_category(cls, value: Any) -> Any:
        return MemoryCategory.parse(value) if isinstance(value, str) else value

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str]) -> list[str]:
        return clean_tags(value)


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(default=None, min_length=1, max_length=20_000)
    category: MemoryCategory | None = None
    tags: list[str] | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    subject: str | None = Field(default=None, max_length=160)
    project: str | None = Field(default=None, max_length=160)
    metadata: dict[str, Any] | None = None
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("category", mode="before")
    @classmethod
    def parse_category(cls, value: Any) -> Any:
        if isinstance(value, str):
            return MemoryCategory.parse(value)
        return value

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str] | None) -> list[str] | None:
        return clean_tags(value) if value is not None else None


class MemoryHistoryEntry(BaseModel):
    history_id: int
    memory_id: str
    operation: str
    actor: str
    reason: str | None = None
    snapshot: dict[str, Any] | None = None
    previous_snapshot: dict[str, Any] | None = None
    created_at: str


class MemoryCandidate(BaseModel):
    candidate_id: str
    category: MemoryCategory
    content: str
    tags: list[str] = Field(default_factory=list)
    importance: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    evidence_quote: str
    source: str
    subject: str | None = None
    project: str | None = None
    status: CandidateStatus = CandidateStatus.PENDING
    created_at: str
    reviewed_at: str | None = None
    accepted_memory_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    assertion_type: AssertionType = AssertionType.USER_FACT
    stability: MemoryStability = MemoryStability.UNKNOWN
    quality_score: float = Field(default=0.5, ge=0.0, le=1.0)
    observed_at: str | None = None
    source_ref: str | None = None
    uncertainty_reasons: list[str] = Field(default_factory=list)


class SearchResult(BaseModel):
    memory: Memory
    score: float
    lexical_score: float = 0.0
    semantic_score: float = 0.0
    matched_by: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    query: str
    mode: str
    fallback_reason: str | None = None
    count: int
    results: list[SearchResult]


class CreateMemoryResult(BaseModel):
    memory: Memory
    created: bool
    consolidated: bool = False
    replaced_memory_ids: list[str] = Field(default_factory=list)
    markdown_synced: bool = True
    warning: str | None = None


class ExtractionCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory
    content: str = Field(min_length=1, max_length=20_000)
    tags: list[str] = Field(default_factory=list)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    reason: str = Field(min_length=1, max_length=1000)
    evidence_quote: str = Field(min_length=1, max_length=2000)
    subject: str | None = Field(default=None, max_length=160)
    project: str | None = Field(default=None, max_length=160)
    assertion_type: AssertionType = AssertionType.USER_FACT
    stability: MemoryStability = MemoryStability.UNKNOWN
    uncertain: bool = False

    @field_validator("category", mode="before")
    @classmethod
    def parse_category(cls, value: Any) -> Any:
        return MemoryCategory.parse(value) if isinstance(value, str) else value

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str]) -> list[str]:
        return clean_tags(value)


class ExtractionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    memories: list[ExtractionCandidate] = Field(default_factory=list, max_length=20)


class ExtractionResponse(BaseModel):
    status: str
    fallback_used: bool = False
    warning: str | None = None
    candidates: list[MemoryCandidate] = Field(default_factory=list)
    discarded_count: int = 0
    discarded_reasons: list[str] = Field(default_factory=list)
