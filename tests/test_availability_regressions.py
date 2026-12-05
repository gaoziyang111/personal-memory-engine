from __future__ import annotations

from memory_engine.extraction import ExtractionService
from memory_engine.models import MemoryCreate


class BrokenLLM:
    configured = True

    def chat_json(self, **kwargs):
        raise RuntimeError("simulated API outage")


def test_markdown_files_are_not_used_as_retrieval_source(runtime):
    runtime.manager.create_memory(
        MemoryCreate(
            content="The user is learning Rust ownership.",
            category="state",
            tags=["learning", "rust"],
            importance=0.8,
            confidence=0.9,
            subject="rust-learning",
        )
    )
    decoy = runtime.settings.markdown_dir / "profile.md"
    decoy.write_text("DECOY_MARKDOWN_ONLY_TOKEN should never be searchable.", encoding="utf-8")

    decoy_results = runtime.retriever.search("DECOY_MARKDOWN_ONLY_TOKEN", top_k=5)
    assert decoy_results.count == 0

    database_results = runtime.retriever.search("Rust ownership", top_k=5)
    assert database_results.count == 1


def test_llm_outage_does_not_prevent_existing_memory_retrieval(runtime):
    created = runtime.manager.create_memory(
        MemoryCreate(
            content="The project stores memory in local SQLite.",
            category="state",
            tags=["sqlite", "project"],
            importance=0.8,
            confidence=0.95,
            subject="storage",
        )
    )
    service = ExtractionService(runtime.repository, runtime.settings, BrokenLLM(), runtime.manager)
    extraction = service.extract("I prefer local-first tools.")
    assert extraction.fallback_used is True

    response = runtime.retriever.search("where is memory stored SQLite", top_k=5)
    assert [result.memory.memory_id for result in response.results] == [created.memory.memory_id]
