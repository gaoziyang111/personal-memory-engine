from __future__ import annotations

import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from ..models import Experience, ExperienceOutcome
from ..models.common import utc_now
from ..repositories import ExperienceRepository


class ExperienceClass(StrEnum):
    GENERAL = "general"
    TASK_SPECIFIC = "task_specific"
    FAILURE = "failure"
    RECOVERY = "recovery"
    VERIFIED_LESSON = "verified_lesson"
    UNVERIFIED_LESSON = "unverified_lesson"
    DEPRECATED = "deprecated"


class CredibilityLevel(StrEnum):
    VERIFIED = "verified"
    SUPPORTED = "supported"
    UNVERIFIED = "unverified"
    STALE = "stale"
    CONFLICTING = "conflicting"
    DEPRECATED = "deprecated"


class CredibilityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experience_id: str
    level: CredibilityLevel
    score: float = Field(ge=0.0, le=1.0)
    usable: bool
    classes: list[ExperienceClass]
    reasons: list[str]


class DuplicateGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experience_ids: list[str]
    similarity: float = Field(ge=0.0, le=1.0)
    reason: str


class ConflictPair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    left_id: str
    right_id: str
    reason: str


class RetrievedExperience(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experience: Experience
    relevance: float = Field(ge=0.0, le=1.0)
    usable: bool
    credibility: CredibilityLevel
    reason: str


class ExperienceManagementService:
    """Read-only classification, credibility, deduplication and retrieval helpers."""

    def __init__(
        self, experience_repository: ExperienceRepository, *, stale_after_days: int = 180
    ) -> None:
        self.experience_repository = experience_repository
        self.stale_after_days = stale_after_days

    def assess_credibility(
        self, experience_id: str, *, now: str | None = None
    ) -> CredibilityAssessment:
        return self._assess(self.experience_repository.get_experience(experience_id), now=now)

    def duplicate_groups(self, *, threshold: float = 0.82) -> list[DuplicateGroup]:
        experiences = self._all_experiences()
        groups: list[DuplicateGroup] = []
        consumed: set[str] = set()
        for index, left in enumerate(experiences):
            if left.experience_id in consumed:
                continue
            members = [left]
            best = 0.0
            for right in experiences[index + 1 :]:
                if right.experience_id in consumed:
                    continue
                similarity = self._similarity(left, right)
                exact_claim = self._claim_key(left) and self._claim_key(left) == self._claim_key(
                    right
                )
                if exact_claim or similarity >= threshold:
                    members.append(right)
                    best = max(best, similarity)
                    consumed.add(right.experience_id)
            if len(members) > 1:
                consumed.add(left.experience_id)
                groups.append(
                    DuplicateGroup(
                        experience_ids=[item.experience_id for item in members],
                        similarity=round(best, 4),
                        reason="same claim key or highly similar lesson content",
                    )
                )
        return groups

    def conflict_pairs(self) -> list[ConflictPair]:
        experiences = self._all_experiences()
        conflicts: list[ConflictPair] = []
        for index, left in enumerate(experiences):
            for right in experiences[index + 1 :]:
                same_claim = bool(
                    self._claim_key(left) and self._claim_key(left) == self._claim_key(right)
                )
                similar = self._similarity(left, right) >= 0.82
                if (same_claim or similar) and left.outcome != right.outcome:
                    conflicts.append(
                        ConflictPair(
                            left_id=left.experience_id,
                            right_id=right.experience_id,
                            reason="same or similar lesson has different reported outcomes",
                        )
                    )
        return conflicts

    def deprecation_candidates(self, *, now: str | None = None) -> list[CredibilityAssessment]:
        assessments = [self._assess(item, now=now) for item in self._all_experiences()]
        return [
            item
            for item in assessments
            if item.level
            in {CredibilityLevel.STALE, CredibilityLevel.CONFLICTING, CredibilityLevel.DEPRECATED}
        ]

    def retrieve(
        self, query: str, *, task_type: str | None = None, limit: int = 10, now: str | None = None
    ) -> list[RetrievedExperience]:
        tokens = self._tokens(query)
        results: list[RetrievedExperience] = []
        for experience in self._all_experiences():
            if task_type and experience.task_type != task_type:
                continue
            text = self._tokens(
                f"{experience.task_type} {experience.task_summary} {experience.lesson}"
            )
            overlap = len(tokens & text) / len(tokens) if tokens else 0.0
            type_match = 1.0 if task_type and experience.task_type == task_type else 0.0
            relevance = round(min(1.0, overlap * 0.8 + type_match * 0.2), 4)
            if relevance <= 0:
                continue
            assessment = self._assess(experience, now=now)
            results.append(
                RetrievedExperience(
                    experience=experience,
                    relevance=relevance,
                    usable=assessment.usable,
                    credibility=assessment.level,
                    reason="keyword overlap; " + ", ".join(assessment.reasons),
                )
            )
        results.sort(key=lambda item: (item.relevance, item.usable), reverse=True)
        return results[:limit]

    def _all_experiences(self) -> list[Experience]:
        items: list[Experience] = []
        offset = 0
        while True:
            batch = self.experience_repository.list_experiences(limit=1000, offset=offset)
            items.extend(batch)
            if len(batch) < 1000:
                return items
            offset += len(batch)

    def _assess(self, experience: Experience, *, now: str | None) -> CredibilityAssessment:
        metadata = experience.metadata
        classes = [self._classify(experience)]
        reasons: list[str] = []
        if metadata.get("deprecated") is True:
            return CredibilityAssessment(
                experience_id=experience.experience_id,
                level=CredibilityLevel.DEPRECATED,
                score=0.0,
                usable=False,
                classes=[ExperienceClass.DEPRECATED],
                reasons=["experience is explicitly deprecated"],
            )
        if self._is_stale(metadata, now=now):
            classes.append(ExperienceClass.UNVERIFIED_LESSON)
            return CredibilityAssessment(
                experience_id=experience.experience_id,
                level=CredibilityLevel.STALE,
                score=0.2,
                usable=False,
                classes=classes,
                reasons=["last validation is older than the configured window"],
            )
        if metadata.get("verification_status") == "conflicting":
            return CredibilityAssessment(
                experience_id=experience.experience_id,
                level=CredibilityLevel.CONFLICTING,
                score=0.1,
                usable=False,
                classes=classes,
                reasons=["evidence status is conflicting"],
            )
        verified = metadata.get("verification_status") == "verified" and bool(
            metadata.get("evidence_refs") or metadata.get("evidence")
        )
        supported = (
            metadata.get("verify_exit_code") == 0
            or metadata.get("pytest_exit_code") == 0
            or bool(metadata.get("evidence_refs") or metadata.get("evidence"))
        )
        if verified:
            reasons.append("explicit verification evidence is present")
            return CredibilityAssessment(
                experience_id=experience.experience_id,
                level=CredibilityLevel.VERIFIED,
                score=0.9,
                usable=True,
                classes=classes + [ExperienceClass.VERIFIED_LESSON],
                reasons=reasons,
            )
        if supported:
            reasons.append("partial objective evidence is present")
            return CredibilityAssessment(
                experience_id=experience.experience_id,
                level=CredibilityLevel.SUPPORTED,
                score=0.65,
                usable=True,
                classes=classes + [ExperienceClass.VERIFIED_LESSON],
                reasons=reasons,
            )
        reasons.append("no sufficient objective evidence is available")
        return CredibilityAssessment(
            experience_id=experience.experience_id,
            level=CredibilityLevel.UNVERIFIED,
            score=0.25,
            usable=False,
            classes=classes + [ExperienceClass.UNVERIFIED_LESSON],
            reasons=reasons,
        )

    def _classify(self, experience: Experience) -> ExperienceClass:
        if experience.outcome == ExperienceOutcome.FAILURE:
            return ExperienceClass.FAILURE
        metadata = experience.metadata
        if metadata.get("recovery") is True or metadata.get("initial_pytest_exit_code") not in (
            None,
            0,
        ):
            return ExperienceClass.RECOVERY
        scope = str(metadata.get("scope", "")).lower()
        return (
            ExperienceClass.GENERAL
            if scope in {"general", "global", "all"}
            else ExperienceClass.TASK_SPECIFIC
        )

    def _is_stale(self, metadata: dict, *, now: str | None) -> bool:
        value = metadata.get("last_validated_at")
        if not isinstance(value, str):
            return False
        try:
            validated = datetime.fromisoformat(value.replace("Z", "+00:00"))
            current = datetime.fromisoformat((now or utc_now()).replace("Z", "+00:00"))
        except ValueError:
            return True
        if validated.tzinfo is None:
            validated = validated.replace(tzinfo=UTC)
        if current.tzinfo is None:
            current = current.replace(tzinfo=UTC)
        return (current - validated).days > self.stale_after_days

    def _claim_key(self, experience: Experience) -> str:
        value = experience.metadata.get("claim_key")
        return value.strip().lower() if isinstance(value, str) else ""

    def _similarity(self, left: Experience, right: Experience) -> float:
        def text(item: Experience) -> str:
            return re.sub(
                r"\s+", " ", f"{item.task_type} {item.task_summary} {item.lesson}".lower()
            ).strip()

        return SequenceMatcher(None, text(left), text(right)).ratio()

    @staticmethod
    def _tokens(value: str) -> set[str]:
        return {token for token in re.findall(r"[a-z0-9_-]{2,}", value.lower())}
