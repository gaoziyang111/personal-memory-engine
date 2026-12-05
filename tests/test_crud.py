from __future__ import annotations

from memory_engine.config import Settings
from memory_engine.models import MemoryCreate, MemoryStatus, MemoryUpdate
from memory_engine.runtime import Runtime


def test_crud_filters_history_and_restart_persistence(runtime):
    result = runtime.manager.create_memory(
        MemoryCreate(
            content="I prefer concise technical explanations.",
            category="profile",
            tags=["preference", "communication"],
            importance=0.8,
            confidence=0.95,
            subject="communication-style",
        )
    )
    memory_id = result.memory.memory_id
    assert result.created is True
    assert result.markdown_synced is True
    assert (runtime.settings.markdown_dir / "profile.md").read_text(encoding="utf-8").find(
        "concise technical"
    ) >= 0

    listed = runtime.manager.list_memories(category="profile", tags=["preference"])
    assert [item.memory_id for item in listed] == [memory_id]

    updated = runtime.manager.update_memory(
        memory_id,
        MemoryUpdate(
            content="I prefer concise, example-driven technical explanations.", expected_version=1
        ),
    )
    assert updated.version == 2
    history = runtime.manager.get_history(memory_id)
    assert [entry.operation for entry in history] == ["update", "create"]

    restarted = Runtime.create(Settings(data_dir=runtime.settings.data_dir))
    persisted = restarted.manager.get_memory(memory_id)
    assert persisted.content.startswith("I prefer concise")


def test_duplicate_write_is_idempotent(runtime):
    request = MemoryCreate(
        content="I use Python for automation.",
        category="state",
        tags=["python"],
        importance=0.6,
        subject="automation-stack",
    )
    first = runtime.manager.create_memory(request)
    second = runtime.manager.create_memory(
        request.model_copy(update={"tags": ["automation"], "importance": 0.9})
    )
    assert first.created is True
    assert second.created is False
    assert second.memory.memory_id == first.memory.memory_id
    assert set(second.memory.tags) == {"python", "automation"}
    assert runtime.manager.get_stats()["active_total"] == 1


def test_soft_delete_removes_fts_and_requires_confirmation_for_hard_delete(runtime):
    created = runtime.manager.create_memory(
        MemoryCreate(content="Project Atlas uses SQLite.", category="episodic", tags=["atlas"])
    )
    memory_id = created.memory.memory_id
    deleted = runtime.manager.delete_memory(memory_id)
    assert deleted["already_deleted"] is False
    assert runtime.retriever.search("Atlas SQLite").count == 0
    assert runtime.manager.get_memory(memory_id).status == MemoryStatus.DELETED

    try:
        runtime.manager.delete_memory(memory_id, hard=True, confirmation="wrong")
    except Exception as exc:
        assert "confirmation" in str(exc)
    else:
        raise AssertionError("hard delete should be protected")

    result = runtime.manager.delete_memory(memory_id, hard=True, confirmation=memory_id)
    assert result["hard"] is True
    try:
        runtime.manager.get_memory(memory_id)
    except Exception as exc:
        assert "not found" in str(exc)
    else:
        raise AssertionError("hard-deleted memory should be gone")
