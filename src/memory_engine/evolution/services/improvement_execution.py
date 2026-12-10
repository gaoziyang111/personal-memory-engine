from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...errors import ConflictError
from ..errors import EvolutionExecutionError
from ..models import ApprovalDecision, ProposalStatus, compute_patch_hash, compute_proposal_hash
from ..patch_policy import validate_patch_text
from ..repositories import ApprovalRepository, ProposalRepository

PROTECTED_PREFIXES = (
    "src/memory_engine/storage/",
    "src/memory_engine/core/",
    "src/memory_engine/mcp_server/",
    "src/memory_engine/runtime.py",
    "src/memory_engine/evolution/migrations.py",
)


@dataclass(frozen=True)
class ExecutionPlan:
    proposal_id: str
    approval_id: str
    proposal_sha256: str
    patch_sha256: str
    affected_files: tuple[str, ...]
    patch_text: str


class ImprovementExecutionService:
    """Apply only a hash-bound, human-approved proposal in a clean worktree."""

    def __init__(
        self,
        proposal_repository: ProposalRepository,
        approval_repository: ApprovalRepository,
        project_root: Path,
        backup_root: Path,
    ) -> None:
        self.proposal_repository = proposal_repository
        self.approval_repository = approval_repository
        self.project_root = Path(project_root).expanduser().resolve()
        self.backup_root = Path(backup_root).expanduser().resolve()

    def plan(
        self,
        proposal_id: str,
        approval_id: str,
        *,
        expected_proposal_hash: str,
        expected_patch_hash: str,
    ) -> ExecutionPlan:
        proposal = self.proposal_repository.get_proposal(proposal_id)
        approval = self.approval_repository.get_approval(approval_id)
        if proposal.status != ProposalStatus.APPROVED:
            raise ConflictError(
                "only approved proposals can be executed",
                details={"proposal_id": proposal_id, "status": proposal.status.value},
            )
        if approval.decision != ApprovalDecision.APPROVED or approval.proposal_id != proposal_id:
            raise ConflictError("approval does not authorize this proposal")
        if (
            approval.proposal_hash != expected_proposal_hash
            or approval.patch_hash != expected_patch_hash
            or proposal.proposal_sha256 != expected_proposal_hash
            or proposal.patch_sha256 != expected_patch_hash
        ):
            raise ConflictError("approval or proposal hash binding is invalid")
        if proposal.patch_text is None or not proposal.affected_files:
            raise EvolutionExecutionError(
                "approved proposal has no candidate patch or affected files"
            )
        normalized = validate_patch_text(
            proposal.patch_text, proposal.affected_files, self.project_root
        )
        if tuple(normalized) != tuple(proposal.affected_files):
            raise EvolutionExecutionError("patch paths do not match the approved affected files")
        for path in normalized:
            if path in PROTECTED_PREFIXES or any(
                path.startswith(prefix) for prefix in PROTECTED_PREFIXES
            ):
                raise EvolutionExecutionError(
                    "proposal targets a protected Memory or migration path", details={"path": path}
                )
        actual_patch_hash = compute_patch_hash(proposal.patch_text, normalized)
        actual_proposal_hash = compute_proposal_hash(
            evaluation_id=proposal.evaluation_id,
            title=proposal.title,
            description=proposal.description,
            rationale=proposal.rationale,
            patch_sha256=actual_patch_hash,
            affected_files=normalized,
        )
        if (
            actual_patch_hash != expected_patch_hash
            or actual_proposal_hash != expected_proposal_hash
        ):
            raise ConflictError("proposal content changed after approval")
        self._assert_clean_worktree()
        return ExecutionPlan(
            proposal_id,
            approval_id,
            actual_proposal_hash,
            actual_patch_hash or "",
            tuple(normalized),
            proposal.patch_text,
        )

    def execute(
        self,
        proposal_id: str,
        approval_id: str,
        *,
        expected_proposal_hash: str,
        expected_patch_hash: str,
        confirmation: str,
        test_command: list[str],
    ) -> dict[str, Any]:
        if confirmation != f"EXECUTE {proposal_id}":
            raise EvolutionExecutionError(
                "execution requires the exact proposal-specific confirmation phrase"
            )
        if not test_command:
            raise EvolutionExecutionError("execution requires an explicit test command")
        plan = self.plan(
            proposal_id,
            approval_id,
            expected_proposal_hash=expected_proposal_hash,
            expected_patch_hash=expected_patch_hash,
        )
        backup_dir = self.backup_root / f"{proposal_id}-{uuid.uuid4().hex[:12]}"
        backup_dir.mkdir(parents=True, exist_ok=False)
        backups = self._backup_files(plan.affected_files, backup_dir)
        report = {
            "proposal_id": plan.proposal_id,
            "approval_id": plan.approval_id,
            "proposal_sha256": plan.proposal_sha256,
            "patch_sha256": plan.patch_sha256,
            "affected_files": list(plan.affected_files),
            "backup_directory": str(backup_dir),
            "test_command": test_command,
            "status": "applying",
        }
        self._write_report(backup_dir, report)
        apply_result = self._git(["apply", "--whitespace=nowarn", "-"], input_text=plan.patch_text)
        if apply_result.returncode != 0:
            self._rollback_files(backups, backup_dir)
            report.update(
                {"status": "failed", "rolled_back": True, "apply_error": apply_result.stderr}
            )
            self._write_report(backup_dir, report)
            raise EvolutionExecutionError(
                "git apply rejected the approved patch", details={"stderr": apply_result.stderr}
            )
        changed = self._changed_paths()
        if set(changed) != set(plan.affected_files):
            self._rollback_files(backups, backup_dir)
            report.update({"status": "failed", "rolled_back": True, "changed_files": changed})
            self._write_report(backup_dir, report)
            raise EvolutionExecutionError(
                "execution changed files outside the approved scope",
                details={"changed": changed, "approved": list(plan.affected_files)},
            )
        test_result = self._run_tests(test_command)
        report.update(
            {
                "changed_files": changed,
                "test_exit_code": test_result.returncode,
                "test_stdout": test_result.stdout,
                "test_stderr": test_result.stderr,
                "status": "passed" if test_result.returncode == 0 else "rolled_back",
                "rolled_back": test_result.returncode != 0,
            }
        )
        if test_result.returncode != 0:
            self._rollback_files(backups, backup_dir)
        report_path = self._write_report(backup_dir, report)
        if test_result.returncode != 0:
            raise EvolutionExecutionError(
                "approved patch failed tests and was rolled back",
                details={"report": str(report_path), "test_exit_code": test_result.returncode},
            )
        return {**report, "report_path": str(report_path)}

    def _assert_clean_worktree(self) -> None:
        result = self._git(["status", "--porcelain=v1", "--untracked-files=all"])
        if result.returncode != 0 or result.stdout.strip():
            raise EvolutionExecutionError(
                "project worktree is not clean",
                details={"status": result.stdout, "stderr": result.stderr},
            )

    def _git(
        self, args: list[str], *, input_text: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=self.project_root,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def _run_tests(self, command: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            command, cwd=self.project_root, capture_output=True, text=True, timeout=120, check=False
        )

    def _changed_paths(self) -> list[str]:
        result = self._git(["status", "--porcelain=v1", "--untracked-files=all"])
        if result.returncode != 0:
            raise EvolutionExecutionError(
                "unable to inspect changed files", details={"stderr": result.stderr}
            )
        paths = []
        for line in result.stdout.splitlines():
            path = line[3:].strip()
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            paths.append(path)
        return sorted(paths)

    def _backup_files(self, paths: tuple[str, ...], backup_dir: Path) -> dict[str, dict[str, Any]]:
        backups: dict[str, dict[str, Any]] = {}
        for relative in paths:
            source = (self.project_root / relative).resolve()
            try:
                source.relative_to(self.project_root)
            except ValueError as exc:
                raise EvolutionExecutionError(
                    "approved path escapes project root", details={"path": relative}
                ) from exc
            destination = backup_dir / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if source.exists():
                shutil.copy2(source, destination)
                backups[relative] = {
                    "exists": True,
                    "sha256": _sha256(source),
                    "backup": str(destination),
                }
            else:
                backups[relative] = {"exists": False, "sha256": None, "backup": str(destination)}
        self._write_manifest(backup_dir, backups)
        return backups

    def _rollback_files(self, backups: dict[str, dict[str, Any]], backup_dir: Path) -> None:
        for relative, metadata in backups.items():
            target = (self.project_root / relative).resolve()
            try:
                target.relative_to(self.project_root)
            except ValueError as exc:
                raise EvolutionExecutionError(
                    "rollback path escapes project root", details={"path": relative}
                ) from exc
            if metadata["exists"]:
                source = Path(metadata["backup"])
                if not source.is_file() or _sha256(source) != metadata["sha256"]:
                    raise EvolutionExecutionError(
                        "rollback backup is missing or corrupted", details={"path": relative}
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            elif target.exists():
                target.unlink()
        self._write_manifest(backup_dir / "rollback", backups)

    def _write_manifest(self, directory: Path, backups: dict[str, dict[str, Any]]) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "manifest.json").write_text(
            json.dumps(backups, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def _write_report(self, backup_dir: Path, report: dict[str, Any]) -> Path:
        path = backup_dir / "execution-report.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
