from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path

from memory_engine.config import Settings
from memory_engine.extraction import ExtractionService
from memory_engine.models import MemoryStatus
from memory_engine.runtime import Runtime

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "docs" / "memory-quality-dataset.json"
REPORT_JSON = ROOT / "docs" / "memory-quality-report.json"
REPORT_MD = ROOT / "docs" / "memory-quality-report.md"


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


def evaluate_extraction_cases(dataset: dict, base: Path) -> dict:
    rows = []
    tp = fp = fn = 0
    type_correct = type_total = 0
    provenance_complete = provenance_total = 0
    pending_only = True
    ephemeral_expected = 0
    ephemeral_rejected = 0
    latencies = []

    for case in dataset["extraction_cases"]:
        runtime = _runtime(base / case["id"])
        source_ref = f"conv://{case['id']}"
        observed_at = "2026-12-04T10:30:00Z"
        started = time.perf_counter()
        result = _service(runtime, case["response"]).extract(
            case["conversation"], source_ref=source_ref, observed_at=observed_at
        )
        latency_ms = (time.perf_counter() - started) * 1000
        latencies.append(latency_ms)
        expect = case["expect"]
        predicted_positive = bool(result.candidates)
        expected_positive = expect["candidates"] > 0
        if expected_positive and predicted_positive:
            tp += 1
        elif predicted_positive:
            fp += 1
        elif expected_positive:
            fn += 1
        if not expected_positive:
            ephemeral_expected += 1
            if not predicted_positive:
                ephemeral_rejected += 1
        if runtime.manager.get_stats()["active_total"] != 0:
            pending_only = False

        row = {
            "id": case["id"],
            "expected_candidates": expect["candidates"],
            "actual_candidates": len(result.candidates),
            "discarded_count": result.discarded_count,
            "discarded_reasons": result.discarded_reasons,
            "latency_ms": latency_ms,
        }
        if result.candidates:
            candidate = result.candidates[0]
            provenance_total += 1
            complete = bool(
                candidate.source_ref
                and candidate.observed_at
                and candidate.metadata.get("provenance", {}).get("conversation_hash")
            )
            provenance_complete += int(complete)
            type_total += 1
            row.update(
                {
                    "category": candidate.category.value,
                    "assertion_type": candidate.assertion_type.value,
                    "stability": candidate.stability.value,
                    "quality_score": candidate.quality_score,
                    "confidence": candidate.confidence,
                    "uncertainty_reasons": candidate.uncertainty_reasons,
                    "provenance_complete": complete,
                }
            )
            if candidate.category.value == expect.get("category"):
                type_correct += 1
            if candidate.assertion_type.value == expect.get("assertion_type"):
                type_correct += 1
            if candidate.stability.value == expect.get("stability"):
                type_correct += 1
            type_total += 0
        rows.append(row)

    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    # Three independent labels per stored candidate: category, assertion type, stability.
    label_total = max(1, type_total * 3)
    return {
        "case_count": len(rows),
        "extraction_precision": precision,
        "extraction_recall": recall,
        "classification_accuracy": type_correct / label_total,
        "provenance_completeness": provenance_complete / max(1, provenance_total),
        "ephemeral_rejection_rate": ephemeral_rejected / max(1, ephemeral_expected),
        "pending_only": pending_only,
        "mean_latency_ms": statistics.fmean(latencies),
        "rows": rows,
    }


def evaluate_paraphrase(dataset: dict, base: Path) -> dict:
    scenario = dataset["paraphrase_scenario"]
    runtime = _runtime(base / "paraphrase")
    service = _service(runtime, scenario["first"]["response"])
    first = service.extract(scenario["first"]["conversation"], source_ref="conv://paraphrase-1")
    accepted = service.accept_candidate(first.candidates[0].candidate_id, user_confirmed=True)
    service.llm = DatasetLLM(scenario["second"]["response"])
    second = service.extract(scenario["second"]["conversation"], source_ref="conv://paraphrase-2")
    return {
        "passed": not second.candidates
        and runtime.manager.get_stats()["active_total"] == 1
        and any("duplicate" in reason for reason in second.discarded_reasons),
        "active_memories_after_second_expression": runtime.manager.get_stats()["active_total"],
        "memory_created": bool(accepted["memory"]["memory_id"]),
        "second_discard_reasons": second.discarded_reasons,
    }


def evaluate_goal_change(dataset: dict, base: Path) -> dict:
    scenario = dataset["goal_change_scenario"]
    runtime = _runtime(base / "goal-change")
    service = _service(runtime, scenario["first"]["response"])
    first = service.extract(scenario["first"]["conversation"], source_ref="conv://goal-1")
    old = service.accept_candidate(first.candidates[0].candidate_id, user_confirmed=True)
    service.llm = DatasetLLM(scenario["second"]["response"])
    second = service.extract(scenario["second"]["conversation"], source_ref="conv://goal-2")
    new = service.accept_candidate(second.candidates[0].candidate_id, user_confirmed=True)
    old_memory = runtime.manager.get_memory(old["memory"]["memory_id"])
    new_memory = runtime.manager.get_memory(new["memory"]["memory_id"])
    active = runtime.manager.list_memories(category="goal")
    return {
        "passed": old_memory.status == MemoryStatus.SUPERSEDED
        and new_memory.status == MemoryStatus.ACTIVE
        and [memory.memory_id for memory in active] == [new_memory.memory_id]
        and new["consolidated"] is True,
        "old_status": old_memory.status.value,
        "new_status": new_memory.status.value,
        "active_goal_count": len(active),
        "old_source_ref": old_memory.source_ref,
        "new_source_ref": new_memory.source_ref,
        "new_observed_at": new_memory.observed_at,
    }


def evaluate_learning_progress_update(base: Path) -> dict:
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
                "content": "The user completed chapter five and started error handling in Rust.",
                "tags": ["learning", "rust", "progress"],
                "importance": 0.74,
                "confidence": 0.92,
                "reason": "updated learning progress",
                "evidence_quote": "I completed chapter five and started error handling in Rust.",
                "subject": "rust-learning",
                "project": None,
                "assertion_type": "user_state",
                "stability": "current",
                "uncertain": False,
            }
        ]
    }
    runtime = _runtime(base / "learning-progress")
    service = _service(runtime, first_response)
    first = service.extract("User: I'm currently learning Rust; I completed chapter four.")
    old = service.accept_candidate(first.candidates[0].candidate_id, user_confirmed=True)
    service.llm = DatasetLLM(second_response)
    second = service.extract("User: I completed chapter five and started error handling in Rust.")
    new = service.accept_candidate(second.candidates[0].candidate_id, user_confirmed=True)
    old_memory = runtime.manager.get_memory(old["memory"]["memory_id"])
    new_memory = runtime.manager.get_memory(new["memory"]["memory_id"])
    return {
        "passed": old_memory.status == MemoryStatus.SUPERSEDED
        and new_memory.status == MemoryStatus.ACTIVE
        and new_memory.category.value == "state"
        and new_memory.stability.value == "current"
        and runtime.manager.list_memories(category="profile") == [],
        "old_status": old_memory.status.value,
        "new_stability": new_memory.stability.value,
        "profile_memories": len(runtime.manager.list_memories(category="profile")),
    }


def main() -> None:
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        report = {
            "dataset": str(DATASET.relative_to(ROOT)),
            "mode": "realistic simulated conversations with deterministic mock LLM responses",
            "extraction": evaluate_extraction_cases(dataset, base),
            "paraphrase_dedup": evaluate_paraphrase(dataset, base),
            "goal_change": evaluate_goal_change(dataset, base),
            "learning_progress_update": evaluate_learning_progress_update(base),
        }

    REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    extraction = report["extraction"]
    lines = [
        "# Memory Quality Evaluation\n",
        (
            "\nThis report is generated from realistic simulated conversations. The LLM response is mocked; "
            "the quality gate, deduplication, evidence checks and storage path are real.\n"
        ),
        "\n## Summary\n",
        f"\n- Extraction precision: {extraction['extraction_precision']:.3f}\n",
        f"- Extraction recall: {extraction['extraction_recall']:.3f}\n",
        f"- Fact/type/stability classification accuracy: {extraction['classification_accuracy']:.3f}\n",
        f"- Provenance completeness: {extraction['provenance_completeness']:.3f}\n",
        f"- Ephemeral/speculative rejection rate: {extraction['ephemeral_rejection_rate']:.3f}\n",
        f"- All extracted items remained pending: {extraction['pending_only']}\n",
        f"- Mean extraction latency: {extraction['mean_latency_ms']:.2f} ms\n",
        f"- Paraphrase deduplication: {'passed' if report['paraphrase_dedup']['passed'] else 'failed'}\n",
        f"- Goal change supersession: {'passed' if report['goal_change']['passed'] else 'failed'}\n",
        f"- Current learning-progress update: {'passed' if report['learning_progress_update']['passed'] else 'failed'}\n",
        "\nFull per-conversation results: `memory-quality-report.json`.\n",
    ]
    REPORT_MD.write_text("".join(lines), encoding="utf-8")
    print(REPORT_MD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
