from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from ..models import Proposal


class ProposalQualityStatus(StrEnum):
    PASS = "PASS"
    NEEDS_REVISION = "NEEDS_REVISION"
    REJECTED = "REJECTED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class ProposalQualityResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ProposalQualityStatus
    hard_failures: list[str] = Field(default_factory=list)
    soft_warnings: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)


class ProposalQualityService:
    """Evaluate whether a Proposal is suitable for human review."""

    def assess(self, proposal: Proposal) -> ProposalQualityResult:
        text = f"{proposal.title}\n{proposal.description}\n{proposal.rationale}"
        lowered = text.lower()
        checks = {
            "problem_description": self._has_label(
                lowered, ("problem description", "problem", "issue")
            ),
            "evidence": self._has_label(lowered, ("evidence", "observed", "reproduction")),
            "evidence_specificity": self._has_specific_evidence(text),
            "root_cause": self._has_label(lowered, ("root cause", "caused by", "underlying cause")),
            "proposed_improvement": self._has_label(
                lowered,
                ("proposed improvement", "solution", "recommendation", "approach"),
            ),
            "expected_benefit": self._has_label(lowered, ("expected benefit", "benefit", "impact")),
            "risk_and_rollback": self._has_label(lowered, ("risk", "regression", "safety"))
            and self._has_label(
                lowered, ("rollback", "revert", "failure condition", "contingency")
            ),
            "validation_method": self._has_label(
                lowered,
                ("validation method", "validation", "test plan", "measure"),
            ),
            "acceptance_criteria": self._has_label(
                lowered,
                ("acceptance criteria", "success criteria", "threshold"),
            ),
        }
        hard_failures = [name for name, passed in checks.items() if not passed]
        soft_warnings: list[str] = []
        if proposal.patch_text is None and not proposal.affected_files:
            soft_warnings.append("no candidate patch or affected files recorded")
        if not re.search(r"\d", lowered):
            soft_warnings.append("no numeric metric or threshold found")
        if "improve code quality" in lowered and hard_failures:
            hard_failures.append("generic suggestion without specific evidence or plan")

        if not checks["problem_description"] or not checks["proposed_improvement"]:
            status = ProposalQualityStatus.REJECTED
        elif not checks["evidence"] or not checks["evidence_specificity"]:
            status = ProposalQualityStatus.INSUFFICIENT_EVIDENCE
        elif hard_failures:
            status = ProposalQualityStatus.NEEDS_REVISION
        else:
            status = ProposalQualityStatus.PASS

        findings = [
            f"hard check {name}: {'pass' if passed else 'fail'}" for name, passed in checks.items()
        ]
        findings.extend(f"warning: {warning}" for warning in soft_warnings)
        return ProposalQualityResult(
            status=status,
            hard_failures=sorted(set(hard_failures)),
            soft_warnings=soft_warnings,
            findings=findings,
        )

    @staticmethod
    def _has_label(text: str, labels: tuple[str, ...]) -> bool:
        return any(re.search(rf"(?i)\b{re.escape(label)}\b", text) for label in labels)

    @staticmethod
    def _has_specific_evidence(text: str) -> bool:
        match = re.search(
            r"(?is)\bevidence\b\s*:?\s*(.*?)(?=\n\s*(?:root cause|proposed improvement|expected benefit|potential risk|validation method|acceptance criteria|failure and rollback conditions)\b|\Z)",
            text,
        )
        evidence_text = match.group(1) if match else ""
        return bool(
            re.search(
                r"(?im)(pytest|verify_exit_code|test[_ -]|exit code|\b\d+(?:\.\d+)?\b|"
                r"\.py\b|work/|docs/)",
                evidence_text,
            )
        )
