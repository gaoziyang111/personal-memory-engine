from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .config import Settings
from .errors import MemoryEngineError
from .evolution.cli import add_evolution_parser, handle_evolution_command
from .models import MemoryCategory, MemoryCreate, MemoryUpdate
from .runtime import Runtime


def _json(value: Any) -> str:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    return json.dumps(value, ensure_ascii=False, indent=2)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="personal-memory", description="Local personal memory engine"
    )
    parser.add_argument("--data-dir", help="override PME_DATA_DIR")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="initialize database and Markdown mirror")
    sub.add_parser("stats", help="show memory statistics")
    sub.add_parser("sync", help="rebuild Markdown projection")

    search = sub.add_parser("search", help="search active memories")
    search.add_argument("query")
    search.add_argument("--category", choices=["profile", "goal", "state", "episodic"])
    search.add_argument("--tags", nargs="*", default=[])
    search.add_argument("--top-k", type=int, default=8)
    search.add_argument("--json", action="store_true")

    list_cmd = sub.add_parser("list", help="list memories")
    list_cmd.add_argument("--category", choices=["profile", "goal", "state", "episodic"])
    list_cmd.add_argument("--status", choices=["active", "superseded", "deleted"], default="active")
    list_cmd.add_argument("--limit", type=int, default=100)

    create = sub.add_parser("create", help="save a memory explicitly")
    create.add_argument("content")
    create.add_argument("category", choices=["profile", "goal", "state", "episodic"])
    create.add_argument("--tag", action="append", default=[])
    create.add_argument("--importance", type=float, default=0.6)
    create.add_argument("--confidence", type=float, default=0.9)
    create.add_argument("--subject")
    create.add_argument("--project")
    create.add_argument("--source", default="cli")

    update = sub.add_parser("update", help="update a memory")
    update.add_argument("memory_id")
    update.add_argument("--content")
    update.add_argument("--importance", type=float)
    update.add_argument("--confidence", type=float)
    update.add_argument("--expected-version", type=int)

    delete = sub.add_parser("delete", help="soft-delete a memory")
    delete.add_argument("memory_id")
    delete.add_argument("--hard", action="store_true")
    delete.add_argument("--confirmation")

    history = sub.add_parser("history", help="show memory history")
    history.add_argument("memory_id")

    backup = sub.add_parser("backup", help="create a database + Markdown backup")
    backup.add_argument("--label")

    restore = sub.add_parser("restore", help="restore a backup (requires --confirmation RESTORE)")
    restore.add_argument("backup_path")
    restore.add_argument("--confirmation", required=True)

    export = sub.add_parser("export", help="export structured JSON")
    export.add_argument("path", nargs="?")
    add_evolution_parser(sub)
    return parser


def _settings(args: argparse.Namespace) -> Settings:
    settings = Settings.from_env()
    if args.data_dir:
        settings = Settings(
            data_dir=settings.data_dir,
            db_path=settings.db_path,
            markdown_dir=settings.markdown_dir,
            backup_dir=settings.backup_dir,
            llm_base_url=settings.llm_base_url,
            llm_api_key=settings.llm_api_key,
            llm_model=settings.llm_model,
            llm_json_mode=settings.llm_json_mode,
            llm_timeout_seconds=settings.llm_timeout_seconds,
            embedding_enabled=settings.embedding_enabled,
            embedding_base_url=settings.embedding_base_url,
            embedding_api_key=settings.embedding_api_key,
            embedding_model=settings.embedding_model,
            similarity_threshold=settings.similarity_threshold,
            recency_half_life_days=settings.recency_half_life_days,
            max_context_chars=settings.max_context_chars,
            log_level=settings.log_level,
        )
        # An explicit --data-dir intentionally relocates all default subpaths.
        settings = Settings.from_env(
            {
                "PME_DATA_DIR": args.data_dir,
                "PME_PROJECT_ROOT": str(settings.project_root),
                "PME_LLM_BASE_URL": settings.llm_base_url or "",
                "PME_LLM_API_KEY": settings.llm_api_key or "",
                "PME_LLM_MODEL": settings.llm_model,
                "PME_EMBEDDING_ENABLED": str(settings.embedding_enabled).lower(),
                "PME_EMBEDDING_BASE_URL": settings.embedding_base_url or "",
                "PME_EMBEDDING_API_KEY": settings.embedding_api_key or "",
                "PME_EMBEDDING_MODEL": settings.embedding_model or "",
            }
        )
    return settings


def _runtime(args: argparse.Namespace) -> Runtime:
    return Runtime.create(_settings(args))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        settings = _settings(args)
        if args.command == "evolution":
            return handle_evolution_command(args, settings)
        runtime = Runtime.create(settings)
        if args.command == "init":
            print(
                _json(
                    {
                        "ok": True,
                        "data_dir": str(runtime.settings.data_dir),
                        **runtime.manager.get_stats(),
                    }
                )
            )
        elif args.command == "stats":
            print(_json({"ok": True, **runtime.manager.get_stats()}))
        elif args.command == "sync":
            print(_json({"ok": True, **runtime.manager.sync_markdown()}))
        elif args.command == "search":
            response = runtime.retriever.search(
                args.query,
                category=MemoryCategory.parse(args.category) if args.category else None,
                tags=args.tags,
                top_k=args.top_k,
            )
            if args.json:
                print(_json(response))
            else:
                print(f"mode={response.mode} count={response.count}")
                for result in response.results:
                    memory = result.memory
                    print(
                        f"- [{memory.category.value}] {memory.content} "
                        f"(score={result.score:.3f}, importance={memory.importance:.2f}, id={memory.memory_id})"
                    )
        elif args.command == "list":
            memories = runtime.manager.list_memories(
                category=args.category, status=args.status, limit=args.limit
            )
            print(_json(memories))
        elif args.command == "create":
            result = runtime.manager.create_memory(
                MemoryCreate(
                    content=args.content,
                    category=args.category,
                    tags=args.tag,
                    importance=args.importance,
                    confidence=args.confidence,
                    subject=args.subject,
                    project=args.project,
                    source=args.source,
                ),
                actor="cli",
            )
            print(_json(result))
        elif args.command == "update":
            result = runtime.manager.update_memory(
                args.memory_id,
                MemoryUpdate(
                    content=args.content,
                    importance=args.importance,
                    confidence=args.confidence,
                    expected_version=args.expected_version,
                ),
                actor="cli",
            )
            print(_json(result))
        elif args.command == "delete":
            result = runtime.manager.delete_memory(
                args.memory_id, hard=args.hard, confirmation=args.confirmation, actor="cli"
            )
            print(_json(result))
        elif args.command == "history":
            print(_json(runtime.manager.get_history(args.memory_id)))
        elif args.command == "backup":
            path = runtime.backup.create_backup(label=args.label)
            print(_json({"ok": True, "backup": str(path)}))
        elif args.command == "restore":
            result = runtime.backup.restore_backup(args.backup_path, confirmation=args.confirmation)
            print(_json({"ok": True, **result}))
        elif args.command == "export":
            path = runtime.backup.export_json(args.path)
            print(_json({"ok": True, "export": str(path)}))
        return 0
    except MemoryEngineError as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        print(
            json.dumps({"ok": False, "code": "unexpected_error", "error": str(exc)}),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
