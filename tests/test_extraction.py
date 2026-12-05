from __future__ import annotations

from memory_engine.extraction import ExtractionService
from memory_engine.models import CandidateStatus


class FakeLLM:
    configured = True

    def __init__(self, payload):
        self.payload = payload

    def chat_json(self, **kwargs):
        return self.payload


class BrokenLLM:
    configured = True

    def chat_json(self, **kwargs):
        raise RuntimeError("simulated outage")


def test_explicit_preference_is_extracted_as_pending_not_confirmed(runtime):
    conversation = (
        "I prefer dark mode in all developer tools. I am learning Rust and finished ownership."
    )
    payload = {
        "memories": [
            {
                "category": "profile",
                "content": "The user prefers dark mode in developer tools.",
                "tags": ["preference"],
                "importance": 0.7,
                "confidence": 0.94,
                "reason": "explicit preference",
                "evidence_quote": "I prefer dark mode in all developer tools.",
                "subject": "ui-theme",
                "project": None,
            },
            {
                "category": "state",
                "content": "The user is learning Rust and finished ownership.",
                "tags": ["learning", "rust"],
                "importance": 0.8,
                "confidence": 0.9,
                "reason": "explicit progress",
                "evidence_quote": "I am learning Rust and finished ownership.",
                "subject": "rust-learning",
                "project": None,
            },
        ]
    }
    service = ExtractionService(
        runtime.repository, runtime.settings, FakeLLM(payload), runtime.manager
    )
    result = service.extract(conversation)
    assert result.status == "pending_review"
    assert len(result.candidates) == 2
    assert all(candidate.status == CandidateStatus.PENDING for candidate in result.candidates)
    assert runtime.manager.get_stats()["active_total"] == 0
    accepted = service.accept_candidate(result.candidates[0].candidate_id, user_confirmed=True)
    assert accepted["created"] is True
    assert runtime.manager.get_stats()["active_total"] == 1


def test_fabricated_model_fact_is_blocked(runtime):
    conversation = "I prefer concise answers."
    payload = {
        "memories": [
            {
                "category": "profile",
                "content": "The user is a professional astronaut.",
                "tags": ["career"],
                "importance": 0.9,
                "confidence": 0.9,
                "reason": "fabricated",
                "evidence_quote": "I am a professional astronaut.",
                "subject": "career",
                "project": None,
            }
        ]
    }
    service = ExtractionService(
        runtime.repository, runtime.settings, FakeLLM(payload), runtime.manager
    )
    result = service.extract(conversation)
    assert result.candidates == []
    assert result.discarded_count == 1
    assert runtime.manager.get_stats()["active_total"] == 0


def test_extraction_fallback_works_when_llm_is_unavailable(runtime):
    service = ExtractionService(runtime.repository, runtime.settings, BrokenLLM(), runtime.manager)
    result = service.extract("I prefer local-first tools. I am learning Python concurrency.")
    assert result.fallback_used is True
    assert len(result.candidates) == 2
    assert {candidate.category.value for candidate in result.candidates} == {"profile", "state"}


def test_candidate_acceptance_requires_user_confirmation(runtime):
    payload = {
        "memories": [
            {
                "category": "goal",
                "content": "The user wants to build an MCP memory server.",
                "tags": ["goal"],
                "importance": 0.8,
                "confidence": 0.9,
                "reason": "explicit goal",
                "evidence_quote": "My goal is to build an MCP memory server.",
                "subject": "memory-server-goal",
                "project": None,
            }
        ]
    }
    service = ExtractionService(
        runtime.repository, runtime.settings, FakeLLM(payload), runtime.manager
    )
    result = service.extract("My goal is to build an MCP memory server.")
    try:
        service.accept_candidate(result.candidates[0].candidate_id, user_confirmed=False)
    except Exception as exc:
        assert "confirmation" in str(exc)
    else:
        raise AssertionError("candidate acceptance must require confirmation")


def test_rule_fallback_handles_user_assistant_roles_and_provenance(runtime):
    service = ExtractionService(runtime.repository, runtime.settings, BrokenLLM(), runtime.manager)
    result = service.extract(
        "User: I'm currently learning Rust and completed chapter four.\n"
        "Assistant: You might become a systems engineer.",
        source_ref="conv://roles-1",
        observed_at="2026-12-04T08:00:00Z",
    )
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.category.value == "state"
    assert candidate.assertion_type.value == "user_state"
    assert candidate.stability.value == "current"
    assert candidate.source_ref == "conv://roles-1"
    assert candidate.observed_at == "2026-12-04T08:00:00Z"
