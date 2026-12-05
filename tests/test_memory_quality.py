from __future__ import annotations

import json
from pathlib import Path

from memory_engine.config import Settings
from memory_engine.extraction import ExtractionService
from memory_engine.models import MemoryStatus
from memory_engine.runtime import Runtime
from memory_engine.text import claim_similarity

DATASET = Path(__file__).resolve().parents[1] / "docs" / "memory-quality-dataset.json"


class DatasetLLM:
    configured = True

    def __init__(self, response: dict):
        self.response = response

    def chat_json(self, **kwargs):
        return self.response


def _runtime(path: Path) -> Runtime:
    return Runtime.create(Settings(data_dir=path, llm_base_url=None, llm_api_key=None))


def _service(runtime: Runtime, response: dict) -> ExtractionService:
    return ExtractionService(
        runtime.repository,
        runtime.settings,
        DatasetLLM(response),
        runtime.manager,
    )


def test_realistic_memory_quality_dataset(tmp_path: Path):
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    for case in dataset["extraction_cases"]:
        runtime = _runtime(tmp_path / case["id"])
        source_ref = f"conv://{case['id']}"
        observed_at = "2026-12-04T10:30:00Z"
        result = _service(runtime, case["response"]).extract(
            case["conversation"],
            source_ref=source_ref,
            observed_at=observed_at,
        )
        expect = case["expect"]
        assert len(result.candidates) == expect["candidates"], case["id"]
        assert result.discarded_count == expect["discarded"], case["id"]
        assert runtime.manager.get_stats()["active_total"] == 0

        if expect.get("discard_reason_contains"):
            expected_fragment = expect["discard_reason_contains"].casefold()
            assert any(
                expected_fragment in reason.casefold() for reason in result.discarded_reasons
            ), f"{case['id']}: {result.discarded_reasons}"

        if expect["candidates"]:
            candidate = result.candidates[0]
            assert candidate.status.value == "pending"
            assert candidate.category.value == expect["category"]
            assert candidate.assertion_type.value == expect["assertion_type"]
            assert candidate.stability.value == expect["stability"]
            assert candidate.quality_score >= expect.get("min_quality", 0.0)
            assert candidate.confidence <= expect.get("max_confidence", 1.0)
            assert candidate.source_ref == source_ref
            assert candidate.observed_at == observed_at
            assert candidate.metadata["provenance"]["source_ref"] == source_ref
            assert candidate.metadata["provenance"]["observed_at"] == observed_at
            if expect.get("uncertainty_contains"):
                assert any(
                    expect["uncertainty_contains"] in reason
                    for reason in candidate.uncertainty_reasons
                )


def test_paraphrased_preference_does_not_create_a_duplicate(tmp_path: Path):
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))["paraphrase_scenario"]
    runtime = _runtime(tmp_path / "paraphrase")
    service = _service(runtime, dataset["first"]["response"])
    first = service.extract(
        dataset["first"]["conversation"],
        source_ref="conv://preference-1",
        observed_at="2026-12-04T11:00:00Z",
    )
    assert len(first.candidates) == 1
    accepted = service.accept_candidate(first.candidates[0].candidate_id, user_confirmed=True)
    memory_id = accepted["memory"]["memory_id"]

    service.llm = DatasetLLM(dataset["second"]["response"])
    second = service.extract(
        dataset["second"]["conversation"],
        source_ref="conv://preference-2",
        observed_at="2026-12-04T11:05:00Z",
    )
    assert second.candidates == []
    assert any("duplicate" in reason for reason in second.discarded_reasons)
    assert runtime.manager.get_stats()["active_total"] == 1
    assert runtime.manager.get_memory(memory_id).source_ref == "conv://preference-1"


def test_goal_change_supersedes_old_goal_and_preserves_history(tmp_path: Path):
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))["goal_change_scenario"]
    runtime = _runtime(tmp_path / "goal-change")
    service = _service(runtime, dataset["first"]["response"])
    first = service.extract(
        dataset["first"]["conversation"],
        source_ref="conv://goal-1",
        observed_at="2026-12-04T12:00:00Z",
    )
    old = service.accept_candidate(first.candidates[0].candidate_id, user_confirmed=True)

    service.llm = DatasetLLM(dataset["second"]["response"])
    second = service.extract(
        dataset["second"]["conversation"],
        source_ref="conv://goal-2",
        observed_at="2026-12-04T12:10:00Z",
    )
    assert len(second.candidates) == 1
    new = service.accept_candidate(second.candidates[0].candidate_id, user_confirmed=True)

    old_memory = runtime.manager.get_memory(old["memory"]["memory_id"])
    new_memory = runtime.manager.get_memory(new["memory"]["memory_id"])
    assert old_memory.status == MemoryStatus.SUPERSEDED
    assert new_memory.status == MemoryStatus.ACTIVE
    assert new["consolidated"] is True
    active_goals = runtime.manager.list_memories(category="goal")
    assert [memory.memory_id for memory in active_goals] == [new_memory.memory_id]
    assert old_memory.metadata["superseded_by"] == new_memory.memory_id
    assert old_memory.source_ref == "conv://goal-1"
    assert new_memory.source_ref == "conv://goal-2"
    assert new_memory.observed_at == "2026-12-04T12:10:00Z"
    history = runtime.manager.get_history(old_memory.memory_id)
    assert any(entry.operation == "supersede" for entry in history)


def test_claim_similarity_normalizes_common_paraphrases():
    assert (
        claim_similarity(
            "I prefer concise, example-driven explanations.",
            "I like brief explanations with examples.",
        )
        >= 0.9
    )
    assert (
        claim_similarity(
            "My goal is to become a backend engineer.",
            "I now want to become an AI platform architect.",
        )
        < 0.65
    )


def test_short_term_learning_progress_updates_state_without_becoming_profile(tmp_path: Path):
    runtime = _runtime(tmp_path / "learning-update")
    first_response = {
        "memories": [
            {
                "category": "state",
                "content": "The user is currently learning Rust and completed chapter four.",
                "tags": ["learning", "rust", "progress"],
                "importance": 0.72,
                "confidence": 0.92,
                "reason": "current learning progress",
                "evidence_quote": "I'm currently learning Rust; I completed chapter four.",
                "subject": "rust-learning",
                "project": None,
                "assertion_type": "user_state",
                "stability": "current",
                "uncertain": False,
            }
        ]
    }
    second_response = {
        "memories": [
            {
                "category": "state",
                "content": "The user completed chapter five and started practicing error handling in Rust.",
                "tags": ["learning", "rust", "progress"],
                "importance": 0.74,
                "confidence": 0.92,
                "reason": "updated learning progress",
                "evidence_quote": "I completed chapter five and started practicing error handling in Rust.",
                "subject": "rust-learning",
                "project": None,
                "assertion_type": "user_state",
                "stability": "current",
                "uncertain": False,
            }
        ]
    }
    service = _service(runtime, first_response)
    first = service.extract("User: I'm currently learning Rust; I completed chapter four.")
    old = service.accept_candidate(first.candidates[0].candidate_id, user_confirmed=True)
    service.llm = DatasetLLM(second_response)
    second = service.extract(
        "User: I completed chapter five and started practicing error handling in Rust."
    )
    assert len(second.candidates) == 1
    new = service.accept_candidate(second.candidates[0].candidate_id, user_confirmed=True)

    old_memory = runtime.manager.get_memory(old["memory"]["memory_id"])
    new_memory = runtime.manager.get_memory(new["memory"]["memory_id"])
    assert old_memory.category.value == "state"
    assert old_memory.status == MemoryStatus.SUPERSEDED
    assert new_memory.category.value == "state"
    assert new_memory.stability.value == "current"
    assert runtime.manager.list_memories(category="profile") == []
    assert [memory.memory_id for memory in runtime.manager.list_memories(category="state")] == [
        new_memory.memory_id
    ]


def test_direct_memory_keeps_structured_provenance(runtime):
    from memory_engine.models import MemoryCreate

    created = runtime.manager.create_memory(
        MemoryCreate(
            content="The user prefers dark mode in developer tools.",
            category="profile",
            tags=["preference"],
            importance=0.7,
            confidence=0.95,
            source="codex-mcp",
            assertion_type="user_preference",
            stability="long_term",
            quality_score=0.88,
            observed_at="2026-12-04T09:00:00Z",
            source_ref="conversation:direct-1",
        )
    )
    memory = created.memory
    assert memory.observed_at == "2026-12-04T09:00:00Z"
    assert memory.source_ref == "conversation:direct-1"
    assert memory.assertion_type.value == "user_preference"
    assert memory.stability.value == "long_term"
    assert memory.quality_score == 0.88
    assert memory.metadata["provenance"]["source_ref"] == "conversation:direct-1"
    assert memory.metadata["provenance"]["observed_at"] == "2026-12-04T09:00:00Z"
    assert memory.metadata["provenance"]["source"] == "codex-mcp"


def test_third_person_speculation_without_user_evidence_is_discarded(tmp_path: Path):
    runtime = _runtime(tmp_path / "speculation-guard")
    response = {
        "memories": [
            {
                "category": "goal",
                "content": "The user plans to become an AI researcher.",
                "tags": ["goal", "ai"],
                "importance": 0.8,
                "confidence": 0.85,
                "reason": "assistant speculation",
                "evidence_quote": "You will probably become an AI researcher.",
                "subject": "career-goal",
                "project": None,
                "assertion_type": "user_plan",
                "stability": "long_term",
                "uncertain": False,
            }
        ]
    }
    result = _service(runtime, response).extract(
        "Assistant: You will probably become an AI researcher."
    )
    assert result.candidates == []
    assert result.discarded_count == 1
    assert runtime.manager.get_stats()["active_total"] == 0
