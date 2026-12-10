# Test and Verification Report

> **Historical baseline:** This report documents the published `0.1.0` Memory Engine baseline with 36 tests. For the current development tree and its 185-test result, see [Current Test Report](test-report-current.md).

Date: 2026-12-05
Version: 0.1.0

## Environment

| Item | Verified value |
|---|---|
| Codex CLI | `0.173.0-alpha.4.1` |
| MCP transport | stdio |
| Windows Python | `3.14.6` |
| Windows SQLite | `3.53.2`, FTS5 enabled |
| WSL Ubuntu Python | `3.12.3` |
| WSL SQLite | `3.45.1`, FTS5 enabled |
| MCP SDK | `1.30.0` |

Local paths and session identifiers were removed from this public report.

## Automated tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result: **36 passed in 6.14s on Windows; 36 passed under WSL Ubuntu Python 3.12.3**.

```powershell
.\.venv\Scripts\ruff.exe check src tests scripts
.\.venv\Scripts\ruff.exe format --check src tests scripts
```

Result: **All checks passed**.

Coverage includes CRUD, persistence, duplicate merging, goal replacement, category isolation, lower-confidence conflicts, FTS synchronization, irrelevant-query rejection, context budget, extraction review, fabricated-evidence rejection, API outage fallback, sensitive-data rejection, backup/restore, Markdown-not-used-for-retrieval, episodic coexistence, superseded-update prevention, merge before/after history, architecture boundaries, and realistic simulated memory-quality conversations.

## Test layers and evidence

| Layer | Execution | What it proves |
|---|---|---|
| Unit and integration tests | Real local code against temporary SQLite databases | CRUD, retrieval, consolidation, backups, security boundaries and memory-quality gate behavior |
| MCP SDK smoke test | Real local MCP server processes | Tool discovery, save, process restart, cross-process retrieval and pending extraction |
| Codex-native MCP E2E | Real local Codex CLI sessions with synthetic data | Actual Codex MCP routing, persistence and cross-session retrieval |
| Memory-quality evaluation | Deterministic mock model responses | Quality-gate, evidence validation, deduplication and storage behavior |
| External DeepSeek model quality | Not executed | No claim is made about real-model precision, recall, latency or generalization |

The 1.000 quality metrics are therefore **fixture-specific pipeline checks**, not evidence of real DeepSeek extraction quality or real-world generalization.

## Codex-native MCP end-to-end test

The reproducible script is:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-codex-e2e.ps1
```

Verified with three separate temporary Codex sessions:

1. Session A invoked `save_memory` successfully.
2. Session B invoked `search_memories` in a new process and retrieved the exact saved content.
3. Session C invoked `extract_memories`, then `get_memory_stats`.
4. Extraction returned `pending_review|1|1`: one pending candidate, one previously confirmed memory, and no automatic confirmed write.

This validates actual Codex MCP routing, persistence, cross-session retrieval, and pending-candidate extraction.

## Integration defects found and fixed

1. Codex initially rejected MCP tools because the global approval policy was `never`; a server-scoped approval setting was added.
2. Windows stderr encoding was made UTF-8 to avoid invalid MCP stderr bytes.
3. Episodic memories with the same subject no longer supersede one another.
4. Superseded memories can no longer be reactivated by an ordinary update.
5. Merge history now records both before and after snapshots.
6. Automatic extraction now uses a deterministic quality gate and provenance metadata.

## MCP SDK smoke test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
```

Verified:

- 15 MCP tools discovered;
- first server process saved a synthetic memory and extracted a pending candidate;
- server process exited;
- second process found the persisted memory;
- pending candidate remained pending.

## Evaluation

```powershell
.\.venv\Scripts\python.exe scripts\evaluate.py
```

| Metric | Result |
|---|---:|
| Retrieval Precision@K | 0.333 |
| Retrieval Recall@K | 1.000 |
| Conflict update accuracy | 1.000 |
| Mean retrieval latency | 19.80 ms |
| P95 retrieval latency | 22.95 ms |

Precision@K uses `K` as the denominator, including queries with one gold memory and `K=3`.

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_memory_quality.py
```

| Metric | Result |
|---|---:|
| Extraction precision | 1.000 |
| Extraction recall | 1.000 |
| Fact/type/stability classification accuracy | 1.000 |
| Provenance completeness | 1.000 |
| Ephemeral/speculative rejection rate | 1.000 |
| Mean extraction latency | 23.01 ms |
| All extracted items remained pending | true |
| Paraphrase deduplication | passed |
| Goal change supersession | passed |
| Current learning-progress update | passed |

The evaluation uses deterministic mock model responses. Local quality checks, evidence validation, deduplication, SQLite updates and history behavior are real.

## Not yet executed

- A real external model request, because no API key is included or committed.
- A click-driven GUI test in the release auditor's current desktop session.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m pytest
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-codex-e2e.ps1
.\.venv\Scripts\python.exe scripts\evaluate.py
.\.venv\Scripts\python.exe scripts\evaluate_memory_quality.py
```



## Metric scope

- Extraction metrics apply only to the checked-in deterministic mock-response dataset.
- Retrieval metrics use a small synthetic fixture and are not a production benchmark.
- Latency numbers are local-machine observations and will vary by hardware and dataset size.
- Real DeepSeek extraction quality, latency and cost have not been measured.
- The Codex MCP end-to-end test validates routing and persistence, not model quality.
