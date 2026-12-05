from __future__ import annotations

from memory_engine.models import MemoryCreate


def _seed(runtime):
    project = runtime.manager.create_memory(
        MemoryCreate(
            content="Project Atlas stores memories in SQLite and exposes MCP tools.",
            category="state",
            tags=["project", "atlas", "sqlite"],
            importance=0.9,
            confidence=0.95,
            subject="atlas",
            project="Atlas",
        )
    )
    unrelated = runtime.manager.create_memory(
        MemoryCreate(
            content="The user enjoys hiking in Yunnan on weekends.",
            category="profile",
            tags=["hobby"],
            importance=0.5,
            confidence=0.9,
            subject="hobby",
        )
    )
    return project, unrelated


def test_project_memory_is_retrieved(runtime):
    project, _ = _seed(runtime)
    response = runtime.retriever.search("What did we decide about Atlas and SQLite?", top_k=5)
    assert response.count >= 1
    assert response.results[0].memory.memory_id == project.memory.memory_id
    assert "fts5" in response.results[0].matched_by or "lexical" in response.results[0].matched_by


def test_irrelevant_memory_is_not_returned(runtime):
    _, unrelated = _seed(runtime)
    response = runtime.retriever.search("Kubernetes ingress controller timeout", top_k=5)
    returned_ids = {result.memory.memory_id for result in response.results}
    assert unrelated.memory.memory_id not in returned_ids


def test_project_context_and_learning_progress(runtime):
    _seed(runtime)
    runtime.manager.create_memory(
        MemoryCreate(
            content="I am learning Rust ownership and just completed chapter 4.",
            category="state",
            tags=["learning", "rust"],
            importance=0.8,
            confidence=0.9,
            subject="rust-learning",
        )
    )
    project_results = runtime.manager.get_project_context("Atlas")
    assert project_results and project_results[0].project == "Atlas"
    learning = runtime.manager.get_learning_progress("Rust")
    assert any("chapter 4" in memory.content for memory in learning)


def test_context_budget_is_enforced(runtime):
    for index in range(8):
        runtime.manager.create_memory(
            MemoryCreate(
                content=f"Atlas architecture detail number {index}: " + ("x" * 180),
                category="state",
                tags=["atlas"],
                importance=0.8,
                confidence=0.9,
                subject=f"atlas-{index}",
                project="Atlas",
            )
        )
    context = runtime.context.build_context("Atlas architecture", max_chars=700, top_k=8)
    assert context["characters"] <= 700
    assert len(context["memory_ids"]) < 8
