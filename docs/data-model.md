# Memory Data Model

## Primary table: `memories`

| Field | Type | Meaning |
|---|---|---|
| `memory_id` | TEXT PK | `mem_` + UUID4 |
| `category` | TEXT | `profile`, `goal`, `state`, `episodic` |
| `content` | TEXT | Human-readable memory assertion |
| `normalized_content` | TEXT | NFKC + whitespace normalized, case-folded |
| `content_hash` | TEXT | SHA-256 of category + normalized content |
| `tags_json` | TEXT JSON | Normalized tags |
| `importance` | REAL | 0.0-1.0 retrieval weight |
| `confidence` | REAL | 0.0-1.0 confidence in assertion |
| `created_at` | ISO UTC | Creation time |
| `updated_at` | ISO UTC | Last mutation |
| `last_accessed_at` | ISO UTC/null | Last retrieval time |
| `source` | TEXT | CLI/MCP/candidate source |
| `status` | TEXT | `active`, `superseded`, `deleted` |
| `version` | INTEGER | Optimistic concurrency version |
| `subject` | TEXT/null | Stable conflict-detection key |
| `project` | TEXT/null | Project namespace |
| `metadata_json` | TEXT JSON | Extraction reason, evidence, idempotency key |
| `deleted_at` | ISO UTC/null | Soft deletion time |

`memory_fts` is an FTS5 table with `content`, tags and subject. Database triggers keep it synchronized on insert/update/delete and status changes.

## History and audit

`memory_history` stores immutable before/after snapshots for create, update, merge, supersede, soft delete and hard delete. `audit_log` stores operation-level events including candidate creation and review.

## Candidates

`memory_candidates` stores extracted assertions with category/content/tags/importance/confidence, extraction reason, exact evidence quote, source, extraction metadata, review status, and optional accepted memory ID.

Candidates are not searchable as confirmed memories. Acceptance requires explicit `user_confirmed=true`.

## Embeddings

`memory_embeddings` stores `(memory_id, model)` vectors as JSON plus dimensions. It is optional and cascade-deleted with the hard-deleted memory.

## Markdown mirror

SQLite remains the source of truth. Active memories are projected to `profile.md`, `goals.md`, `states.md`, `episodes.md`, `projects/<slug>.md`, and `learning/<slug>.md`.

Manual edits are not imported back. Use MCP/CLI to mutate data.

## Automatic memory quality fields

The quality fields are persisted in the existing `metadata_json` column for backward compatibility with schema v1 and exposed as first-class API fields.

Memory and candidate API fields:

| Field | Meaning |
|---|---|
| `assertion_type` | `user_fact`, `user_preference`, `user_plan`, `user_state`, `episodic_event`, or `model_inference` |
| `stability` | `long_term`, `current`, `transient`, or `unknown` |
| `quality_score` | Deterministic local score from evidence, user voice, durability and specificity |
| `observed_at` | Time the statement was observed in the source conversation |
| `source_ref` | Conversation/message reference provided by the caller or derived from the conversation hash |
| `uncertainty_reasons` | Candidate-only flags such as `uncertain_language`, `low_model_confidence`, or `category_reclassified` |

Memory provenance is also stored under `metadata.provenance`:

```json
{
  "source": "codex-mcp",
  "source_ref": "conv://session-123",
  "observed_at": "2026-12-04T10:30:00Z",
  "conversation_hash": "...",
  "evidence_quote": "I prefer concise explanations.",
  "extractor": "llm",
  "extractor_model": "deepseek-flash"
}
```

Existing schema-v1 databases need no destructive migration because these fields are added through metadata defaults when read.
