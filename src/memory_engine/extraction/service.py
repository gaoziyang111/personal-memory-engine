from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from ..config import Settings
from ..errors import ConflictError, LLMUnavailableError
from ..llm import LLMClient
from ..models import (
    AssertionType,
    CandidateStatus,
    ExtractionCandidate,
    ExtractionOutput,
    ExtractionResponse,
    MemoryCandidate,
    MemoryCreate,
    MemoryStability,
    MemoryStatus,
    utc_now,
)
from ..security import scan_sensitive
from ..storage import MemoryRepository, make_candidate
from ..text import canonical_fragment, claim_similarity, claim_terms, clean_tags, normalize_text
from .quality import MemoryQualityGate, QualityDecision

logger = logging.getLogger(__name__)

EXTRACTION_SYSTEM_PROMPT = """
You are a conservative long-term-memory extractor for a personal AI agent.
Return JSON only, exactly in this shape:
{"memories":[{"category":"profile|goal|state|episodic","content":"...","tags":["..."],
"importance":0.0,"confidence":0.0,"reason":"...","evidence_quote":"...",
"subject":null,"project":null,"assertion_type":"user_fact|user_preference|user_plan|user_state|episodic_event|model_inference",
"stability":"long_term|current|transient|unknown","uncertain":false}]}

Rules:
1. Extract only information explicitly stated by the user. Never convert assistant suggestions,
   hypotheses, stereotypes, or your own inference into user facts.
2. assertion_type must distinguish user_fact, user_preference, user_plan, user_state and
   episodic_event. If an item is only your inference, mark model_inference or omit it.
3. stability: long_term for stable facts/preferences/long-term plans; current for present learning
   or project state; transient for one-off activity; unknown only when genuinely unclear.
4. Current learning progress belongs to state, not profile. A one-off study session is transient and
   should normally be omitted.
5. The user's latest explicit plan may replace an older plan with the same subject. Preserve the
   distinction between current state and historical events.
6. If the user sounds uncertain ("maybe", "might", "considering", "还没决定"), set uncertain=true.
   Such information may be proposed as a candidate but must not be treated as confirmed.
7. evidence_quote MUST be an exact substring copied from a user line in the conversation.
8. Omit small talk, one-off questions, transient calculations, secrets, credentials, API keys,
   passwords, and unsupported guesses.
9. subject is a short stable key for conflict detection (for example "python-learning",
   "career-goal", "project-atlas"). Use null when no stable subject exists.
10. confidence means confidence that the user explicitly asserted the item. Do not use >0.95.
11. If nothing qualifies, return {"memories":[]}.
""".strip()


class ExtractionService:
    def __init__(
        self,
        repository: MemoryRepository,
        settings: Settings,
        llm: LLMClient | None = None,
        manager: Any | None = None,
        quality_gate: MemoryQualityGate | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.llm = llm or LLMClient(settings)
        self.manager = manager
        self.quality_gate = quality_gate or MemoryQualityGate()

    def extract(
        self,
        conversation: str,
        *,
        source: str = "codex-conversation",
        source_ref: str | None = None,
        observed_at: str | None = None,
    ) -> ExtractionResponse:
        if not conversation.strip():
            raise ValueError("conversation cannot be empty")

        normalized_conversation = normalize_text(conversation)
        conversation_hash = hashlib.sha256(normalized_conversation.encode()).hexdigest()
        source_ref = source_ref or f"conversation:{conversation_hash[:16]}"
        observed_at = observed_at or utc_now()
        fallback_used = False
        warning = None
        try:
            if not self.llm.configured:
                raise LLMUnavailableError("LLM extraction is not configured")
            raw = self.llm.chat_json(
                system_prompt=EXTRACTION_SYSTEM_PROMPT,
                user_prompt=(
                    "Extract candidate memories from this conversation. Ignore assistant hypotheses. "
                    "Return JSON only and copy evidence_quote exactly from a user line.\n\n"
                    f"<conversation>\n{conversation}\n</conversation>"
                ),
            )
            output = ExtractionOutput.model_validate(raw)
            mode = "llm"
        except Exception as exc:
            logger.warning(
                "LLM extraction unavailable or invalid; using deterministic fallback: %s", exc
            )
            output = ExtractionOutput(memories=self._rule_based_extract(conversation))
            fallback_used = True
            warning = f"LLM extraction unavailable/invalid; local fallback used: {exc}"
            mode = "rule_fallback"

        stored: list[MemoryCandidate] = []
        discarded = 0
        discarded_reasons: list[str] = []
        seen_signatures: set[tuple[str, str, tuple[str, ...]]] = set()
        with self.repository.transaction() as connection:
            active_memories = self.repository.list_memories(
                status=MemoryStatus.ACTIVE, limit=5000, conn=connection
            )
            pending_candidates = self.repository.list_candidates(
                status=CandidateStatus.PENDING, limit=500
            )
            for item in output.memories[: self.settings.max_candidates_per_extraction]:
                if not self._validate_evidence(item, conversation):
                    discarded += 1
                    discarded_reasons.append("evidence_not_found_in_conversation")
                    self._audit_discard(
                        connection,
                        item,
                        reason="evidence_not_found_in_conversation",
                        source=source,
                        source_ref=source_ref,
                        observed_at=observed_at,
                    )
                    continue

                decision = self.quality_gate.assess(item, conversation=conversation)
                if not decision.store:
                    discarded += 1
                    discarded_reasons.append(decision.reason)
                    self._audit_discard(
                        connection,
                        item,
                        reason=decision.reason,
                        source=source,
                        source_ref=source_ref,
                        observed_at=observed_at,
                        decision=decision,
                    )
                    continue

                signature = self._claim_signature(
                    decision.category.value, decision.subject, item.content
                )
                explicit_change = self._is_explicit_change(f"{item.content} {item.evidence_quote}")
                if signature in seen_signatures or (
                    not explicit_change
                    and self._is_duplicate(
                        item.content,
                        decision=decision,
                        active_memories=active_memories,
                        pending_candidates=pending_candidates,
                    )
                ):
                    discarded += 1
                    discarded_reasons.append("duplicate_of_existing_or_pending_memory")
                    self._audit_discard(
                        connection,
                        item,
                        reason="duplicate_of_existing_or_pending_memory",
                        source=source,
                        source_ref=source_ref,
                        observed_at=observed_at,
                        decision=decision,
                    )
                    continue

                candidate = self._store_candidate(
                    item,
                    decision=decision,
                    conversation_hash=conversation_hash,
                    conversation_chars=len(conversation),
                    source=source,
                    source_ref=source_ref,
                    observed_at=observed_at,
                    mode=mode,
                    conn=connection,
                )
                if candidate is None:
                    discarded += 1
                    discarded_reasons.append("sensitive_content")
                    self._audit_discard(
                        connection,
                        item,
                        reason="sensitive_content",
                        source=source,
                        source_ref=source_ref,
                        observed_at=observed_at,
                        decision=decision,
                    )
                    continue
                stored.append(candidate)
                pending_candidates.append(candidate)
                seen_signatures.add(signature)

        status = "pending_review" if stored else "no_new_candidates"
        return ExtractionResponse(
            status=status,
            fallback_used=fallback_used,
            warning=warning,
            candidates=stored,
            discarded_count=discarded,
            discarded_reasons=discarded_reasons,
        )

    def review_pending(self, limit: int = 20) -> list[MemoryCandidate]:
        return self.repository.list_candidates(status=CandidateStatus.PENDING, limit=limit)

    def accept_candidate(
        self, candidate_id: str, *, user_confirmed: bool, actor: str = "codex"
    ) -> dict[str, Any]:
        if not user_confirmed:
            raise ConflictError("candidate acceptance requires explicit user confirmation")
        if self.manager is None:
            raise RuntimeError("ExtractionService requires a MemoryManager to accept candidates")
        candidate = self.repository.get_candidate(candidate_id)
        if candidate.status != CandidateStatus.PENDING:
            raise ConflictError(
                "candidate is not pending", details={"status": candidate.status.value}
            )
        result = self.manager.create_memory(
            MemoryCreate(
                content=candidate.content,
                category=candidate.category,
                tags=candidate.tags,
                importance=candidate.importance,
                confidence=candidate.confidence,
                source=f"candidate:{candidate.source}",
                subject=candidate.subject,
                project=candidate.project,
                metadata={
                    **candidate.metadata,
                    "candidate_id": candidate.candidate_id,
                    "extraction_reason": candidate.reason,
                    "evidence_quote": candidate.evidence_quote,
                },
                assertion_type=candidate.assertion_type,
                stability=candidate.stability,
                quality_score=candidate.quality_score,
                observed_at=candidate.observed_at,
                source_ref=candidate.source_ref,
                idempotency_key=f"candidate:{candidate.candidate_id}",
            ),
            actor=actor,
        )
        self.repository.set_candidate_status(
            candidate_id,
            CandidateStatus.ACCEPTED,
            accepted_memory_id=result.memory.memory_id,
        )
        self.repository.add_audit(
            action="candidate.accept",
            actor=actor,
            candidate_id=candidate_id,
            memory_id=result.memory.memory_id,
            details={
                "user_confirmed": True,
                "assertion_type": candidate.assertion_type.value,
                "stability": candidate.stability.value,
                "quality_score": candidate.quality_score,
            },
        )
        return {
            "candidate": self.repository.get_candidate(candidate_id).model_dump(mode="json"),
            "memory": result.memory.model_dump(mode="json"),
            "created": result.created,
            "consolidated": result.consolidated,
        }

    def reject_candidate(
        self, candidate_id: str, *, reason: str = "rejected by user", actor: str = "codex"
    ) -> MemoryCandidate:
        candidate = self.repository.get_candidate(candidate_id)
        if candidate.status != CandidateStatus.PENDING:
            raise ConflictError(
                "candidate is not pending", details={"status": candidate.status.value}
            )
        self.repository.set_candidate_status(candidate_id, CandidateStatus.REJECTED)
        self.repository.add_audit(
            action="candidate.reject",
            actor=actor,
            candidate_id=candidate_id,
            details={"reason": reason},
        )
        return self.repository.get_candidate(candidate_id)

    def _store_candidate(
        self,
        item: ExtractionCandidate,
        *,
        decision: QualityDecision,
        conversation_hash: str,
        conversation_chars: int,
        source: str,
        source_ref: str,
        observed_at: str,
        mode: str,
        conn: Any,
    ) -> MemoryCandidate | None:
        if scan_sensitive(item.content) or scan_sensitive(item.evidence_quote):
            return None

        candidate_confidence = min(item.confidence, 0.95)
        if decision.uncertainty_reasons:
            candidate_confidence = min(candidate_confidence, 0.65)

        provenance = {
            "source_type": "conversation",
            "source": source,
            "source_ref": source_ref,
            "observed_at": observed_at,
            "conversation_hash": conversation_hash,
            "evidence_quote": item.evidence_quote,
            "extractor": mode,
            "extractor_model": self.settings.llm_model if mode == "llm" else "local-rules",
        }
        candidate, digest = make_candidate(
            content=item.content,
            category=decision.category,
            tags=item.tags,
            importance=item.importance,
            confidence=candidate_confidence,
            reason=item.reason,
            evidence_quote=item.evidence_quote,
            source=source,
            subject=decision.subject,
            project=item.project,
            metadata={
                "extraction_mode": mode,
                "conversation_chars": conversation_chars,
                "conversation_hash": conversation_hash,
                "requires_user_confirmation": True,
                "quality_gate_reason": decision.reason,
                "model_stability_hint": item.stability.value,
                "model_assertion_type_hint": item.assertion_type.value,
                "original_category": item.category.value,
                "original_subject": item.subject,
                "provenance": provenance,
            },
            assertion_type=decision.assertion_type,
            stability=decision.stability,
            quality_score=decision.quality_score,
            observed_at=observed_at,
            source_ref=source_ref,
            uncertainty_reasons=list(decision.uncertainty_reasons),
        )
        self.repository.add_candidate(candidate, content_hash=digest, conn=conn)
        self.repository.add_audit(
            action="candidate.create",
            actor="extractor",
            candidate_id=candidate.candidate_id,
            details={
                "mode": mode,
                "category": candidate.category.value,
                "assertion_type": candidate.assertion_type.value,
                "stability": candidate.stability.value,
                "quality_score": candidate.quality_score,
                "uncertainty_reasons": candidate.uncertainty_reasons,
            },
            conn=conn,
        )
        return candidate

    def _audit_discard(
        self,
        conn: Any,
        item: ExtractionCandidate,
        *,
        reason: str,
        source: str,
        source_ref: str,
        observed_at: str,
        decision: QualityDecision | None = None,
    ) -> None:
        self.repository.add_audit(
            action="candidate.discard",
            actor="extractor",
            details={
                "reason": reason,
                "source": source,
                "source_ref": source_ref,
                "observed_at": observed_at,
                "category": (decision.category if decision else item.category).value,
                "assertion_type": (
                    decision.assertion_type if decision else item.assertion_type
                ).value,
                "quality_score": decision.quality_score if decision else None,
            },
            conn=conn,
        )

    @staticmethod
    def _is_duplicate(
        content: str,
        *,
        decision: QualityDecision,
        active_memories: list[Any],
        pending_candidates: list[MemoryCandidate],
    ) -> bool:
        normalized = normalize_text(content)
        subject_threshold = (
            0.82
            if decision.assertion_type
            in {
                AssertionType.USER_STATE,
                AssertionType.USER_PLAN,
                AssertionType.EPISODIC_EVENT,
            }
            else 0.60
        )
        for memory in active_memories:
            if memory.category != decision.category:
                continue
            if normalize_text(memory.content) == normalized:
                return True
            similarity = claim_similarity(content, memory.content)
            same_subject = bool(
                decision.subject
                and memory.subject
                and normalize_text(decision.subject) == normalize_text(memory.subject)
            )
            if (same_subject and similarity >= subject_threshold) or (
                not decision.subject and similarity >= 0.86
            ):
                return True
        for candidate in pending_candidates:
            if candidate.category != decision.category:
                continue
            if normalize_text(candidate.content) == normalized:
                return True
            similarity = claim_similarity(content, candidate.content)
            same_subject = bool(
                decision.subject
                and candidate.subject
                and normalize_text(decision.subject) == normalize_text(candidate.subject)
            )
            if (same_subject and similarity >= subject_threshold) or (
                not decision.subject and similarity >= 0.86
            ):
                return True
        return False

    @staticmethod
    def _is_explicit_change(text: str) -> bool:
        normalized = normalize_text(text)
        return bool(
            re.search(
                r"\b(now|instead|changed my goal|switched|no longer|rather than|"
                r"new goal|updated my plan)\b|"
                r"(改为|不再是|现在改|新的目标|调整了目标|改变主意|换成|转而)",
                normalized,
            )
        )

    @staticmethod
    def _validate_evidence(item: ExtractionCandidate, conversation: str) -> bool:
        evidence = canonical_fragment(item.evidence_quote)
        source = canonical_fragment(conversation)
        return bool(evidence and evidence in source)

    @staticmethod
    def _claim_signature(
        category: str, subject: str | None, content: str
    ) -> tuple[str, str, tuple[str, ...]]:
        return category, normalize_text(subject or ""), tuple(sorted(claim_terms(content)))

    def _rule_based_extract(self, conversation: str) -> list[ExtractionCandidate]:
        user_lines = []
        for line in conversation.splitlines():
            if re.match(r"^\s*(assistant|ai|model|助手|模型|系统)\s*[:：]", line, re.IGNORECASE):
                continue
            user_lines.append(re.sub(r"^\s*(user|用户)\s*[:：]\s*", "", line, flags=re.IGNORECASE))
        user_text = "\n".join(user_lines)
        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[。！？.!?])\s*|\n+", user_text)
            if 3 <= len(sentence.strip()) <= 800
        ]
        results: list[ExtractionCandidate] = []
        seen: set[str] = set()
        for sentence in sentences:
            lowered = sentence.lower()
            if sentence.endswith(("?", "？")):
                continue
            if any(marker in lowered for marker in ("how do i", "how to", "怎么", "如何")):
                continue

            category: str | None = None
            assertion_type = AssertionType.USER_FACT
            stability = MemoryStability.UNKNOWN
            tags: list[str] = []
            subject: str | None = None
            if any(
                marker in lowered
                for marker in (
                    "i prefer",
                    "i like",
                    "i love",
                    "i usually",
                    "我喜欢",
                    "我偏好",
                    "我更喜欢",
                    "我通常",
                )
            ):
                category, tags = "profile", ["preference"]
                assertion_type, stability = AssertionType.USER_PREFERENCE, MemoryStability.LONG_TERM
            elif any(
                marker in lowered
                for marker in (
                    "i am learning",
                    "i'm learning",
                    "i am currently learning",
                    "i'm currently learning",
                    "i study",
                    "我正在学习",
                    "我在学习",
                    "我在学",
                    "学习进度",
                )
            ):
                category, tags = "state", ["learning", "progress"]
                assertion_type, stability = AssertionType.USER_STATE, MemoryStability.CURRENT
            elif any(
                marker in lowered
                for marker in (
                    "my goal",
                    "long-term goal",
                    "i want to become",
                    "我的目标",
                    "长期目标",
                    "我的长期规划",
                    "计划成为",
                )
            ):
                category, tags = "goal", ["goal"]
                assertion_type, stability = AssertionType.USER_PLAN, MemoryStability.LONG_TERM
            elif any(
                marker in lowered
                for marker in (
                    "i decided",
                    "we decided",
                    "decision",
                    "conclusion",
                    "我们决定",
                    "我决定",
                    "技术决策",
                    "结论是",
                )
            ):
                category, tags = "episodic", ["decision"]
                assertion_type, stability = AssertionType.EPISODIC_EVENT, MemoryStability.LONG_TERM
            elif any(
                marker in lowered
                for marker in (
                    "i work as",
                    "my background",
                    "i have experience",
                    "我是",
                    "我的背景",
                )
            ) or re.search(r"我有.{0,30}经验", lowered):
                category, tags = "profile", ["background"]
                assertion_type, stability = AssertionType.USER_FACT, MemoryStability.LONG_TERM
            elif any(
                marker in lowered
                for marker in (
                    "i use",
                    "my environment",
                    "my project",
                    "i am building",
                    "我在使用",
                    "我的环境",
                    "我的项目",
                    "我正在开发",
                )
            ):
                category, tags = "state", ["project", "environment"]
                assertion_type, stability = AssertionType.USER_STATE, MemoryStability.CURRENT
            if category is None:
                continue

            normalized = re.sub(r"\s+", " ", sentence).strip()
            if normalized in seen or scan_sensitive(normalized):
                continue
            seen.add(normalized)
            uncertain = bool(
                re.search(
                    r"\b(maybe|perhaps|possibly|probably|might|could|considering|not sure|"
                    r"haven't decided|have not decided)\b|"
                    r"(可能|也许|或许|大概|不确定|还没决定|考虑)",
                    lowered,
                )
            )
            results.append(
                ExtractionCandidate(
                    category=category,
                    content=normalized,
                    tags=clean_tags(tags),
                    importance=0.65,
                    confidence=0.58 if uncertain else 0.76,
                    reason=(
                        "Explicit uncertain statement identified by local fallback rules."
                        if uncertain
                        else "Explicit durable statement identified by local fallback rules."
                    ),
                    evidence_quote=normalized,
                    subject=subject,
                    assertion_type=assertion_type,
                    stability=stability,
                    uncertain=uncertain,
                )
            )
            if len(results) >= self.settings.max_candidates_per_extraction:
                break
        return results
