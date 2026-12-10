from __future__ import annotations

import multiprocessing
from pathlib import Path

import pytest

from memory_engine.config import Settings
from memory_engine.errors import ConflictError
from memory_engine.evolution.database import EvolutionDatabase
from memory_engine.evolution.models import ApprovalDecision, ProposalStatus
from memory_engine.evolution.repositories import ApprovalRepository, ProposalRepository
from memory_engine.evolution.runtime import EvolutionRuntime
from memory_engine.evolution.services import ApprovalService


def _setup(tmp_path: Path) -> tuple[EvolutionRuntime, str]:
    project_root = tmp_path / "project"
    project_root.mkdir()
    runtime = EvolutionRuntime.create(
        Settings(
            data_dir=tmp_path / "memory",
            evolution_db_path=tmp_path / "evolution" / "evolution.db",
            project_root=project_root,
        )
    )
    runtime.database.migrate()
    experience = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="Approval service fixture.",
        outcome="partial",
        failure_category="verification",
    )
    evaluation = runtime.evaluator.evaluate_experience(experience.experience.experience_id)
    return runtime, evaluation.evaluation.evaluation_id


def _pending_proposal(
    runtime: EvolutionRuntime,
    evaluation_id: str,
    *,
    title: str = "Pending proposal",
    with_patch: bool = False,
):
    patch_text = None
    affected_files = None
    if with_patch:
        patch_text = "*** Begin Patch\n+new\n*** End Patch\n"
        affected_files = ["src/example.py"]
    proposal = runtime.proposals_service.create_draft(
        evaluation_id=evaluation_id,
        title=title,
        description=QUALITY_PROPOSAL_DESCRIPTION,
        rationale=QUALITY_PROPOSAL_RATIONALE,
        patch_text=patch_text,
        affected_files=affected_files,
    ).proposal
    return runtime.proposals_service.submit_for_approval(proposal.proposal_id)


def test_approve_proposal_records_history_and_updates_status(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)

    result = runtime.approval_service.approve_proposal(
        proposal.proposal_id,
        user_confirmed=True,
        expected_proposal_hash=proposal.proposal_sha256,
        expected_patch_hash=proposal.patch_sha256,
        reviewer="local-user",
        comment="Approved after review.",
    )

    assert result.approval.decision == ApprovalDecision.APPROVED
    assert result.proposal.status == ProposalStatus.APPROVED
    assert result.approval.comment == "Approved after review."
    assert runtime.approval_service.list_pending_proposals() == []
    assert runtime.approval_service.list_approvals(proposal_id=proposal.proposal_id) == [
        result.approval
    ]


def test_reject_proposal_records_reason_and_history(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)

    result = runtime.approval_service.reject_proposal(
        proposal.proposal_id,
        user_confirmed=True,
        expected_proposal_hash=proposal.proposal_sha256,
        expected_patch_hash=proposal.patch_sha256,
        reviewer="local-user",
        comment="Rejected because the patch is incomplete.",
    )

    assert result.approval.decision == ApprovalDecision.REJECTED
    assert result.proposal.status == ProposalStatus.REJECTED
    assert result.approval.comment == "Rejected because the patch is incomplete."


def test_patch_hash_must_match_for_approval(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id, with_patch=True)

    result = runtime.approval_service.approve_proposal(
        proposal.proposal_id,
        user_confirmed=True,
        expected_proposal_hash=proposal.proposal_sha256,
        expected_patch_hash=proposal.patch_sha256,
        reviewer="local-user",
    )

    assert result.proposal.status == ProposalStatus.APPROVED
    assert result.approval.patch_hash == proposal.patch_sha256


def test_confirmation_hash_and_status_checks_block_approval(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)

    with pytest.raises(ConflictError):
        runtime.approval_service.approve_proposal(
            proposal.proposal_id,
            user_confirmed=False,
            expected_proposal_hash=proposal.proposal_sha256,
        )
    with pytest.raises(ConflictError):
        runtime.approval_service.approve_proposal(
            proposal.proposal_id,
            user_confirmed=True,
            expected_proposal_hash="0" * 64,
        )

    withdrawn = runtime.proposals_service.withdraw_proposal(proposal.proposal_id)
    with pytest.raises(ConflictError):
        runtime.approval_service.approve_proposal(
            withdrawn.proposal_id,
            user_confirmed=True,
            expected_proposal_hash=withdrawn.proposal_sha256,
        )


def test_tampered_proposal_hash_blocks_approval(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)
    runtime.proposals.update_proposal(
        proposal.proposal_id,
        fields={"description": "Tampered after submission"},
    )

    with pytest.raises(ConflictError):
        runtime.approval_service.approve_proposal(
            proposal.proposal_id,
            user_confirmed=True,
            expected_proposal_hash=proposal.proposal_sha256,
        )
    assert runtime.proposals.get_proposal(proposal.proposal_id).status == "pending_approval"


def test_duplicate_approval_is_blocked(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)
    runtime.approval_service.approve_proposal(
        proposal.proposal_id,
        user_confirmed=True,
        expected_proposal_hash=proposal.proposal_sha256,
    )

    with pytest.raises(ConflictError):
        runtime.approval_service.approve_proposal(
            proposal.proposal_id,
            user_confirmed=True,
            expected_proposal_hash=proposal.proposal_sha256,
        )
    with pytest.raises(ConflictError):
        runtime.approval_service.reject_proposal(
            proposal.proposal_id,
            user_confirmed=True,
            expected_proposal_hash=proposal.proposal_sha256,
        )


def test_approval_insert_failure_rolls_back_status(tmp_path: Path, monkeypatch) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)

    def fail_insert(*args, **kwargs):
        raise RuntimeError("simulated approval insert failure")

    monkeypatch.setattr(runtime.approvals, "insert_approval", fail_insert)
    with pytest.raises(RuntimeError):
        runtime.approval_service.approve_proposal(
            proposal.proposal_id,
            user_confirmed=True,
            expected_proposal_hash=proposal.proposal_sha256,
        )

    assert runtime.proposals.get_proposal(proposal.proposal_id).status == "pending_approval"
    assert runtime.approvals.list_approvals(proposal_id=proposal.proposal_id) == []


def test_approval_history_persists_after_reload(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)
    result = runtime.approval_service.approve_proposal(
        proposal.proposal_id,
        user_confirmed=True,
        expected_proposal_hash=proposal.proposal_sha256,
        reviewer="local-user",
    )
    reloaded = EvolutionRuntime.create(runtime.settings)

    assert reloaded.approval_service.get_approval(result.approval.approval_id) == result.approval
    assert reloaded.proposals.get_proposal(proposal.proposal_id).status == "approved"


def _approval_worker(
    db_path: str,
    project_root: str,
    proposal_id: str,
    proposal_hash: str,
    start_event,
    result_queue,
) -> None:
    try:
        start_event.wait(10)
        database = EvolutionDatabase(Path(db_path), timeout_seconds=5.0)
        service = ApprovalService(
            ProposalRepository(database),
            ApprovalRepository(database),
            Path(project_root),
        )
        result = service.approve_proposal(
            proposal_id,
            user_confirmed=True,
            expected_proposal_hash=proposal_hash,
            reviewer="local-user",
        )
        result_queue.put({"ok": True, "approval_id": result.approval.approval_id})
    except Exception as exc:  # pragma: no cover - surfaced through the queue
        result_queue.put({"ok": False, "type": type(exc).__name__, "error": str(exc)})


def _join_processes(processes, timeout: float = 15.0) -> None:
    for process in processes:
        process.join(timeout)
        if process.is_alive():
            process.terminate()
            process.join(5)


def test_concurrent_approvals_have_single_consistent_decision(tmp_path: Path) -> None:
    runtime, evaluation_id = _setup(tmp_path)
    proposal = _pending_proposal(runtime, evaluation_id)
    context = multiprocessing.get_context("spawn")
    start_event = context.Event()
    result_queue = context.Queue()
    processes = [
        context.Process(
            target=_approval_worker,
            args=(
                str(runtime.database.path),
                str(runtime.settings.project_root),
                proposal.proposal_id,
                proposal.proposal_sha256,
                start_event,
                result_queue,
            ),
        )
        for _ in range(2)
    ]
    try:
        for process in processes:
            process.start()
        start_event.set()
        results = [result_queue.get(timeout=20) for _ in processes]
    finally:
        _join_processes(processes)

    assert sum(1 for result in results if result["ok"]) == 1
    assert runtime.proposals.get_proposal(proposal.proposal_id).status == "approved"
    assert len(runtime.approvals.list_approvals(proposal_id=proposal.proposal_id)) == 1


from evolution_test_utils import QUALITY_PROPOSAL_DESCRIPTION, QUALITY_PROPOSAL_RATIONALE
