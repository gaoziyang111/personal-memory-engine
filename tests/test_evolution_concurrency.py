from __future__ import annotations

import multiprocessing
import sqlite3
from pathlib import Path

import pytest

from memory_engine.evolution.database import EvolutionDatabase
from memory_engine.evolution.errors import EvolutionMigrationError
from memory_engine.evolution.migrations import EVOLUTION_MIGRATIONS, EvolutionMigration


def _migration_worker(path: str, start_event, result_queue) -> None:
    try:
        start_event.wait(10)
        result = EvolutionDatabase(Path(path), timeout_seconds=5.0).migrate()
        result_queue.put({"ok": True, **result})
    except Exception as exc:  # pragma: no cover - surfaced through the queue
        result_queue.put({"ok": False, "type": type(exc).__name__, "error": str(exc)})


def _status_worker(path: str, start_event, result_queue) -> None:
    try:
        start_event.wait(10)
        result = EvolutionDatabase(Path(path), timeout_seconds=5.0).status()
        result_queue.put({"ok": True, "status": result})
    except Exception as exc:  # pragma: no cover - surfaced through the queue
        result_queue.put({"ok": False, "type": type(exc).__name__, "error": str(exc)})


def _lock_worker(path: str, acquired_event, release_event, result_queue) -> None:
    connection = None
    try:
        connection = sqlite3.connect(path, timeout=5)
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("BEGIN IMMEDIATE")
        acquired_event.set()
        release_event.wait(10)
        connection.rollback()
        result_queue.put({"ok": True})
    except Exception as exc:  # pragma: no cover - surfaced through the queue
        result_queue.put({"ok": False, "type": type(exc).__name__, "error": str(exc)})
    finally:
        if connection is not None:
            connection.close()


def _working_v3() -> EvolutionMigration:
    return EvolutionMigration(
        revision=3,
        name="test-marker-v3",
        statements=(
            "CREATE TABLE evolution_test_marker (marker_id INTEGER PRIMARY KEY)",
            "INSERT INTO evolution_test_marker(marker_id) VALUES(1)",
        ),
    )


def _failing_v3() -> EvolutionMigration:
    return EvolutionMigration(
        revision=3,
        name="test-failing-v3",
        statements=(
            "CREATE TABLE evolution_rollback_probe (probe_id INTEGER PRIMARY KEY)",
            "THIS IS NOT VALID SQL",
        ),
    )


def _join_processes(processes, timeout: float = 15.0) -> None:
    for process in processes:
        process.join(timeout)
        if process.is_alive():
            process.terminate()
            process.join(5)


def test_two_processes_can_migrate_concurrently(tmp_path: Path) -> None:
    context = multiprocessing.get_context("spawn")
    path = str(tmp_path / "evolution.db")
    start_event = context.Event()
    result_queue = context.Queue()
    processes = [
        context.Process(target=_migration_worker, args=(path, start_event, result_queue))
        for _ in range(2)
    ]
    try:
        for process in processes:
            process.start()
        start_event.set()
        results = [result_queue.get(timeout=15) for _ in processes]
    finally:
        _join_processes(processes)

    assert all(result["ok"] for result in results), results
    assert sum(1 for result in results if result["changed"]) == 1
    status = EvolutionDatabase(Path(path)).status()
    assert status["ok"] is True
    assert status["current_version"] == 2
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 2


def test_status_can_read_during_concurrent_migration(tmp_path: Path) -> None:
    context = multiprocessing.get_context("spawn")
    path = str(tmp_path / "evolution.db")
    start_event = context.Event()
    result_queue = context.Queue()
    migration_process = context.Process(
        target=_migration_worker,
        args=(path, start_event, result_queue),
    )
    status_process = context.Process(
        target=_status_worker,
        args=(path, start_event, result_queue),
    )
    processes = [migration_process, status_process]
    try:
        for process in processes:
            process.start()
        start_event.set()
        results = [result_queue.get(timeout=15) for _ in processes]
    finally:
        _join_processes(processes)

    assert all(result["ok"] for result in results), results
    migration_result = next(result for result in results if "status" not in result)
    status_result = next(result for result in results if "status" in result)
    assert migration_result["changed"] is True
    assert status_result["status"]["ok"] is True
    assert status_result["status"]["current_version"] in {0, 1, 2}
    assert EvolutionDatabase(Path(path)).status()["current_version"] == 2


def test_process_lock_causes_migration_timeout_without_partial_change(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    EvolutionDatabase(path).migrate()
    registry = (*EVOLUTION_MIGRATIONS, _working_v3())

    context = multiprocessing.get_context("spawn")
    acquired_event = context.Event()
    release_event = context.Event()
    result_queue = context.Queue()
    lock_process = context.Process(
        target=_lock_worker,
        args=(str(path), acquired_event, release_event, result_queue),
    )
    try:
        lock_process.start()
        assert acquired_event.wait(10), "lock worker did not acquire the SQLite write lock"
        with pytest.raises(EvolutionMigrationError):
            EvolutionDatabase(path, timeout_seconds=0.05).migrate(
                migrations=registry,
                backup_before_migration=False,
            )
    finally:
        release_event.set()
        _join_processes([lock_process])
    assert result_queue.get(timeout=5)["ok"] is True

    status = EvolutionDatabase(path).status()
    assert status["ok"] is True
    assert status["current_version"] == 2
    with sqlite3.connect(path) as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM sqlite_master WHERE name = 'evolution_test_marker'"
            ).fetchone()[0]
            == 0
        )


def test_failed_migration_remains_readable_and_can_retry(tmp_path: Path) -> None:
    path = tmp_path / "evolution.db"
    database = EvolutionDatabase(path)
    database.migrate()

    with pytest.raises(EvolutionMigrationError):
        database.migrate(
            migrations=(*EVOLUTION_MIGRATIONS, _failing_v3()),
            backup_before_migration=False,
        )
    assert database.status()["ok"] is True
    assert database.status()["current_version"] == 2

    retry = database.migrate(migrations=(*EVOLUTION_MIGRATIONS, _working_v3()))
    assert retry["changed"] is True
    assert retry["applied_revisions"] == [3]
    status = database.status(migrations=(*EVOLUTION_MIGRATIONS, _working_v3()))
    assert status["ok"] is True
    assert status["current_version"] == 3
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT marker_id FROM evolution_test_marker").fetchone() == (1,)
