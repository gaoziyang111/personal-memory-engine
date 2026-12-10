from __future__ import annotations

import argparse
import json
import sys

from ..config import Settings
from ..errors import ProtectedOperationError
from .database import EvolutionDatabase
from .errors import EvolutionSchemaError
from .runtime import EvolutionRuntime
from .services.improvement_execution import ImprovementExecutionService


def add_evolution_parser(subparsers: argparse._SubParsersAction) -> None:
    evolution = subparsers.add_parser(
        "evolution",
        help="inspect, migrate and approve the independent Evolution database",
    )
    evolution_sub = evolution.add_subparsers(dest="evolution_command", required=True)

    evolution_sub.add_parser("status", help="show Evolution schema status without writing")

    migrate = evolution_sub.add_parser(
        "migrate",
        help="explicitly migrate the Evolution database",
    )
    migrate.add_argument("--target-version", type=int, default=None)

    pending = evolution_sub.add_parser("pending", help="list pending Proposals")
    pending.add_argument("--limit", type=int, default=100)

    show = evolution_sub.add_parser("show", help="show one Proposal")
    show.add_argument("proposal_id")

    history = evolution_sub.add_parser("history", help="show approval history")
    history.add_argument("proposal_id")
    history.add_argument("--limit", type=int, default=100)

    execute = evolution_sub.add_parser(
        "execute", help="execute an approved Proposal after explicit confirmation"
    )
    execute.add_argument("proposal_id")
    execute.add_argument("--approval-id", required=True)
    execute.add_argument("--proposal-hash", required=True)
    execute.add_argument("--patch-hash", required=True)
    execute.add_argument("--confirmation", required=True)
    execute.add_argument("--test-command", nargs="+", required=True)

    for action in ("approve", "reject"):
        decision = evolution_sub.add_parser(
            action,
            help=f"interactively {action} a pending Proposal",
        )
        decision.add_argument("proposal_id")
        decision.add_argument("--proposal-hash", required=True)
        decision.add_argument("--patch-hash", default=None)
        decision.add_argument("--reviewer", default="local-user")
        decision.add_argument("--comment", default="")


def handle_evolution_command(args: argparse.Namespace, settings: Settings) -> int:
    database = EvolutionDatabase(settings.evolution_db_path)
    if args.evolution_command == "status":
        result = database.status()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 2
    if args.evolution_command == "migrate":
        result = database.migrate(
            target_version=args.target_version,
            backup_dir=settings.evolution_backup_dir,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    runtime = _ready_runtime(settings)
    if args.evolution_command == "pending":
        proposals = runtime.approval_service.list_pending_proposals(limit=args.limit)
        print(
            json.dumps(
                [item.model_dump(mode="json") for item in proposals], ensure_ascii=False, indent=2
            )
        )
        return 0
    if args.evolution_command == "show":
        proposal = runtime.proposals_service.get_proposal(args.proposal_id)
        print(json.dumps(proposal.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 0
    if args.evolution_command == "history":
        approvals = runtime.approval_service.list_approvals(
            proposal_id=args.proposal_id,
            limit=args.limit,
        )
        print(
            json.dumps(
                [item.model_dump(mode="json") for item in approvals],
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.evolution_command == "execute":
        service = ImprovementExecutionService(
            runtime.proposals,
            runtime.approvals,
            settings.project_root,
            settings.evolution_backup_dir / "executions",
        )
        result = service.execute(
            args.proposal_id,
            args.approval_id,
            expected_proposal_hash=args.proposal_hash,
            expected_patch_hash=args.patch_hash,
            confirmation=args.confirmation,
            test_command=args.test_command,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.evolution_command in {"approve", "reject"}:
        _require_interactive_confirmation(args.evolution_command, args.proposal_id)
        if args.evolution_command == "approve":
            result = runtime.approval_service.approve_proposal(
                args.proposal_id,
                user_confirmed=True,
                expected_proposal_hash=args.proposal_hash,
                expected_patch_hash=args.patch_hash,
                reviewer=args.reviewer,
                comment=args.comment,
            )
        else:
            result = runtime.approval_service.reject_proposal(
                args.proposal_id,
                user_confirmed=True,
                expected_proposal_hash=args.proposal_hash,
                expected_patch_hash=args.patch_hash,
                reviewer=args.reviewer,
                comment=args.comment,
            )
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 0
    raise ValueError(f"unknown evolution command: {args.evolution_command}")


def _ready_runtime(settings: Settings) -> EvolutionRuntime:
    runtime = EvolutionRuntime.create(settings)
    status = runtime.database.status()
    if not status["ok"] or status["current_version"] != status["target_version"]:
        raise EvolutionSchemaError(
            "Evolution database is not ready; run personal-memory evolution migrate",
            details={
                "current_version": status["current_version"],
                "target_version": status["target_version"],
                "error": status["error"],
            },
        )
    return runtime


def _require_interactive_confirmation(action: str, proposal_id: str) -> None:
    if not sys.stdin.isatty():
        raise ProtectedOperationError(
            "Proposal decisions require an interactive terminal",
            details={"proposal_id": proposal_id},
        )
    expected = f"{action.upper()} {proposal_id}"
    entered = input(f"Type '{expected}' to confirm: ")
    if entered != expected:
        raise ProtectedOperationError(
            "Exact interactive confirmation was not provided",
            details={"proposal_id": proposal_id},
        )
