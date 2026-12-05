from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..models import Memory, MemoryCategory
from ..text import claim_similarity, jaccard_similarity, normalize_text


class DecisionType(StrEnum):
    KEEP = "keep"
    MERGE = "merge"
    SUPERSEDE = "supersede"
    CONFLICT_PENDING = "conflict_pending"


@dataclass(frozen=True)
class ConsolidationDecision:
    decision: DecisionType
    existing: Memory | None = None
    similarity: float = 0.0
    reason: str = ""


class ConsolidationService:
    """Deterministic candidate/update rules; LLM analysis is never trusted as storage authority."""

    def __init__(self, similarity_threshold: float = 0.86) -> None:
        self.similarity_threshold = similarity_threshold

    def evaluate(
        self,
        *,
        new_content: str,
        new_category: MemoryCategory,
        new_confidence: float,
        new_subject: str | None,
        existing: list[Memory],
    ) -> ConsolidationDecision:
        same_category = [memory for memory in existing if memory.category == new_category]
        if not same_category:
            return ConsolidationDecision(DecisionType.KEEP, reason="no same-category memory")

        normalized_new = normalize_text(new_content)
        ranked = sorted(
            (
                (
                    max(
                        jaccard_similarity(new_content, memory.content),
                        claim_similarity(new_content, memory.content),
                    ),
                    memory,
                )
                for memory in same_category
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )
        similarity, best = ranked[0]

        if normalized_new == normalize_text(best.content):
            return ConsolidationDecision(
                DecisionType.MERGE,
                existing=best,
                similarity=1.0,
                reason="normalized duplicate",
            )

        same_subject = [
            memory
            for memory in same_category
            if new_subject
            and memory.subject
            and normalize_text(memory.subject) == normalize_text(new_subject)
        ]
        # Very close paraphrases should merge rather than create a new current record.
        if similarity >= max(0.90, self.similarity_threshold + 0.04):
            return ConsolidationDecision(
                DecisionType.MERGE,
                existing=best,
                similarity=similarity,
                reason="near-identical paraphrase",
            )

        # Episodes are historical events, not mutable current state. Multiple events may
        # legitimately share a project/subject and must coexist.
        if same_subject and new_category != MemoryCategory.EPISODIC:
            current = max(same_subject, key=lambda item: item.updated_at)
            if new_confidence + 0.02 < current.confidence:
                return ConsolidationDecision(
                    DecisionType.CONFLICT_PENDING,
                    existing=current,
                    similarity=similarity,
                    reason="newer assertion has lower confidence; preserve current record",
                )
            return ConsolidationDecision(
                DecisionType.SUPERSEDE,
                existing=current,
                similarity=similarity,
                reason="same subject/category has newer explicit information",
            )

        if similarity >= self.similarity_threshold:
            return ConsolidationDecision(
                DecisionType.MERGE,
                existing=best,
                similarity=similarity,
                reason="high lexical similarity",
            )
        return ConsolidationDecision(
            DecisionType.KEEP,
            existing=best,
            similarity=similarity,
            reason="distinct subject or insufficient similarity",
        )
