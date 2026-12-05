from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import (
    AssertionType,
    ExtractionCandidate,
    MemoryCategory,
    MemoryStability,
)
from ..text import infer_subject, normalize_text


@dataclass(frozen=True)
class QualityDecision:
    store: bool
    category: MemoryCategory
    assertion_type: AssertionType
    stability: MemoryStability
    quality_score: float
    uncertainty_reasons: tuple[str, ...]
    reason: str
    subject: str | None


class MemoryQualityGate:
    """Deterministic guard around model extraction.

    The model proposes; local rules decide whether a proposal is explicit,
    durable, non-transient and safe enough to enter the pending review queue.
    """

    def __init__(self, *, min_quality: float = 0.42) -> None:
        self.min_quality = min_quality

    def assess(
        self,
        candidate: ExtractionCandidate,
        *,
        conversation: str,
    ) -> QualityDecision:
        evidence = candidate.evidence_quote
        text = normalize_text(f"{candidate.content} {evidence}")
        reasons: list[str] = []

        if candidate.assertion_type == AssertionType.MODEL_INFERENCE:
            return QualityDecision(
                store=False,
                category=candidate.category,
                assertion_type=AssertionType.MODEL_INFERENCE,
                stability=MemoryStability.TRANSIENT,
                quality_score=0.0,
                uncertainty_reasons=("model_inference",),
                reason="candidate was explicitly marked as model inference",
                subject=None,
            )
        if self._evidence_is_assistant(conversation, evidence):
            return QualityDecision(
                store=False,
                category=candidate.category,
                assertion_type=AssertionType.MODEL_INFERENCE,
                stability=MemoryStability.TRANSIENT,
                quality_score=0.0,
                uncertainty_reasons=("assistant_speculation",),
                reason="evidence comes from an assistant/model line, not the user",
                subject=None,
            )

        assertion_type = self._infer_assertion_type(text, candidate.assertion_type)
        stability = self._infer_stability(text, assertion_type, candidate.stability)
        category = self._infer_category(candidate.category, assertion_type)
        explicit_user_voice = self._has_explicit_user_voice(
            evidence
        ) or self._evidence_is_user_role(conversation, evidence)
        uncertain_language = self._has_uncertain_language(text)
        question = self._is_question(evidence)
        one_off_activity = self._is_one_off_activity(text)
        important_event = self._is_important_event(text)
        hypothetical = self._is_hypothetical(text)

        if not explicit_user_voice:
            reasons.append("no_explicit_user_voice")
        if uncertain_language:
            reasons.append("uncertain_language")
        if candidate.confidence < 0.75:
            reasons.append("low_model_confidence")
        if candidate.uncertain:
            reasons.append("model_marked_uncertain")
        if category != candidate.category:
            reasons.append(f"category_reclassified:{candidate.category.value}->{category.value}")

        quality = self._score(
            explicit_user_voice=explicit_user_voice,
            stability=stability,
            assertion_type=assertion_type,
            confidence=candidate.confidence,
            importance=candidate.importance,
            content=candidate.content,
            uncertain=bool(reasons),
        )

        # Facts about the future or about the user's identity should never be
        # promoted from a question or an assistant proposal.
        if not explicit_user_voice:
            return QualityDecision(
                store=False,
                category=category,
                assertion_type=assertion_type,
                stability=stability,
                quality_score=round(min(quality, 0.3), 4),
                uncertainty_reasons=tuple(dict.fromkeys(reasons)),
                reason="no explicit user assertion was found",
                subject=None,
            )

        if hypothetical:
            reasons.append("hypothetical_not_assertion")
            return QualityDecision(
                store=False,
                category=category,
                assertion_type=assertion_type,
                stability=MemoryStability.TRANSIENT,
                quality_score=round(min(quality, 0.3), 4),
                uncertainty_reasons=tuple(dict.fromkeys(reasons)),
                reason="hypothetical statement is not a current user fact or plan",
                subject=None,
            )

        if question:
            reasons.append("question_not_assertion")
            return QualityDecision(
                store=False,
                category=category,
                assertion_type=assertion_type,
                stability=MemoryStability.TRANSIENT,
                quality_score=round(min(quality, 0.25), 4),
                uncertainty_reasons=tuple(dict.fromkeys(reasons)),
                reason="questions are not user assertions",
                subject=None,
            )

        # A one-off activity is not long-term memory unless it contains a decision,
        # conclusion or reusable lesson.
        if one_off_activity and not important_event:
            reasons.append("one_off_activity")
            return QualityDecision(
                store=False,
                category=category,
                assertion_type=assertion_type,
                stability=MemoryStability.TRANSIENT,
                quality_score=round(min(quality, 0.35), 4),
                uncertainty_reasons=tuple(dict.fromkeys(reasons)),
                reason="one-off activity has no durable value",
                subject=None,
            )

        should_store = quality >= self.min_quality or (explicit_user_voice and uncertain_language)
        if (
            stability == MemoryStability.TRANSIENT
            and assertion_type != AssertionType.EPISODIC_EVENT
        ):
            should_store = False
            reasons.append("transient_information")

        subject = infer_subject(
            category=category.value,
            assertion_type=assertion_type.value,
            content=candidate.content,
            tags=candidate.tags,
            explicit_subject=candidate.subject,
            project=candidate.project,
        )
        decision_reason = (
            "explicit durable assertion" if should_store else "below local quality threshold"
        )
        return QualityDecision(
            store=should_store,
            category=category,
            assertion_type=assertion_type,
            stability=stability,
            quality_score=round(quality, 4),
            uncertainty_reasons=tuple(dict.fromkeys(reasons)),
            reason=decision_reason,
            subject=subject,
        )

    @staticmethod
    def _infer_assertion_type(text: str, model_hint: AssertionType) -> AssertionType:
        if re.search(r"\b(we|i)\s+(decided|concluded|chose|implemented|fixed|learned)\b", text):
            return AssertionType.EPISODIC_EVENT
        if re.search(r"(我们|我)?(决定|得出结论|结论是|选择了|实现了|修复了|学到了)", text):
            return AssertionType.EPISODIC_EVENT
        if re.search(r"\b(i|we)\s+(prefer|like|love|favorite|favourite)\b", text) or re.search(
            r"(我)?(更喜欢|喜欢|偏好|倾向于)", text
        ):
            return AssertionType.USER_PREFERENCE
        if re.search(r"\b(my|our|the user's)\s+(long[- ]term\s+)?goal\b", text) or re.search(
            r"(我的|长期)?目标|计划成为|打算成为|希望成为", text
        ):
            return AssertionType.USER_PLAN
        if re.search(
            r"\b(i\s+am|i'm|currently|right now)\s+(learning|studying|working on|building)\b",
            text,
        ) or re.search(r"(我正在|我在|目前正在|当前正在)(学习|开发|推进|研究)", text):
            return AssertionType.USER_STATE
        if re.search(r"\b(i|we)\s+(have|had|am|am a|work as)\b", text) or re.search(
            r"我是|我有|我的背景|我的职业", text
        ):
            return AssertionType.USER_FACT
        if model_hint in {
            AssertionType.USER_FACT,
            AssertionType.USER_PREFERENCE,
            AssertionType.USER_PLAN,
            AssertionType.USER_STATE,
            AssertionType.EPISODIC_EVENT,
        }:
            return model_hint
        return AssertionType.USER_FACT

    @staticmethod
    def _infer_stability(
        text: str, assertion_type: AssertionType, model_hint: MemoryStability
    ) -> MemoryStability:
        if assertion_type == AssertionType.USER_PREFERENCE:
            return MemoryStability.LONG_TERM
        if assertion_type == AssertionType.USER_PLAN:
            return MemoryStability.LONG_TERM
        if assertion_type == AssertionType.USER_STATE:
            return MemoryStability.CURRENT
        if assertion_type == AssertionType.EPISODIC_EVENT:
            if re.search(
                r"(decision|decided|conclusion|lesson|root cause|architecture|决定|结论|经验|原因|架构)",
                text,
            ):
                return MemoryStability.LONG_TERM
            if re.search(r"(today|yesterday|刚才|今天|昨天|临时|一次)", text):
                return MemoryStability.TRANSIENT
            return MemoryStability.UNKNOWN
        if re.search(r"(long[- ]term|always|usually|generally|长期|一直|通常|始终)", text):
            return MemoryStability.LONG_TERM
        if re.search(r"(currently|right now|at the moment|目前|当前|现在)", text):
            return MemoryStability.CURRENT
        if re.search(r"(today|yesterday|this morning|for \d+ hours|今天|昨天|刚才|这次)", text):
            return MemoryStability.TRANSIENT
        return model_hint

    @staticmethod
    def _infer_category(category: MemoryCategory, assertion_type: AssertionType) -> MemoryCategory:
        if assertion_type == AssertionType.USER_PREFERENCE:
            return MemoryCategory.PROFILE
        if assertion_type == AssertionType.USER_PLAN:
            return MemoryCategory.GOAL
        if assertion_type == AssertionType.USER_STATE:
            return MemoryCategory.STATE
        if assertion_type == AssertionType.EPISODIC_EVENT:
            return MemoryCategory.EPISODIC
        return category

    @staticmethod
    def _has_explicit_user_voice(evidence: str) -> bool:
        normalized = normalize_text(evidence)
        return bool(
            re.search(
                r"\b(i|i'm|i've|i'd|i'll|my|me|we|we're|we've|our)\b|(我|我的|本人|我们|咱们)",
                normalized,
            )
        )

    @staticmethod
    def _evidence_is_user_role(conversation: str, evidence: str) -> bool:
        fragment = normalize_text(evidence)[:80]
        if not fragment:
            return False
        for line in conversation.splitlines():
            normalized_line = normalize_text(line)
            if fragment in normalized_line and re.match(r"^(user|用户)\s*[:：]", normalized_line):
                return True
        return False

    @staticmethod
    def _has_uncertain_language(text: str) -> bool:
        return bool(
            re.search(
                r"\b(maybe|perhaps|possibly|probably|might|could|not sure|unsure|considering|"
                r"i think|haven't decided|have not decided|tentative)\b|"
                r"(可能|也许|或许|大概|估计|不确定|还没决定|尚未决定|考虑|暂且| tentative)",
                text,
            )
        )

    @staticmethod
    def _is_question(evidence: str) -> bool:
        normalized = normalize_text(evidence)
        return normalized.rstrip().endswith(("?", "？")) or bool(
            re.search(r"^(how|what|why|when|where|which|can|could|should|is|are)\b", normalized)
        )

    @staticmethod
    def _is_hypothetical(text: str) -> bool:
        return bool(
            re.search(
                r"^\s*(if\b|suppose\b|supposing\b|hypothetically\b)|"
                r"\bif\b.{0,120}\b(would|could)\b|"
                r"(如果|假如|要是).{0,100}(会|可能|就)",
                text,
            )
        )

    @staticmethod
    def _is_one_off_activity(text: str) -> bool:
        return bool(
            re.search(
                r"((studied|read|watched|practiced).{0,60}(today|yesterday|for \d+ (hours|minutes)))"
                r"|((今天|昨天|刚才).{0,30}(学习|看了|练习|读).{0,20}(小时|分钟|一次))",
                text,
            )
        )

    @staticmethod
    def _is_important_event(text: str) -> bool:
        return bool(
            re.search(
                r"\b(decision|decided|conclusion|lesson|root cause|architecture|reusable)\b|"
                r"(决定|结论|经验|原因|架构|可复用|根因)",
                text,
            )
        )

    @staticmethod
    def _evidence_is_assistant(conversation: str, evidence: str) -> bool:
        evidence_fragment = normalize_text(evidence)[:80]
        if not evidence_fragment:
            return False
        for line in conversation.splitlines():
            normalized_line = normalize_text(line)
            if (
                evidence_fragment
                and evidence_fragment in normalized_line
                and re.match(r"^(assistant|ai|model|助手|模型|系统)\s*[:：]", normalized_line)
            ):
                return True
        return False

    @staticmethod
    def _score(
        *,
        explicit_user_voice: bool,
        stability: MemoryStability,
        assertion_type: AssertionType,
        confidence: float,
        importance: float,
        content: str,
        uncertain: bool,
    ) -> float:
        evidence_score = 0.20
        explicit_score = 0.25 if explicit_user_voice else 0.05
        durability = {
            MemoryStability.LONG_TERM: 0.30,
            MemoryStability.CURRENT: 0.20,
            MemoryStability.TRANSIENT: 0.04,
            MemoryStability.UNKNOWN: 0.12,
        }[stability]
        specificity = 0.15 if len(content.strip()) >= 24 else 0.07
        model_signal = 0.10 * (0.65 * confidence + 0.35 * importance)
        type_bonus = (
            0.03
            if assertion_type
            in {
                AssertionType.USER_PREFERENCE,
                AssertionType.USER_PLAN,
                AssertionType.EPISODIC_EVENT,
            }
            else 0.0
        )
        uncertainty_penalty = 0.08 if uncertain else 0.0
        return min(
            1.0,
            max(
                0.0,
                evidence_score
                + explicit_score
                + durability
                + specificity
                + model_signal
                + type_bonus
                - uncertainty_penalty,
            ),
        )
