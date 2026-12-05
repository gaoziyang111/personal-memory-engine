from __future__ import annotations

from memory_engine.errors import ConflictError
from memory_engine.models import MemoryCreate, MemoryStatus, MemoryUpdate


def test_episodic_events_with_same_subject_coexist(runtime):
    first = runtime.manager.create_memory(
        MemoryCreate(
            content="Project Atlas selected SQLite for durable local storage.",
            category="episodic",
            tags=["atlas", "decision"],
            importance=0.8,
            confidence=0.95,
            subject="atlas",
            project="Atlas",
        )
    )
    second = runtime.manager.create_memory(
        MemoryCreate(
            content="Project Atlas fixed an FTS tokenizer bug in the CJK path.",
            category="episodic",
            tags=["atlas", "bugfix"],
            importance=0.7,
            confidence=0.95,
            subject="atlas",
            project="Atlas",
        )
    )
    assert second.replaced_memory_ids == []
    assert runtime.manager.get_memory(first.memory.memory_id).status == MemoryStatus.ACTIVE
    assert runtime.manager.get_memory(second.memory.memory_id).status == MemoryStatus.ACTIVE


def test_superseded_memory_cannot_be_resurrected_by_update(runtime):
    old = runtime.manager.create_memory(
        MemoryCreate(
            content="My current goal is a backend engineer role.",
            category="goal",
            tags=["career"],
            importance=0.9,
            confidence=0.95,
            subject="career-goal",
        )
    )
    replacement = runtime.manager.create_memory(
        MemoryCreate(
            content="My current goal is an AI platform architect role.",
            category="goal",
            tags=["career"],
            importance=0.9,
            confidence=0.95,
            subject="career-goal",
        )
    )
    assert replacement.replaced_memory_ids == [old.memory.memory_id]
    try:
        runtime.manager.update_memory(
            old.memory.memory_id,
            MemoryUpdate(content="My resurrected old goal."),
        )
    except ConflictError as exc:
        assert "superseded" in str(exc)
    else:
        raise AssertionError("superseded memory update should be rejected")
    assert runtime.manager.get_memory(old.memory.memory_id).status == MemoryStatus.SUPERSEDED
    assert [item.memory_id for item in runtime.manager.list_memories(category="goal")] == [
        replacement.memory.memory_id
    ]


def test_duplicate_merge_history_keeps_before_snapshot(runtime):
    first = runtime.manager.create_memory(
        MemoryCreate(
            content="I prefer concise reports.",
            category="profile",
            tags=["preference"],
            importance=0.6,
            confidence=0.9,
            subject="report-style",
        )
    )
    runtime.manager.create_memory(
        MemoryCreate(
            content="I prefer concise reports.",
            category="profile",
            tags=["writing"],
            importance=0.8,
            confidence=0.95,
            subject="report-style",
        )
    )
    history = runtime.manager.get_history(first.memory.memory_id)
    merge = next(entry for entry in history if entry.operation == "merge")
    assert merge.previous_snapshot is not None
    assert merge.snapshot is not None
    assert merge.previous_snapshot["version"] == 1
    assert merge.snapshot["version"] == 2
