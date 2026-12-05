from __future__ import annotations

import math
import re
import sqlite3
from datetime import UTC, datetime

from ..config import Settings
from ..models import Memory, MemoryCategory, MemoryStatus, SearchResult, parse_utc
from ..storage import MemoryRepository
from ..text import content_terms, normalize_text


def _query_terms(query: str) -> set[str]:
    normalized = normalize_text(query)
    terms = {term for term in re.findall(r"[a-z0-9_+#.-]{2,}", normalized)}
    for segment in re.findall(r"[\u3400-\u9fff]+", normalized):
        if 2 <= len(segment) <= 10:
            terms.add(segment)
        terms.update(segment[i : i + 2] for i in range(max(0, len(segment) - 1)))
    return {term for term in terms if term.strip()}


def _fts_query(terms: set[str]) -> str:
    escaped = [f'"{term.replace(chr(34), "")}"' for term in sorted(terms, key=len, reverse=True)]
    return " OR ".join(escaped)


def _memory_from_row(row: sqlite3.Row) -> Memory:
    import json

    return Memory(
        memory_id=row["memory_id"],
        category=MemoryCategory(row["category"]),
        content=row["content"],
        tags=json.loads(row["tags_json"]),
        importance=float(row["importance"]),
        confidence=float(row["confidence"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        last_accessed_at=row["last_accessed_at"],
        source=row["source"],
        status=MemoryStatus(row["status"]),
        version=int(row["version"]),
        subject=row["subject"],
        project=row["project"],
        metadata=json.loads(row["metadata_json"]),
        deleted_at=row["deleted_at"],
    )


class KeywordRetriever:
    def __init__(self, repository: MemoryRepository, settings: Settings) -> None:
        self.repository = repository
        self.settings = settings
        self.database = repository.database

    def search(
        self,
        query: str,
        *,
        category: MemoryCategory | None = None,
        tags: list[str] | None = None,
        top_k: int = 8,
        touch: bool = True,
    ) -> list[SearchResult]:
        top_k = max(1, min(top_k, 50))
        terms = _query_terms(query)
        if not terms:
            memories = self.repository.list_memories(
                category=category, status=MemoryStatus.ACTIVE, tags=tags, limit=top_k
            )
            results = [
                SearchResult(
                    memory=memory,
                    score=round(0.25 + 0.5 * memory.importance, 6),
                    matched_by=["browse"],
                )
                for memory in memories
            ]
            if touch:
                self.repository.mark_accessed([result.memory.memory_id for result in results])
            return results

        fts_hits: dict[str, float] = {}
        with self.database.connect() as connection:
            category_sql = " AND m.category = ?" if category else ""
            params: list[object] = [_fts_query(terms)]
            if category:
                params.append(category.value)
            params.append(max(top_k * 8, 40))
            try:
                rows = connection.execute(
                    f"""
                    SELECT m.*, bm25(memory_fts, 5.0, 2.0, 3.0) AS rank
                    FROM memory_fts JOIN memories m ON m.memory_id = memory_fts.memory_id
                    WHERE memory_fts MATCH ? AND m.status = 'active'{category_sql}
                    ORDER BY rank LIMIT ?
                    """,
                    params,
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
        for row in rows:
            fts_hits[row["memory_id"]] = float(row["rank"])

        # FTS5 tokenization is word-based. CJK text and punctuation-heavy queries need
        # a deterministic LIKE candidate scan, which is still bounded and local.
        with self.database.connect() as connection:
            clauses: list[str] = ["status = 'active'"]
            params = []
            if category:
                clauses.append("category = ?")
                params.append(category.value)
            like_parts = []
            for term in sorted(terms, key=len, reverse=True)[:16]:
                like_parts.extend(
                    ["content LIKE ?", "tags_json LIKE ?", "coalesce(subject, '') LIKE ?"]
                )
                params.extend([f"%{term}%"] * 3)
            if like_parts:
                clauses.append("(" + " OR ".join(like_parts) + ")")
            params.append(1000)
            sql_rows = connection.execute(
                f"SELECT * FROM memories WHERE {' AND '.join(clauses)} ORDER BY importance DESC, updated_at DESC LIMIT ?",
                params,
            ).fetchall()
        candidates = {row["memory_id"]: _memory_from_row(row) for row in rows}
        candidates.update({row["memory_id"]: _memory_from_row(row) for row in sql_rows})
        if len(candidates) < top_k:
            for memory in self.repository.list_memories(
                category=category, status=MemoryStatus.ACTIVE, limit=200
            ):
                candidates.setdefault(memory.memory_id, memory)

        wanted_tags = {tag.lower() for tag in tags or []}
        scored: list[SearchResult] = []
        for memory_id, memory in candidates.items():
            if wanted_tags and not wanted_tags.issubset({tag.lower() for tag in memory.tags}):
                continue
            haystack = " ".join(
                [memory.content, " ".join(memory.tags), memory.subject or "", memory.project or ""]
            )
            memory_terms = content_terms(haystack)
            overlap = len(terms & memory_terms) / max(1, len(terms))
            phrase_match = normalize_text(query) in normalize_text(haystack)
            fts_hit = memory_id in fts_hits
            lexical_raw = min(
                1.0, 0.58 * overlap + (0.25 if phrase_match else 0.0) + (0.17 if fts_hit else 0.0)
            )
            if lexical_raw <= 0:
                continue
            importance_factor = 0.65 + 0.35 * memory.importance
            recency_factor = self._recency_factor(memory.updated_at)
            score = lexical_raw * importance_factor * recency_factor
            matched_by = ["fts5"] if fts_hit else []
            if overlap > 0 or phrase_match:
                matched_by.append("lexical")
            scored.append(
                SearchResult(
                    memory=memory,
                    score=round(score, 6),
                    lexical_score=round(lexical_raw, 6),
                    matched_by=matched_by or ["lexical"],
                )
            )

        scored.sort(key=lambda result: (result.score, result.memory.importance), reverse=True)
        results = scored[:top_k]
        if touch:
            self.repository.mark_accessed([result.memory.memory_id for result in results])
        return results

    def _recency_factor(self, updated_at: str) -> float:
        timestamp = parse_utc(updated_at)
        if timestamp is None:
            return 0.8
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        age_days = max(0.0, (datetime.now(UTC) - timestamp).total_seconds() / 86400)
        half_life = max(1.0, self.settings.recency_half_life_days)
        freshness = math.exp(-math.log(2) * age_days / half_life)
        return 0.75 + 0.25 * freshness
