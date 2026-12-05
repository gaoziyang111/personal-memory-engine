from __future__ import annotations

import logging

from ..config import Settings
from ..models import MemoryCategory, SearchResponse, SearchResult
from ..storage import MemoryRepository
from .keyword import KeywordRetriever
from .semantic import SemanticRetriever

logger = logging.getLogger(__name__)


class HybridRetriever:
    def __init__(
        self,
        repository: MemoryRepository,
        settings: Settings,
        keyword: KeywordRetriever | None = None,
        semantic: SemanticRetriever | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.keyword = keyword or KeywordRetriever(repository, settings)
        self.semantic = semantic or SemanticRetriever(repository, settings)

    def search(
        self,
        query: str,
        *,
        category: MemoryCategory | None = None,
        tags: list[str] | None = None,
        top_k: int = 8,
    ) -> SearchResponse:
        top_k = max(1, min(top_k, 50))
        keyword_results = self.keyword.search(
            query, category=category, tags=tags, top_k=max(top_k * 3, top_k), touch=False
        )
        semantic_results: list[SearchResult] = []
        fallback_reason = None
        if self.semantic.configured:
            try:
                semantic_results = self.semantic.search(
                    query, category=category, tags=tags, top_k=max(top_k * 3, top_k)
                )
            except Exception as exc:
                logger.warning("semantic retrieval failed; using keyword fallback: %s", exc)
                fallback_reason = f"semantic retrieval failed: {exc}"
        else:
            fallback_reason = "embedding provider is not configured; keyword retrieval used"

        merged: dict[str, SearchResult] = {}
        for result in keyword_results:
            merged[result.memory.memory_id] = result.model_copy(deep=True)
        for result in semantic_results:
            existing = merged.get(result.memory.memory_id)
            if existing:
                existing.semantic_score = result.semantic_score
                existing.score = round(
                    0.70 * existing.lexical_score + 0.30 * result.semantic_score, 6
                )
                if "embedding" not in existing.matched_by:
                    existing.matched_by.append("embedding")
            else:
                result.score = round(0.30 * result.semantic_score, 6)
                merged[result.memory.memory_id] = result
        results = sorted(
            merged.values(), key=lambda item: (item.score, item.memory.importance), reverse=True
        )[:top_k]
        self.repository.mark_accessed([result.memory.memory_id for result in results])
        mode = "hybrid" if semantic_results else "keyword"
        return SearchResponse(
            query=query,
            mode=mode,
            fallback_reason=fallback_reason,
            count=len(results),
            results=results,
        )
