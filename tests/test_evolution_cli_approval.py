from __future__ import annotations

import builtins
import json
import sys
from pathlib import Path

from memory_engine.cli import main
from memory_engine.config import Settings
from memory_engine.evolution.runtime import EvolutionRuntime


class FakeTTY:
    def __init__(self, interactive: bool) -> None:
        self.interactive = interactive

    def isatty(self) -> bool:
        return self.interactive

    def read(self, *args, **kwargs) -> str:
        return ""

    def readline(self, *args, **kwargs) -> str:
        return ""


def _pending_proposal(tmp_path: Path) -> tuple[Settings, str]:
    project_root = tmp_path / "project"
    project_root.mkdir()
    settings = Settings(
        data_dir=tmp_path / "data",
        project_root=project_root,
    )
    runtime = EvolutionRuntime.create(settings)
    runtime.database.migrate()
    experience = runtime.recorder.record_experience(
        task_type="coding",
        task_summary="CLI approval fixture.",
        outcome="partial",
        failure_category="verification",
    )
    evaluation = runtime.evaluator.evaluate_experience(experience.experience.experience_id)
    proposal = runtime.proposals_service.create_draft(
        evaluation_id=evaluation.evaluation.evaluation_id,
        title="CLI proposal",
        description=QUALITY_PROPOSAL_DESCRIPTION,
        rationale=QUALITY_PROPOSAL_RATIONALE,
    ).proposal
    proposal = runtime.proposals_service.submit_for_approval(proposal.proposal_id)
    return settings, proposal.proposal_id


def _approval_args(settings: Settings, proposal_id: str, action: str = "approve") -> list[str]:
    runtime = EvolutionRuntime.create(settings)
    proposal = runtime.proposals.get_proposal(proposal_id)
    return [
        "--data-dir",
        str(settings.data_dir),
        "evolution",
        action,
        proposal_id,
        "--proposal-hash",
        proposal.proposal_sha256,
        "--reviewer",
        "local-user",
        "--comment",
        "CLI decision.",
    ]


def test_non_interactive_cli_approval_is_rejected(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    settings, proposal_id = _pending_proposal(tmp_path)
    monkeypatch.setenv("PME_PROJECT_ROOT", str(settings.project_root))
    monkeypatch.setattr(sys, "stdin", FakeTTY(False))

    result = main(_approval_args(settings, proposal_id))

    assert result == 2
    assert "interactive terminal" in capsys.readouterr().err
    runtime = EvolutionRuntime.create(settings)
    assert runtime.proposals.get_proposal(proposal_id).status == "pending_approval"


def test_interactive_cli_approval_updates_proposal_and_history(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    settings, proposal_id = _pending_proposal(tmp_path)
    monkeypatch.setenv("PME_PROJECT_ROOT", str(settings.project_root))
    monkeypatch.setattr(sys, "stdin", FakeTTY(True))
    monkeypatch.setattr(builtins, "input", lambda prompt: f"APPROVE {proposal_id}")

    result = main(_approval_args(settings, proposal_id))

    assert result == 0
    output = json.loads(capsys.readouterr().out)
    assert output["proposal"]["status"] == "approved"
    runtime = EvolutionRuntime.create(settings)
    assert runtime.proposals.get_proposal(proposal_id).status == "approved"
    assert len(runtime.approvals.list_approvals(proposal_id=proposal_id)) == 1
    assert not settings.db_path.exists()


def test_cli_pending_show_and_reject_history_are_available(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    settings, proposal_id = _pending_proposal(tmp_path)
    monkeypatch.setenv("PME_PROJECT_ROOT", str(settings.project_root))
    monkeypatch.setattr(sys, "stdin", FakeTTY(True))
    monkeypatch.setattr(builtins, "input", lambda prompt: f"REJECT {proposal_id}")

    assert main(["--data-dir", str(settings.data_dir), "evolution", "pending"]) == 0
    pending = json.loads(capsys.readouterr().out)
    assert [item["proposal_id"] for item in pending] == [proposal_id]

    assert (
        main(
            [
                "--data-dir",
                str(settings.data_dir),
                "evolution",
                "show",
                proposal_id,
            ]
        )
        == 0
    )
    shown = json.loads(capsys.readouterr().out)
    assert shown["proposal_id"] == proposal_id
    assert shown["status"] == "pending_approval"

    assert main(_approval_args(settings, proposal_id, action="reject")) == 0
    rejected = json.loads(capsys.readouterr().out)
    assert rejected["proposal"]["status"] == "rejected"

    assert main(["--data-dir", str(settings.data_dir), "evolution", "history", proposal_id]) == 0
    history = json.loads(capsys.readouterr().out)
    assert len(history) == 1
    assert history[0]["decision"] == "rejected"
    assert history[0]["comment"] == "CLI decision."


from evolution_test_utils import QUALITY_PROPOSAL_DESCRIPTION, QUALITY_PROPOSAL_RATIONALE
