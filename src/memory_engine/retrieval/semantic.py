from __future__ import annotations

import math

from ..config import Settings
from ..llm import EmbeddingClient
from ..models import MemoryCategory, MemoryStatus, SearchResult
from ..storage import MemoryRepository
from ..text import normalize_text


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


class SemanticRetriever:
    def __init__(
        self,
        repository: MemoryRepository,
        settings: Settings,
        embeddings: EmbeddingClient | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.embeddings = embeddings or EmbeddingClient(settings)

    @property
    def configured(self) -> bool:
        return self.embeddings.configured

    def search(
        self,
        query: str,
        *,
        category: MemoryCategory | None = None,
        tags: list[str] | None = None,
        top_k: int = 8,
    ) -> list[SearchResult]:
        if not self.configured:
            return []
        model = self.settings.embedding_model or ""
        self.ensure_index()
        indexed = self.repository.get_embeddings(model)
        if not indexed:
            return []
        query_vector = self.embeddings.embed([normalize_text(query)])[0]
        wanted_tags = {tag.lower() for tag in tags or []}
        results: list[SearchResult] = []
        for memory, vector in indexed:
            if category and memory.category != category:
                continue
            if wanted_tags and not wanted_tags.issubset({tag.lower() for tag in memory.tags}):
                continue
            similarity = max(0.0, _cosine(query_vector, vector))
            if similarity < 0.05:
                continue
            results.append(
                SearchResult(
                    memory=memory,
                    score=round(similarity, 6),
                    semantic_score=round(similarity, 6),
                    matched_by=["embedding"],
                )
            )
        results.sort(key=lambda item: item.score, reverse=True)
        return results[: max(1, min(top_k, 50))]

    def ensure_index(self) -> None:
        if not self.configured:
            return
        model = self.settings.embedding_model or ""
        existing = {memory.memory_id for memory, _ in self.repository.get_embeddings(model)}
        missing = [
            memory
            for memory in self.repository.list_memories(status=MemoryStatus.ACTIVE, limit=5000)
            if memory.memory_id not in existing
        ]
        if not missing:
            return
        texts = [
            normalize_text(" ".join([memory.content, " ".join(memory.tags), memory.subject or ""]))
            for memory in missing
        ]
        vectors = self.embeddings.embed(texts)
        for memory, vector in zip(missing, vectors, strict=True):
            self.repository.upsert_embedding(memory.memory_id, model, vector)
