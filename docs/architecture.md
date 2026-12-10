# Architecture

This document describes the Memory Engine. The experimental Evolution Engine is documented separately in [Evolution Architecture](architecture/evolution.md).

```text
Codex / Agent
    |
    | MCP stdio
    v
FastMCP server (15 tools)
    |
    +-- MemoryManager
    |   +-- MemoryCreate / update / delete / history
    |   +-- deterministic consolidation
    |   +-- Markdown projection
    |
    +-- ExtractionService
    |   +-- OpenAI-compatible JSON-mode LLM
    |   +-- evidence containment guard
    |   +-- local rule fallback
    |   +-- pending candidate review
    |
    +-- HybridRetriever
    |   +-- SQLite FTS5
    |   +-- bounded LIKE/CJK fallback
    |   +-- optional embeddings
    |   +-- importance + recency + context budget
    |
    +-- Storage
        +-- SQLite WAL / transactions / history / audit
        +-- FTS5 triggers
        +-- Markdown mirror
        +-- online backup and JSON export
```

## Write path

1. Validate content and reject credentials.
2. Normalize and hash content.
3. Check idempotency key and exact duplicate.
4. Run deterministic consolidation against active memories.
5. Supersede current same-subject state/goal only when rules permit.
6. Write memory, history and audit in one transaction.
7. Regenerate Markdown; SQLite write remains successful even if mirror generation fails.

## Extraction path

1. Send conversation to configured OpenAI-compatible model in JSON mode.
2. Validate JSON root and per-item schema with Pydantic.
3. Reject sensitive candidates.
4. Require evidence quote to exist in the original conversation after canonicalization.
5. Deduplicate against active memories and pending candidates.
6. Store only as pending.
7. Accept only after explicit user confirmation.

## Read path

1. FTS5 retrieves lexical candidates.
2. Bounded LIKE/CJK fallback fills tokenization gaps.
3. Optional embeddings add semantic candidates.
4. Score combines relevance, importance and exponential freshness.
5. Return or format only top-K within a character budget; update access timestamps.

## Failure behavior

- LLM outage: extraction falls back to deterministic explicit-statement rules; reads remain unaffected.
- Embedding outage: hybrid retrieval reports fallback reason and uses keyword results.
- SQLite write: transaction rollback on failure.
- Markdown failure: returns warning; database is canonical.
- Restore: checksum/integrity validation and pre-restore backup.
