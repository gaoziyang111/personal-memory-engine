from __future__ import annotations

from pathlib import Path

import pytest
from evolution_test_utils import logical_snapshot

from memory_engine.config import Settings
from memory_engine.evolution.models import REQUIRED_SCORE_DIMENSIONS, ExperienceOutcome
from memory_engine.evolution.runtime import EvolutionRuntime
from memory_engine.models import MemoryCreate
from memory_engine.runtime import Runtime


class FakeLLM:
    configured = True

    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def chat_json(self, **kwargs) -> dict:
        return self.payload


class BrokenLLM:
    configured = True

    def chat_json(self, **kwargs) -> dict:
        raise RuntimeError("simulated LLM outage")


def _runtime(tmp_path: Path) -> EvolutionRuntime:
    settings = Settings(
        data_dir=tmp_path / "memory",
        evolution_db_path=tmp_path / "evolution" / "evolution.db",
        evolution_backup_dir=tmp_path / "evolution" / "backups",
    )
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()
    return runtime


def _record(
    runtime: EvolutionRuntime, outcome: str = "success", metadata: dict | None = None
) -> str:
    result = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Evaluator fixture.",
        outcome=outcome,
        lesson="Use a structured evaluator.",
        failure_category="implementation" if outcome != "success" else None,
        metadata=metadata or {},
    )
    return result.experience.experience_id


def _llm_payload(score: float = 0.8) -> dict:
    return {
        "scores": {dimension: score for dimension in REQUIRED_SCORE_DIMENSIONS},
        "findings": "Structured model evaluation.",
        "confidence": 0.7,
    }


@pytest.mark.parametrize("outcome", ["success", "partial", "failure"])
def test_rule_evaluator_handles_all_outcomes(tmp_path: Path, outcome: str) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime, outcome)

    result = runtime.evaluator.evaluate_experience(experience_id)

    assert result.created is True
    assert result.fallback_used is False
    assert result.evaluation.experience_id == experience_id
    assert result.evaluation.evaluator_version == "rules-v2"
    assert set(result.evaluation.scores) == set(REQUIRED_SCORE_DIMENSIONS)
    assert 0.0 <= result.evaluation.confidence <= 1.0
    assert result.evaluation.findings
    assert runtime.evaluations.get_evaluation(result.evaluation.evaluation_id) == result.evaluation


def test_rule_evaluation_is_idempotent_for_same_version(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime)

    first = runtime.evaluator.evaluate_experience(experience_id)
    second = runtime.evaluator.evaluate_experience(experience_id)

    assert first.created is True
    assert second.created is False
    assert second.evaluation.evaluation_id == first.evaluation.evaluation_id
    assert len(runtime.evaluations.list_evaluations(experience_id=experience_id)) == 1


def test_valid_llm_evaluation_is_structurally_validated(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime)
    runtime.evaluator.llm = FakeLLM(_llm_payload(0.88))

    result = runtime.evaluator.evaluate_experience(experience_id, use_llm=True)

    assert result.created is True
    assert result.fallback_used is False
    assert result.evaluation.evaluator_version == "llm-v1"
    assert result.evaluation.scores["correctness"] == 0.88
    assert result.evaluation.findings == "Structured model evaluation."


def test_invalid_llm_output_and_outage_fall_back_to_rules(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime)
    runtime.evaluator.llm = FakeLLM(
        {"scores": {"correctness": 0.9}, "findings": "Incomplete", "confidence": 0.9}
    )

    invalid = runtime.evaluator.evaluate_experience(experience_id, use_llm=True)
    assert invalid.fallback_used is True
    assert invalid.evaluation.evaluator_version == "rules-v2"
    assert "rule fallback" in invalid.evaluation.findings

    runtime.evaluator.llm = BrokenLLM()
    outage = runtime.evaluator.evaluate_experience(experience_id, use_llm=True)
    assert outage.fallback_used is True
    assert outage.evaluation.evaluator_version == "rules-v2"


def test_llm_high_score_does_not_mutate_objective_outcome(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime, "failure")
    runtime.evaluator.llm = FakeLLM(_llm_payload(1.0))

    result = runtime.evaluator.evaluate_experience(experience_id, use_llm=True)
    experience = runtime.experiences.get_experience(experience_id)

    assert result.evaluation.scores["task_completion"] == 1.0
    assert experience.outcome == ExperienceOutcome.FAILURE


def test_sensitive_llm_findings_fall_back_without_persisting_secret(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime)
    runtime.evaluator.llm = FakeLLM(
        {
            "scores": {dimension: 0.7 for dimension in REQUIRED_SCORE_DIMENSIONS},
            "findings": "api_key=" + ("a" * 32),
            "confidence": 0.7,
        }
    )

    result = runtime.evaluator.evaluate_experience(experience_id, use_llm=True)

    assert result.fallback_used is True
    assert "api_key=" not in result.evaluation.findings


def test_evaluation_history_filters(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    first_id = _record(runtime, "success")
    second_id = _record(runtime, "failure")
    runtime.evaluator.evaluate_experience(first_id)
    runtime.evaluator.evaluate_experience(second_id)

    by_experience = runtime.evaluator.list_evaluations(experience_id=first_id)
    by_version = runtime.evaluator.list_evaluations(evaluator_version="rules-v2")

    assert [item.experience_id for item in by_experience] == [first_id]
    assert len(by_version) == 2


def test_evaluator_does_not_modify_memory_database(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "memory",
        evolution_db_path=tmp_path / "evolution" / "evolution.db",
        evolution_backup_dir=tmp_path / "evolution" / "backups",
    )
    memory_runtime = Runtime.create(settings)
    memory_runtime.manager.create_memory(
        MemoryCreate(content="Evaluator isolation fixture.", category="episodic"),
        actor="test",
    )
    before = logical_snapshot(settings.db_path)
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()
    experience_id = _record(runtime)

    runtime.evaluator.evaluate_experience(experience_id)

    assert logical_snapshot(settings.db_path) == before


def test_evaluation_insert_failure_rolls_back(tmp_path: Path, monkeypatch) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime)

    def fail_insert(*args, **kwargs):
        raise RuntimeError("simulated evaluation insert failure")

    monkeypatch.setattr(runtime.evaluations, "insert_evaluation", fail_insert)
    with pytest.raises(RuntimeError):
        runtime.evaluator.evaluate_experience(experience_id)

    assert runtime.evaluations.list_evaluations(experience_id=experience_id) == []


def test_rules_v2_clean_success_uses_complete_evidence(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(
        runtime,
        metadata={
            "pytest_exit_code": 0,
            "verify_exit_code": 0,
            "checks_passed": 6,
            "checks_total": 6,
            "acceptance_criteria_defined": True,
            "errors_and_failures": [],
        },
    )
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.evaluator_version == "rules-v2"
    assert result.evaluation.scores["task_completion"] >= 0.8
    assert result.evaluation.confidence >= 0.75
    assert "consistent" in result.evaluation.findings.lower()


def test_rules_v2_conflict_downgrades_self_reported_success(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(
        runtime,
        metadata={
            "pytest_exit_code": 0,
            "verify_exit_code": 1,
            "errors_and_failures": ["required check failed"],
            "acceptance_criteria_defined": True,
        },
    )
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.scores["task_completion"] <= 0.5
    assert result.evaluation.scores["correctness"] <= 0.5
    assert result.evaluation.confidence <= 0.3
    assert "conflict" in result.evaluation.findings.lower()


def test_rules_v2_missing_evidence_has_low_confidence(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime, metadata={})
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.evaluator_version == "rules-v2"
    assert result.evaluation.confidence <= 0.3
    assert "no objective evidence" in result.evaluation.findings.lower()


def test_rules_v2_recovered_error_reduces_reliability(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(
        runtime,
        metadata={
            "initial_pytest_exit_code": 1,
            "pytest_exit_code": 0,
            "verify_exit_code": 0,
            "errors_and_failures": ["initial implementation failed"],
            "acceptance_criteria_defined": True,
        },
    )
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.scores["reliability"] <= 0.75
    assert "recovered initial failure" in result.evaluation.findings.lower()


def test_rules_v2_inefficiency_lowers_efficiency(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(
        runtime,
        metadata={
            "pytest_exit_code": 0,
            "verify_exit_code": 0,
            "comparison_count": 9000,
            "efficiency_target": 100,
            "acceptance_criteria_defined": True,
            "errors_and_failures": [],
        },
    )
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.scores["efficiency"] <= 0.2
    assert "efficiency defect" in result.evaluation.findings.lower()


def test_rules_v2_external_failure_preserves_agent_reliability(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(
        runtime,
        "failure",
        metadata={
            "pytest_exit_code": 1,
            "verify_exit_code": 1,
            "errors_and_failures": ["network unavailable"],
            "failure_attribution": "external",
            "acceptance_criteria_defined": True,
        },
    )
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.scores["reliability"] >= 0.75
    assert "external" in result.evaluation.findings.lower()


def test_rules_v2_ambiguous_objective_has_low_confidence(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(runtime, "partial", metadata={"acceptance_criteria_defined": False})
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.confidence <= 0.35
    assert "ambiguous" in result.evaluation.findings.lower()


def test_rules_v1_and_rules_v2_can_coexist_for_same_experience(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(
        runtime, metadata={"verify_exit_code": 0, "acceptance_criteria_defined": True}
    )
    v1 = runtime.evaluator.evaluate_experience(experience_id, rule_version="rules-v1")
    v2 = runtime.evaluator.evaluate_experience(experience_id, rule_version="rules-v2")
    assert v1.evaluation.evaluator_version == "rules-v1"
    assert v2.evaluation.evaluator_version == "rules-v2"
    assert v1.evaluation.evaluation_id != v2.evaluation.evaluation_id
    assert len(runtime.evaluations.list_evaluations(experience_id=experience_id)) == 2


def test_rules_v2_invalid_evidence_types_are_treated_as_missing(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    experience_id = _record(
        runtime, metadata={"verify_exit_code": "not-an-int", "errors_and_failures": [123]}
    )
    result = runtime.evaluator.evaluate_experience(experience_id)
    assert result.evaluation.confidence <= 0.3
    assert "no objective evidence" in result.evaluation.findings.lower()
