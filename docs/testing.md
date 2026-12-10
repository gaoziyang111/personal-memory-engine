# Testing

## Fast test suite

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The suite covers CRUD, persistence, FTS behavior, duplicate handling, goal replacement, category isolation, conflict review, backup and restore, secret rejection, provider failure fallback, MCP tools, and automatic memory quality.

## Static checks

```powershell
.\.venv\Scripts\ruff.exe check src tests scripts
.\.venv\Scripts\ruff.exe format --check src tests scripts
```

## MCP SDK smoke test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
```

This starts separate MCP server processes, saves a synthetic memory, and verifies persistence after restart. It also checks that automatic extraction stays pending.

## Codex-native MCP test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-codex-e2e.ps1
```

This requires Codex to be configured with the `personal_memory` server. It verifies:

- a new Codex session calls `save_memory`;
- a second session retrieves the memory through `search_memories`;
- a third session calls `extract_memories` and confirms the candidate remains pending;
- confirmed memory count does not increase during extraction.

## Evaluation

```powershell
.\.venv\Scripts\python.exe scripts\evaluate.py
.\.venv\Scripts\python.exe scripts\evaluate_memory_quality.py
```

Reports:

- `docs/evaluation-report.md`
- `docs/memory-quality-report.md`

The evaluation responses are deterministic mock LLM responses. They do not measure real model quality, but the local quality gate, evidence validation, deduplication, SQLite writes, and history behavior are real.

## Evolution Tests

The current development tree also contains Evolution tests for migrations, isolation, backup/restore, evaluation, proposals, approvals, controlled execution, and MCP contracts.

The current Windows audit collected 185 tests and the full suite exited successfully. WSL remains **NOT VERIFIED** in this environment because pytest, mcp, and ruff are unavailable. See [Current Test Report](test-report-current.md) and [Evolution Testing](evolution-testing.md) for the exact scope and limitations.