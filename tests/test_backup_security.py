from __future__ import annotations

import json

from memory_engine.models import MemoryCreate


def test_sensitive_values_are_rejected(runtime):
    from memory_engine.errors import SensitiveContentError

    payloads = [
        ("My API key is sk-" + "a" * 32, "profile"),
        ("password=" + "ExampleOnlyPassword", "profile"),
        ("-----BEGIN " + "PRIVATE KEY-----", "episodic"),
    ]
    for content, category in payloads:
        try:
            runtime.manager.create_memory(MemoryCreate(content=content, category=category))
        except SensitiveContentError:
            pass
        else:
            raise AssertionError(f"sensitive content should be rejected: {content[:20]}")
    assert runtime.manager.get_stats()["active_total"] == 0


def test_backup_restore_and_export(runtime):
    created = runtime.manager.create_memory(
        MemoryCreate(
            content="Project backup test uses local SQLite.",
            category="episodic",
            tags=["backup"],
            subject="backup",
        )
    )
    backup_path = runtime.backup.create_backup()
    assert (backup_path / "manifest.json").is_file()
    assert (backup_path / "memory.db").is_file()
    runtime.manager.update_memory(created.memory.memory_id, {"content": "Changed after backup."})
    assert runtime.manager.get_memory(created.memory.memory_id).content == "Changed after backup."

    restored = runtime.backup.restore_backup(backup_path, confirmation="RESTORE")
    assert restored["integrity_ok"] is True
    assert (
        runtime.manager.get_memory(created.memory.memory_id).content
        == "Project backup test uses local SQLite."
    )

    export_path = runtime.backup.export_json()
    data = json.loads(export_path.read_text(encoding="utf-8"))
    assert len(data["memories"]) == 1
    assert data["schema_version"] == 1


def test_restore_requires_strong_confirmation(runtime):
    backup_path = runtime.backup.create_backup()
    try:
        runtime.backup.restore_backup(backup_path, confirmation="yes")
    except Exception as exc:
        assert "RESTORE" in str(exc)
    else:
        raise AssertionError("restore should require RESTORE confirmation")
