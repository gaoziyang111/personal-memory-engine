from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from evolution_test_utils import QUALITY_PROPOSAL_DESCRIPTION, QUALITY_PROPOSAL_RATIONALE

from memory_engine.config import Settings
from memory_engine.errors import ConflictError
from memory_engine.evolution.errors import EvolutionExecutionError
from memory_engine.evolution.runtime import EvolutionRuntime
from memory_engine.evolution.services.improvement_execution import ImprovementExecutionService

PATCH = """--- a/example.py
+++ b/example.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = 2
"""


def _git(project: Path, *args: str) -> None:
    result = subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def _setup(
    tmp_path: Path, *, patch_text: str = PATCH, target: str = "example.py"
) -> tuple[EvolutionRuntime, ImprovementExecutionService, str, str]:
    project = tmp_path / "project"
    project.mkdir()
    (project / target).parent.mkdir(parents=True, exist_ok=True)
    (project / target).write_text("VALUE = 1\n", encoding="utf-8")
    _git(project, "init")
    _git(project, "add", ".")
    _git(project, "commit", "-m", "baseline")
    runtime = EvolutionRuntime.create(
        Settings(
            data_dir=tmp_path / "memory",
            evolution_db_path=tmp_path / "evolution" / "evolution.db",
            project_root=project,
        )
    )
    runtime.database.migrate()
    recorded = runtime.recorder.record_experience(
        task_type="execution-test",
        task_summary="Approved execution fixture.",
        outcome="partial",
        failure_category="verification",
    )
    evaluation = runtime.evaluator.evaluate_experience(recorded.experience.experience_id)
    draft = runtime.proposals_service.create_draft(
        evaluation_id=evaluation.evaluation.evaluation_id,
        title="Execution fixture",
        description=QUALITY_PROPOSAL_DESCRIPTION,
        rationale=QUALITY_PROPOSAL_RATIONALE,
        patch_text=patch_text,
        affected_files=[target],
    ).proposal
    pending = runtime.proposals_service.submit_for_approval(draft.proposal_id)
    approved = runtime.approval_service.approve_proposal(
        pending.proposal_id,
        user_confirmed=True,
        expected_proposal_hash=pending.proposal_sha256,
        expected_patch_hash=pending.patch_sha256,
        reviewer="test-user",
        comment="Approved in isolated execution test.",
    )
    service = ImprovementExecutionService(
        runtime.proposals, runtime.approvals, project, tmp_path / "execution-backups"
    )
    return runtime, service, approved.proposal.proposal_id, approved.approval.approval_id


def test_execute_approved_proposal_applies_only_approved_file(tmp_path: Path) -> None:
    runtime, service, proposal_id, approval_id = _setup(tmp_path)
    proposal = runtime.proposals.get_proposal(proposal_id)
    project = Path(runtime.settings.project_root)
    result = service.execute(
        proposal_id,
        approval_id,
        expected_proposal_hash=proposal.proposal_sha256,
        expected_patch_hash=proposal.patch_sha256 or "",
        confirmation=f"EXECUTE {proposal_id}",
        test_command=[
            sys.executable,
            "-c",
            "from pathlib import Path; assert 'VALUE = 2' in Path('example.py').read_text()",
        ],
    )
    assert result["status"] == "passed"
    assert result["changed_files"] == ["example.py"]
    assert "VALUE = 2" in (project / "example.py").read_text(encoding="utf-8")
    assert Path(result["report_path"]).is_file()


def test_execution_requires_clean_worktree(tmp_path: Path) -> None:
    runtime, service, proposal_id, approval_id = _setup(tmp_path)
    proposal = runtime.proposals.get_proposal(proposal_id)
    project = Path(runtime.settings.project_root)
    (project / "unrelated.txt").write_text("user change\n", encoding="utf-8")
    with pytest.raises(EvolutionExecutionError):
        service.execute(
            proposal_id,
            approval_id,
            expected_proposal_hash=proposal.proposal_sha256,
            expected_patch_hash=proposal.patch_sha256 or "",
            confirmation=f"EXECUTE {proposal_id}",
            test_command=[sys.executable, "-c", "raise SystemExit(0)"],
        )


def test_failed_tests_roll_back_approved_file(tmp_path: Path) -> None:
    runtime, service, proposal_id, approval_id = _setup(tmp_path)
    proposal = runtime.proposals.get_proposal(proposal_id)
    project = Path(runtime.settings.project_root)
    with pytest.raises(EvolutionExecutionError):
        service.execute(
            proposal_id,
            approval_id,
            expected_proposal_hash=proposal.proposal_sha256,
            expected_patch_hash=proposal.patch_sha256 or "",
            confirmation=f"EXECUTE {proposal_id}",
            test_command=[sys.executable, "-c", "raise SystemExit(1)"],
        )
    assert "VALUE = 1" in (project / "example.py").read_text(encoding="utf-8")
    reports = list((tmp_path / "execution-backups").glob("*/execution-report.json"))
    assert reports
    assert '"status": "rolled_back"' in reports[0].read_text(encoding="utf-8")


def test_hash_mismatch_blocks_execution(tmp_path: Path) -> None:
    runtime, service, proposal_id, approval_id = _setup(tmp_path)
    proposal = runtime.proposals.get_proposal(proposal_id)
    with pytest.raises(ConflictError):
        service.execute(
            proposal_id,
            approval_id,
            expected_proposal_hash="0" * 64,
            expected_patch_hash=proposal.patch_sha256 or "",
            confirmation=f"EXECUTE {proposal_id}",
            test_command=[sys.executable, "-c", "raise SystemExit(0)"],
        )


def test_protected_memory_path_is_rejected(tmp_path: Path) -> None:
    protected = "src/memory_engine/core/memory_manager.py"
    patch = """--- a/src/memory_engine/core/memory_manager.py
+++ b/src/memory_engine/core/memory_manager.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = 2
"""
    runtime, service, proposal_id, approval_id = _setup(
        tmp_path, patch_text=patch, target=protected
    )
    proposal = runtime.proposals.get_proposal(proposal_id)
    with pytest.raises(EvolutionExecutionError):
        service.execute(
            proposal_id,
            approval_id,
            expected_proposal_hash=proposal.proposal_sha256,
            expected_patch_hash=proposal.patch_sha256 or "",
            confirmation=f"EXECUTE {proposal_id}",
            test_command=[sys.executable, "-c", "raise SystemExit(0)"],
        )
