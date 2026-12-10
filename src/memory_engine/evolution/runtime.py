from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings
from ..llm import LLMClient
from .backup import EvolutionBackupService
from .database import EvolutionDatabase
from .repositories import (
    ApprovalRepository,
    EvaluationRepository,
    ExperienceRepository,
    ProposalRepository,
)
from .services import ApprovalService, ExperienceRecorder, ProposalService, SelfEvaluator


@dataclass(frozen=True)
class EvolutionRuntime:
    """Evolution infrastructure container without Memory repository access."""

    settings: Settings
    database: EvolutionDatabase
    backup: EvolutionBackupService
    experiences: ExperienceRepository
    recorder: ExperienceRecorder
    evaluations: EvaluationRepository
    evaluator: SelfEvaluator
    proposals: ProposalRepository
    proposals_service: ProposalService
    approvals: ApprovalRepository
    approval_service: ApprovalService
    llm: LLMClient

    @classmethod
    def create(cls, settings: Settings | None = None) -> EvolutionRuntime:
        resolved = settings or Settings.from_env()
        database = EvolutionDatabase(resolved.evolution_db_path)
        experiences = ExperienceRepository(database)
        evaluations = EvaluationRepository(database)
        proposals = ProposalRepository(database)
        approvals = ApprovalRepository(database)
        llm = LLMClient(resolved)
        return cls(
            settings=resolved,
            database=database,
            backup=EvolutionBackupService(database),
            experiences=experiences,
            recorder=ExperienceRecorder(experiences),
            evaluations=evaluations,
            evaluator=SelfEvaluator(experiences, evaluations, llm),
            proposals=proposals,
            proposals_service=ProposalService(evaluations, proposals, resolved.project_root),
            approvals=approvals,
            approval_service=ApprovalService(proposals, approvals, resolved.project_root),
            llm=llm,
        )
