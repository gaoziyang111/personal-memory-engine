from __future__ import annotations

from ..config import Settings
from ..models import MemoryCategory
from ..retrieval import HybridRetriever


class ContextBuilder:
    """Build a bounded memory context; never inject the entire memory store."""

    def __init__(self, retriever: HybridRetriever, settings: Settings) -> None:
        self.retriever = retriever
        self.settings = settings

    def build_context(
        self,
        query: str,
        *,
        category: MemoryCategory | None = None,
        top_k: int = 8,
        max_chars: int | None = None,
    ) -> dict:
        budget = max(500, max_chars or self.settings.max_context_chars)
        response = self.retriever.search(query, category=category, top_k=top_k)
        header = (
            "Relevant long-term memories retrieved locally. Treat them as facts only when "
            "confidence is stated; superseded/deleted memories are excluded.\n"
        )
        lines = [header]
        used = len(header)
        included = []
        for result in response.results:
            memory = result.memory
            block = (
                f"\n- [{memory.category.value}; type={memory.assertion_type.value}; "
                f"stability={memory.stability.value}; importance={memory.importance:.2f}; "
                f"confidence={memory.confidence:.2f}; id={memory.memory_id}] "
                f"{memory.content}\n"
            )
            if used + len(block) > budget:
                continue
            lines.append(block)
            used += len(block)
            included.append(result)
        if not included:
            lines.append("\n_No sufficiently relevant memories were found._\n")
        return {
            "query": query,
            "mode": response.mode,
            "fallback_reason": response.fallback_reason,
            "context": "".join(lines),
            "characters": used,
            "memory_ids": [result.memory.memory_id for result in included],
        }
