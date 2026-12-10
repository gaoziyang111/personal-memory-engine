from __future__ import annotations

from typing import Any

from memory_engine.mcp_server import server

MEMORY_KEYS = {
    "assertion_type",
    "category",
    "confidence",
    "content",
    "created_at",
    "deleted_at",
    "importance",
    "last_accessed_at",
    "memory_id",
    "metadata",
    "observed_at",
    "project",
    "quality_score",
    "source",
    "source_ref",
    "stability",
    "status",
    "subject",
    "tags",
    "updated_at",
    "version",
}

CANDIDATE_KEYS = {
    "accepted_memory_id",
    "assertion_type",
    "candidate_id",
    "category",
    "confidence",
    "content",
    "created_at",
    "evidence_quote",
    "importance",
    "metadata",
    "observed_at",
    "project",
    "quality_score",
    "reason",
    "reviewed_at",
    "source",
    "source_ref",
    "stability",
    "status",
    "subject",
    "tags",
    "uncertainty_reasons",
}

SEARCH_RESULT_KEYS = {
    "lexical_score",
    "matched_by",
    "memory",
    "score",
    "semantic_score",
}

HISTORY_KEYS = {
    "actor",
    "created_at",
    "history_id",
    "memory_id",
    "operation",
    "previous_snapshot",
    "reason",
    "snapshot",
}

STATS_KEYS = {
    "active_total",
    "by_assertion_type",
    "by_category",
    "by_stability",
    "by_status",
    "database",
    "database_bytes",
    "embedding_configured",
    "history_entries",
    "integrity_ok",
    "llm_configured",
    "markdown_dir",
    "pending_candidates",
}


class FakeLLM:
    configured = True

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def chat_json(self, **kwargs: Any) -> dict[str, Any]:
        return self.payload


def _assert_keys(value: dict[str, Any], expected: set[str], label: str) -> None:
    assert isinstance(value, dict), f"{label} must be an object"
    assert set(value) == expected, f"Unexpected {label} fields: {set(value) ^ expected}"


def _assert_optional_str(value: Any, label: str) -> None:
    assert value is None or isinstance(value, str), f"{label} must be string or null"


def _assert_memory_shape(memory: Any, label: str = "memory") -> None:
    _assert_keys(memory, MEMORY_KEYS, label)
    assert isinstance(memory["memory_id"], str)
    assert isinstance(memory["category"], str)
    assert isinstance(memory["content"], str)
    assert isinstance(memory["tags"], list)
    assert all(isinstance(tag, str) for tag in memory["tags"])
    assert isinstance(memory["importance"], (int, float))
    assert isinstance(memory["confidence"], (int, float))
    assert isinstance(memory["created_at"], str)
    assert isinstance(memory["updated_at"], str)
    _assert_optional_str(memory["last_accessed_at"], f"{label}.last_accessed_at")
    assert isinstance(memory["source"], str)
    assert isinstance(memory["status"], str)
    assert isinstance(memory["version"], int)
    _assert_optional_str(memory["subject"], f"{label}.subject")
    _assert_optional_str(memory["project"], f"{label}.project")
    assert isinstance(memory["metadata"], dict)
    assert isinstance(memory["assertion_type"], str)
    assert isinstance(memory["stability"], str)
    assert isinstance(memory["quality_score"], (int, float))
    _assert_optional_str(memory["observed_at"], f"{label}.observed_at")
    _assert_optional_str(memory["source_ref"], f"{label}.source_ref")
    _assert_optional_str(memory["deleted_at"], f"{label}.deleted_at")


def _assert_candidate_shape(candidate: Any, label: str = "candidate") -> None:
    _assert_keys(candidate, CANDIDATE_KEYS, label)
    assert isinstance(candidate["candidate_id"], str)
    assert isinstance(candidate["category"], str)
    assert isinstance(candidate["content"], str)
    assert isinstance(candidate["tags"], list)
    assert isinstance(candidate["importance"], (int, float))
    assert isinstance(candidate["confidence"], (int, float))
    assert isinstance(candidate["reason"], str)
    assert isinstance(candidate["evidence_quote"], str)
    assert isinstance(candidate["source"], str)
    _assert_optional_str(candidate["subject"], f"{label}.subject")
    _assert_optional_str(candidate["project"], f"{label}.project")
    assert isinstance(candidate["status"], str)
    assert isinstance(candidate["created_at"], str)
    _assert_optional_str(candidate["reviewed_at"], f"{label}.reviewed_at")
    _assert_optional_str(candidate["accepted_memory_id"], f"{label}.accepted_memory_id")
    assert isinstance(candidate["metadata"], dict)
    assert isinstance(candidate["assertion_type"], str)
    assert isinstance(candidate["stability"], str)
    assert isinstance(candidate["quality_score"], (int, float))
    _assert_optional_str(candidate["observed_at"], f"{label}.observed_at")
    _assert_optional_str(candidate["source_ref"], f"{label}.source_ref")
    assert isinstance(candidate["uncertainty_reasons"], list)


def _assert_search_result_shape(result: Any) -> None:
    _assert_keys(result, SEARCH_RESULT_KEYS, "search result")
    _assert_memory_shape(result["memory"], "search result.memory")
    assert isinstance(result["score"], (int, float))
    assert isinstance(result["lexical_score"], (int, float))
    assert isinstance(result["semantic_score"], (int, float))
    assert isinstance(result["matched_by"], list)
    assert all(isinstance(item, str) for item in result["matched_by"])


def _assert_history_shape(entry: Any) -> None:
    _assert_keys(entry, HISTORY_KEYS, "history entry")
    assert isinstance(entry["history_id"], int)
    assert isinstance(entry["memory_id"], str)
    assert isinstance(entry["operation"], str)
    assert isinstance(entry["actor"], str)
    _assert_optional_str(entry["reason"], "history.reason")
    assert isinstance(entry["created_at"], str)
    assert entry["snapshot"] is None or isinstance(entry["snapshot"], dict)
    assert entry["previous_snapshot"] is None or isinstance(entry["previous_snapshot"], dict)
    if entry["snapshot"] is not None:
        _assert_memory_shape(entry["snapshot"], "history.snapshot")
    if entry["previous_snapshot"] is not None:
        _assert_memory_shape(entry["previous_snapshot"], "history.previous_snapshot")


def _set_fake_llm(runtime: Any, category: str, content: str, evidence: str, **extra: Any) -> None:
    payload = {
        "memories": [
            {
                "category": category,
                "content": content,
                "tags": extra.pop("tags", []),
                "importance": extra.pop("importance", 0.7),
                "confidence": extra.pop("confidence", 0.92),
                "reason": extra.pop("reason", "contract baseline"),
                "evidence_quote": evidence,
                "subject": extra.pop("subject", None),
                "project": extra.pop("project", None),
                **extra,
            }
        ]
    }
    runtime.extractor.llm = FakeLLM(payload)


def test_all_memory_mcp_tools_return_contract_shapes(runtime, monkeypatch) -> None:
    monkeypatch.setattr(server, "get_runtime", lambda: runtime)

    saved = server.save_memory(
        content="I am learning Rust ownership for contract baseline testing.",
        category="state",
        tags=["learning", "rust"],
        importance=0.7,
        confidence=0.9,
        subject="rust-learning",
        project="Atlas",
        observed_at="2026-12-09T00:00:00Z",
        source_ref="contract://save",
    )
    _assert_keys(
        saved,
        {
            "ok",
            "memory",
            "created",
            "consolidated",
            "replaced_memory_ids",
            "markdown_synced",
            "warning",
        },
        "save_memory response",
    )
    assert saved["ok"] is True
    _assert_memory_shape(saved["memory"], "save_memory.memory")
    assert isinstance(saved["created"], bool)
    assert isinstance(saved["consolidated"], bool)
    assert isinstance(saved["replaced_memory_ids"], list)
    assert isinstance(saved["markdown_synced"], bool)
    assert saved["warning"] is None or isinstance(saved["warning"], str)
    memory_id = saved["memory"]["memory_id"]

    updated = server.update_memory(memory_id, "I use Rust ownership during testing.", 1)
    _assert_keys(updated, {"ok", *MEMORY_KEYS}, "update_memory response")
    assert updated["ok"] is True
    _assert_memory_shape(
        {key: value for key, value in updated.items() if key != "ok"},
        "update_memory response.memory",
    )

    search = server.search_memories("Rust ownership", top_k=5)
    _assert_keys(
        search,
        {"ok", "query", "mode", "fallback_reason", "count", "results"},
        "search response",
    )
    assert search["ok"] is True
    assert isinstance(search["count"], int)
    assert isinstance(search["results"], list)
    assert all(isinstance(result, dict) for result in search["results"])
    for result in search["results"]:
        _assert_search_result_shape(result)

    context = server.build_memory_context("Rust ownership", top_k=5, max_chars=1000)
    _assert_keys(
        context,
        {
            "ok",
            "query",
            "mode",
            "fallback_reason",
            "context",
            "characters",
            "memory_ids",
        },
        "context response",
    )
    assert context["ok"] is True
    assert isinstance(context["context"], str)
    assert isinstance(context["characters"], int)
    assert isinstance(context["memory_ids"], list)

    listed = server.list_memories(limit=10)
    _assert_keys(listed, {"ok", "memories"}, "list_memories response")
    assert listed["ok"] is True
    assert isinstance(listed["memories"], list)
    for memory in listed["memories"]:
        _assert_memory_shape(memory)

    history = server.get_memory_history(memory_id, limit=10)
    _assert_keys(history, {"ok", "memory_id", "history"}, "history response")
    assert history["ok"] is True
    assert history["memory_id"] == memory_id
    assert isinstance(history["history"], list)
    for entry in history["history"]:
        _assert_history_shape(entry)

    _set_fake_llm(
        runtime,
        "profile",
        "The user prefers concise technical explanations.",
        "I prefer concise technical explanations.",
        tags=["preference"],
        subject="communication-style",
        assertion_type="user_preference",
        stability="long_term",
    )
    extracted_one = server.extract_memories(
        "I prefer concise technical explanations.",
        source_ref="contract://candidate-one",
        observed_at="2026-12-09T00:00:00Z",
    )
    _assert_keys(
        extracted_one,
        {
            "ok",
            "status",
            "fallback_used",
            "warning",
            "candidates",
            "discarded_count",
            "discarded_reasons",
        },
        "extract_memories response",
    )
    assert extracted_one["ok"] is True
    assert isinstance(extracted_one["candidates"], list)
    assert len(extracted_one["candidates"]) == 1
    _assert_candidate_shape(extracted_one["candidates"][0])

    _set_fake_llm(
        runtime,
        "goal",
        "The user wants to build a local-first MCP memory server.",
        "My goal is to build a local-first MCP memory server.",
        tags=["goal"],
        subject="memory-server-goal",
        project="Atlas",
        assertion_type="user_plan",
        stability="long_term",
    )
    extracted_two = server.extract_memories(
        "My goal is to build a local-first MCP memory server.",
        source_ref="contract://candidate-two",
        observed_at="2026-12-09T00:00:01Z",
    )
    assert len(extracted_two["candidates"]) == 1
    _assert_candidate_shape(extracted_two["candidates"][0])

    reviewed = server.review_pending_memories(limit=10)
    _assert_keys(reviewed, {"ok", "candidates"}, "review response")
    assert reviewed["ok"] is True
    assert isinstance(reviewed["candidates"], list)
    for candidate in reviewed["candidates"]:
        _assert_candidate_shape(candidate)

    accepted = server.accept_candidate(
        extracted_one["candidates"][0]["candidate_id"],
        user_confirmed=True,
    )
    _assert_keys(
        accepted,
        {"ok", "candidate", "memory", "created", "consolidated"},
        "accept response",
    )
    assert accepted["ok"] is True
    _assert_candidate_shape(accepted["candidate"], "accept response.candidate")
    _assert_memory_shape(accepted["memory"], "accept response.memory")

    rejected = server.reject_candidate(
        extracted_two["candidates"][0]["candidate_id"],
        reason="contract baseline rejection",
    )
    _assert_keys(rejected, {"ok", *CANDIDATE_KEYS}, "reject response")
    assert rejected["ok"] is True
    _assert_candidate_shape(
        {key: value for key, value in rejected.items() if key != "ok"},
        "reject response.candidate",
    )

    profile = server.get_user_profile()
    _assert_keys(profile, {"ok", "memories"}, "profile response")
    assert profile["ok"] is True
    assert isinstance(profile["memories"], list)
    for memory in profile["memories"]:
        _assert_memory_shape(memory)

    project = server.get_project_context("Atlas")
    _assert_keys(project, {"ok", "project", "memories"}, "project response")
    assert project["ok"] is True
    assert isinstance(project["memories"], list)
    for memory in project["memories"]:
        _assert_memory_shape(memory)

    learning = server.get_learning_progress("Rust")
    _assert_keys(learning, {"ok", "subject", "memories"}, "learning response")
    assert learning["ok"] is True
    assert isinstance(learning["memories"], list)
    for memory in learning["memories"]:
        _assert_memory_shape(memory)

    stats = server.get_memory_stats()
    _assert_keys(stats, {"ok", *STATS_KEYS}, "stats response")
    assert stats["ok"] is True
    assert isinstance(stats["by_category"], dict)
    assert isinstance(stats["by_status"], dict)
    assert isinstance(stats["by_assertion_type"], dict)
    assert isinstance(stats["by_stability"], dict)
    assert isinstance(stats["integrity_ok"], bool)

    deleted = server.delete_memory(memory_id)
    _assert_keys(
        deleted,
        {"ok", "memory_id", "deleted", "hard", "already_deleted"},
        "delete response",
    )
    assert deleted["ok"] is True
    assert deleted["memory_id"] == memory_id
    assert deleted["deleted"] is True
    assert deleted["hard"] is False


def test_memory_mcp_error_response_contract(runtime, monkeypatch) -> None:
    monkeypatch.setattr(server, "get_runtime", lambda: runtime)

    response = server.accept_candidate("cand_missing", user_confirmed=False)

    _assert_keys(response, {"ok", "code", "error", "details"}, "error response")
    assert response["ok"] is False
    assert response["code"] == "conflict"
    assert isinstance(response["error"], str)
    assert isinstance(response["details"], dict)
