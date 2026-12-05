from __future__ import annotations

from memory_engine.errors import ConflictError
from memory_engine.models import MemoryCreate, MemoryStatus


def test_goal_change_supersedes_previous_current_goal(runtime):
    old = runtime.manager.create_memory(
        MemoryCreate(
            content="My long-term goal is to become a backend engineer.",
            category="goal",
            tags=["career"],
            importance=0.9,
            confidence=0.95,
            subject="career-goal",
        )
    )
    new = runtime.manager.create_memory(
        MemoryCreate(
            content="My long-term goal is to become an AI platform architect.",
            category="goal",
            tags=["career"],
            importance=0.9,
            confidence=0.95,
            subject="career-goal",
        )
    )
    assert new.replaced_memory_ids == [old.memory.memory_id]
    assert runtime.manager.get_memory(old.memory.memory_id).status == MemoryStatus.SUPERSEDED
    active_goals = runtime.manager.list_memories(category="goal")
    assert [memory.memory_id for memory in active_goals] == [new.memory.memory_id]
    assert any(
        entry.operation == "supersede"
        for entry in runtime.manager.get_history(old.memory.memory_id)
    )


def test_different_categories_never_overwrite_each_other(runtime):
    profile = runtime.manager.create_memory(
        MemoryCreate(
            content="Python is the user's strongest language.",
            category="profile",
            tags=["python"],
            subject="python",
            importance=0.8,
            confidence=0.9,
        )
    )
    state = runtime.manager.create_memory(
        MemoryCreate(
            content="The user is currently learning advanced Python concurrency.",
            category="state",
            tags=["learning", "python"],
            subject="python",
            importance=0.7,
            confidence=0.9,
        )
    )
    assert state.replaced_memory_ids == []
    assert runtime.manager.get_memory(profile.memory.memory_id).status == MemoryStatus.ACTIVE
    assert runtime.manager.get_memory(state.memory.memory_id).status == MemoryStatus.ACTIVE


def test_lower_confidence_conflict_is_rejected_without_overwrite(runtime):
    current = runtime.manager.create_memory(
        MemoryCreate(
            content="The project database is PostgreSQL.",
            category="state",
            tags=["database"],
            importance=0.8,
            confidence=0.95,
            subject="project-db",
        )
    )
    try:
        runtime.manager.create_memory(
            MemoryCreate(
                content="The project database is MySQL.",
                category="state",
                tags=["database"],
                importance=0.8,
                confidence=0.5,
                subject="project-db",
            )
        )
    except ConflictError:
        pass
    else:
        raise AssertionError("lower-confidence conflict should require review")
    assert runtime.manager.get_memory(current.memory.memory_id).status == MemoryStatus.ACTIVE
    assert runtime.manager.get_stats()["active_total"] == 1
