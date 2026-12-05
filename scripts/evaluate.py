from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path

from memory_engine.config import Settings
from memory_engine.errors import ConflictError
from memory_engine.extraction import ExtractionService
from memory_engine.models import MemoryCreate
from memory_engine.runtime import Runtime

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "docs" / "evaluation_dataset.json"
REPORT_JSON = ROOT / "docs" / "evaluation-report.json"
REPORT_MD = ROOT / "docs" / "evaluation-report.md"


class DatasetLLM:
    configured = True

    def __init__(self, response: dict):
        self.response = response

    def chat_json(self, **kwargs):
        return self.response


def extraction_metrics(dataset: dict) -> dict:
    true_positive = false_positive = false_negative = 0
    cases = []
    for case in dataset["extraction_cases"]:
        with tempfile.TemporaryDirectory() as directory:
            runtime = Runtime.create(
                Settings(data_dir=Path(directory), llm_base_url=None, llm_api_key=None)
            )
            service = ExtractionService(
                runtime.repository,
                runtime.settings,
                DatasetLLM(case["response"]),
                runtime.manager,
            )
            result = service.extract(case["conversation"])
            predicted = [candidate.model_dump(mode="json") for candidate in result.candidates]
            matched_gold: set[int] = set()
            case_tp = 0
            for item in predicted:
                for index, gold in enumerate(case["gold"]):
                    if index in matched_gold:
                        continue
                    if item["category"] == gold["category"] and all(
                        keyword.casefold() in item["content"].casefold()
                        for keyword in gold["content_keywords"]
                    ):
                        matched_gold.add(index)
                        case_tp += 1
                        break
            case_fp = len(predicted) - case_tp
            case_fn = len(case["gold"]) - case_tp
            true_positive += case_tp
            false_positive += case_fp
            false_negative += case_fn
            cases.append(
                {
                    "id": case["id"],
                    "predicted": len(predicted),
                    "gold": len(case["gold"]),
                    "tp": case_tp,
                    "fp": case_fp,
                    "fn": case_fn,
                    "discarded": result.discarded_count,
                }
            )
    precision = (
        true_positive / (true_positive + false_positive) if true_positive + false_positive else 1.0
    )
    recall = (
        true_positive / (true_positive + false_negative) if true_positive + false_negative else 1.0
    )
    return {"precision": precision, "recall": recall, "cases": cases}


def retrieval_metrics(dataset: dict) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        runtime = Runtime.create(
            Settings(data_dir=Path(directory), llm_base_url=None, llm_api_key=None)
        )
        ids = {}
        for memory in dataset["retrieval"]["memories"]:
            key = memory["key"]
            payload = {field: value for field, value in memory.items() if field != "key"}
            result = runtime.manager.create_memory(MemoryCreate(**payload), actor="evaluation")
            ids[key] = result.memory.memory_id
        query_results = []
        precisions = []
        recalls = []
        latencies = []
        for case in dataset["retrieval"]["queries"]:
            started = time.perf_counter()
            response = runtime.retriever.search(case["query"], top_k=case["k"])
            latency_ms = (time.perf_counter() - started) * 1000
            returned = [result.memory.memory_id for result in response.results]
            expected = {ids[key] for key in case["relevant"]}
            hits = set(returned) & expected
            precision = len(hits) / case["k"]
            recall = len(hits) / len(expected) if expected else (1.0 if not returned else 0.0)
            precisions.append(precision)
            recalls.append(recall)
            latencies.append(latency_ms)
            query_results.append(
                {
                    "query": case["query"],
                    "returned": len(returned),
                    "relevant_expected": len(expected),
                    "hits": len(hits),
                    "precision_at_k": precision,
                    "recall_at_k": recall,
                    "latency_ms": latency_ms,
                }
            )
    return {
        "precision_at_k": statistics.fmean(precisions),
        "recall_at_k": statistics.fmean(recalls),
        "mean_latency_ms": statistics.fmean(latencies),
        "p95_latency_ms": sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)],
        "queries": query_results,
    }


def conflict_accuracy() -> dict:
    checks = []
    with tempfile.TemporaryDirectory() as directory:
        runtime = Runtime.create(
            Settings(data_dir=Path(directory), llm_base_url=None, llm_api_key=None)
        )
        old = runtime.manager.create_memory(
            MemoryCreate(
                content="My goal is to become a backend engineer.",
                category="goal",
                tags=["career"],
                confidence=0.95,
                importance=0.9,
                subject="career-goal",
            )
        )
        new = runtime.manager.create_memory(
            MemoryCreate(
                content="My goal is to become an AI platform architect.",
                category="goal",
                tags=["career"],
                confidence=0.95,
                importance=0.9,
                subject="career-goal",
            )
        )
        checks.append(
            {
                "name": "goal_replacement",
                "passed": runtime.manager.get_memory(old.memory.memory_id).status.value
                == "superseded"
                and new.replaced_memory_ids == [old.memory.memory_id],
            }
        )

        profile = runtime.manager.create_memory(
            MemoryCreate(
                content="Python is the user's strongest language.",
                category="profile",
                tags=["python"],
                confidence=0.95,
                importance=0.8,
                subject="python",
            )
        )
        state = runtime.manager.create_memory(
            MemoryCreate(
                content="The user is currently learning advanced Python concurrency.",
                category="state",
                tags=["learning", "python"],
                confidence=0.9,
                importance=0.8,
                subject="python",
            )
        )
        checks.append(
            {
                "name": "category_isolation",
                "passed": profile.memory.status.value == "active"
                and state.memory.status.value == "active"
                and not state.replaced_memory_ids,
            }
        )

        current = runtime.manager.create_memory(
            MemoryCreate(
                content="The project database is PostgreSQL.",
                category="state",
                tags=["database"],
                confidence=0.95,
                importance=0.8,
                subject="database",
            )
        )
        protected = False
        try:
            runtime.manager.create_memory(
                MemoryCreate(
                    content="The project database is MySQL.",
                    category="state",
                    tags=["database"],
                    confidence=0.5,
                    importance=0.8,
                    subject="database",
                )
            )
        except ConflictError:
            protected = (
                runtime.manager.get_memory(current.memory.memory_id).status.value == "active"
            )
        checks.append({"name": "uncertain_conflict_guard", "passed": protected})
    return {
        "accuracy": sum(1 for item in checks if item["passed"]) / len(checks),
        "checks": checks,
    }


def main() -> None:
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    report = {
        "dataset": str(DATASET.relative_to(ROOT)),
        "extraction": extraction_metrics(dataset),
        "retrieval": retrieval_metrics(dataset),
        "conflict_resolution": conflict_accuracy(),
        "environment": "local SQLite FTS5; no external model calls; embedding disabled",
    }
    REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Evaluation Report\n",
        "\nGenerated by `python scripts/evaluate.py`.\n",
        "\n## Summary\n",
        f"\n- Extraction precision: {report['extraction']['precision']:.3f}\n",
        f"- Extraction recall: {report['extraction']['recall']:.3f}\n",
        f"- Retrieval Precision@K: {report['retrieval']['precision_at_k']:.3f}\n",
        f"- Retrieval Recall@K: {report['retrieval']['recall_at_k']:.3f}\n",
        f"- Conflict update accuracy: {report['conflict_resolution']['accuracy']:.3f}\n",
        f"- Mean retrieval latency: {report['retrieval']['mean_latency_ms']:.2f} ms\n",
        f"- P95 retrieval latency: {report['retrieval']['p95_latency_ms']:.2f} ms\n",
        f"\nEnvironment: {report['environment']}.\n",
        "\nFull per-query/per-case data: `evaluation-report.json`.\n",
    ]
    REPORT_MD.write_text("".join(lines), encoding="utf-8")
    print(REPORT_MD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
