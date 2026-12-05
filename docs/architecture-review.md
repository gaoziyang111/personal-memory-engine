# Architecture Review

Date: 2026-12-05
Version: 0.2.0

## Verdict

The architecture is suitable for a local-first, single-user release candidate. Public reports contain no local machine paths, user memory content, thread IDs, or memory IDs.

## 1. Codex MCP invocation

Codex can discover and invoke the server through stdio.

An earlier integration defect caused MCP calls to be rejected when the global Codex approval policy was `never`. The fix is server-scoped:

```toml
[mcp_servers.personal_memory]
default_tools_approval_mode = "approve"
```

This setting applies only to the local trusted memory server. Application-level confirmation remains required for candidate acceptance and hard delete.

UTF-8 environment settings and stderr reconfiguration prevent Windows code-page bytes from breaking MCP stderr parsing.

## 2. Cross-session persistence

A Codex-native test uses three separate ephemeral sessions:

- session A saves a synthetic memory;
- session B retrieves it through a new MCP process;
- session C extracts a synthetic candidate and confirms the active memory count does not change.

The test is reproducible through `scripts/test-codex-e2e.ps1`.

## 3. Task-relevant retrieval

Retrieval is SQLite/FTS5-first with optional embeddings. Markdown is never read by the retriever. Context generation uses top-K and a character budget.

A regression test writes a decoy token only into Markdown and confirms it is not retrievable.

## 4. Provider decoupling

`MemoryManager`, SQLite storage, backups and keyword retrieval do not import `httpx`, DeepSeek or OpenAI SDKs. Provider code is isolated in the LLM adapter.

## 5. Provider failure behavior

Existing memory remains readable when the model provider is unavailable. Extraction falls back to deterministic local rules; no confirmed memory is written automatically.

## 6. Duplicate and history safety

The release candidate includes:

- exact duplicate and paraphrase detection;
- category-scoped comparisons;
- same-subject replacement for current state/goal/profile;
- coexistence of repeated-subject episodic events;
- rejection of ordinary updates to superseded records;
- before/after merge snapshots;
- low-confidence conflict protection;
- soft delete by default and confirmed hard delete.

## Quality gate

Automatic extraction distinguishes user facts, preferences, plans, current states, episodic events and model inference. It also tracks long-term/current/transient stability and rejects assistant speculation, questions, one-off activities, hypotheticals, missing evidence and credentials.

All extracted items remain pending until explicit user confirmation.

## Residual risks

- Real external model inference has not been tested from this repository.
- Embedding retrieval is optional and disabled by default.
- SQLite is not encrypted at rest.
- The current design is single-user.
- The server-scoped automatic approval setting should be used only for the trusted local executable.

## Reproduction

```powershell
.\.venv\Scripts\python.exe -m pytest
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-codex-e2e.ps1
.\.venv\Scripts\python.exe scripts\evaluate.py
.\.venv\Scripts\python.exe scripts\evaluate_memory_quality.py
```
