from __future__ import annotations

from memory_engine.evolution.models import Experience, ExperienceOutcome
from memory_engine.evolution.services.experience_management import (
    CredibilityLevel,
    ExperienceManagementService,
)


class FakeExperienceRepository:
    def __init__(self, items: list[Experience]) -> None:
        self.items = items

    def get_experience(self, experience_id: str) -> Experience:
        return next(item for item in self.items if item.experience_id == experience_id)

    def list_experiences(self, *, limit: int = 100, offset: int = 0, **kwargs) -> list[Experience]:
        return self.items[offset : offset + limit]


def _experience(
    experience_id: str,
    *,
    task_type: str = "coding",
    summary: str = "Implement cache timeout handling.",
    lesson: str = "Cache timeout should be handled explicitly.",
    outcome: str = "success",
    metadata: dict | None = None,
) -> Experience:
    return Experience(
        experience_id=experience_id,
        task_type=task_type,
        task_summary=summary,
        outcome=ExperienceOutcome(outcome),
        lesson=lesson,
        metadata=metadata or {},
    )


def test_credibility_distinguishes_verified_unverified_and_stale() -> None:
    repo = FakeExperienceRepository(
        [
            _experience(
                "exp_verified",
                metadata={
                    "verification_status": "verified",
                    "evidence_refs": ["pytest"],
                    "scope": "general",
                },
            ),
            _experience("exp_unverified"),
            _experience(
                "exp_stale",
                metadata={
                    "verification_status": "verified",
                    "evidence_refs": ["pytest"],
                    "last_validated_at": "2020-01-01T00:00:00Z",
                },
            ),
        ]
    )
    service = ExperienceManagementService(repo)
    assert (
        service.assess_credibility("exp_verified", now="2026-12-10T00:00:00Z").level
        == CredibilityLevel.VERIFIED
    )
    assert service.assess_credibility("exp_verified", now="2026-12-10T00:00:00Z").usable is True
    assert (
        service.assess_credibility("exp_unverified", now="2026-12-10T00:00:00Z").level
        == CredibilityLevel.UNVERIFIED
    )
    assert service.assess_credibility("exp_unverified", now="2026-12-10T00:00:00Z").usable is False
    assert (
        service.assess_credibility("exp_stale", now="2026-12-10T00:00:00Z").level
        == CredibilityLevel.STALE
    )


def test_failure_and_recovery_classes_are_visible() -> None:
    repo = FakeExperienceRepository(
        [
            _experience(
                "exp_failure",
                outcome="failure",
                metadata={"verification_status": "verified", "evidence_refs": ["pytest"]},
            ),
            _experience(
                "exp_recovery",
                metadata={
                    "initial_pytest_exit_code": 1,
                    "verification_status": "verified",
                    "evidence_refs": ["pytest"],
                },
            ),
        ]
    )
    service = ExperienceManagementService(repo)
    failure = service.assess_credibility("exp_failure")
    recovery = service.assess_credibility("exp_recovery")
    assert "failure" in {item.value for item in failure.classes}
    assert "recovery" in {item.value for item in recovery.classes}


def test_duplicate_groups_are_suggestions_only() -> None:
    repo = FakeExperienceRepository(
        [
            _experience("exp_dup_1"),
            _experience("exp_dup_2"),
            _experience(
                "exp_other",
                task_type="port",
                summary="Parse port numbers.",
                lesson="Validate port range.",
            ),
        ]
    )
    groups = ExperienceManagementService(repo).duplicate_groups()
    assert len(groups) == 1
    assert set(groups[0].experience_ids) == {"exp_dup_1", "exp_dup_2"}
    assert repo.items is not None


def test_conflicting_experiences_are_detected_without_mutation() -> None:
    repo = FakeExperienceRepository(
        [
            _experience(
                "exp_conflict_1",
                metadata={
                    "claim_key": "cache-timeout",
                    "verification_status": "verified",
                    "evidence_refs": ["pytest"],
                },
            ),
            _experience(
                "exp_conflict_2",
                outcome="failure",
                metadata={
                    "claim_key": "cache-timeout",
                    "verification_status": "verified",
                    "evidence_refs": ["pytest"],
                },
            ),
        ]
    )
    before = [(item.experience_id, item.outcome, item.metadata) for item in repo.items]
    conflicts = ExperienceManagementService(repo).conflict_pairs()
    after = [(item.experience_id, item.outcome, item.metadata) for item in repo.items]
    assert len(conflicts) == 1
    assert before == after


def test_deprecation_candidates_include_stale_and_deprecated() -> None:
    repo = FakeExperienceRepository(
        [
            _experience(
                "exp_stale",
                metadata={
                    "verification_status": "verified",
                    "evidence_refs": ["pytest"],
                    "last_validated_at": "2020-01-01T00:00:00Z",
                },
            ),
            _experience("exp_deprecated", metadata={"deprecated": True}),
            _experience(
                "exp_fresh",
                metadata={"verification_status": "verified", "evidence_refs": ["pytest"]},
            ),
        ]
    )
    candidates = ExperienceManagementService(repo).deprecation_candidates(
        now="2026-12-10T00:00:00Z"
    )
    assert {item.experience_id for item in candidates} == {"exp_stale", "exp_deprecated"}


def test_retrieval_returns_citations_and_marks_unverified_as_unusable() -> None:
    repo = FakeExperienceRepository(
        [
            _experience(
                "exp_relevant",
                lesson="Cache timeout should be handled explicitly.",
                metadata={
                    "verification_status": "verified",
                    "evidence_refs": ["pytest"],
                    "scope": "general",
                },
            ),
            _experience("exp_unverified", lesson="Cache timeout handling.", metadata={}),
            _experience(
                "exp_unrelated",
                task_type="port",
                summary="Parse port numbers.",
                lesson="Validate port range.",
            ),
        ]
    )
    results = ExperienceManagementService(repo).retrieve(
        "cache timeout", now="2026-12-10T00:00:00Z"
    )
    assert results[0].experience.experience_id == "exp_relevant"
    assert results[0].usable is True
    assert any(
        item.experience.experience_id == "exp_unverified" and item.usable is False
        for item in results
    )
    assert all(item.reason for item in results)
