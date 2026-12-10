# Evolution Engine User Guide

Status: Experimental development subsystem. Not yet approved for production use.

## 1. What the Evolution Engine Does

The Evolution Engine is a separate subsystem for learning from task execution:

```text
task
  -> Experience
  -> Evaluation
  -> Improvement Proposal
  -> local human approval
  -> optional controlled execution
  -> follow-up validation
```

It is not an autonomous self-modification system. The Agent may record evidence, evaluate a task, and create a Proposal, but it cannot approve its own Proposal or apply a Patch through MCP.

## 2. Separate Data Stores

Memory and Evolution intentionally use different SQLite databases:

```text
Memory Runtime       -> memory.db
Evolution Runtime    -> evolution.db
```

Evidence:

- `src/memory_engine/runtime.py`
- `src/memory_engine/evolution/runtime.py`
- `src/memory_engine/evolution/database.py`

`EvolutionRuntime` does not hold a `MemoryRepository` or `MemoryManager`. Evolution operations must not open, migrate, or modify the Memory database.

## 3. Current Modules

| Module | Responsibility |
|---|---|
| `evolution/database.py` | Read-only status and explicit migration |
| `evolution/migrations.py` | Versioned Evolution schema revisions |
| `evolution/backup.py` | Online backup and verified restore into a new target |
| `evolution/repositories/experience_repository.py` | Experience persistence and filtering |
| `evolution/services/experience_recorder.py` | Idempotent task recording |
| `evolution/services/self_evaluator.py` | Rule-first and optional LLM-assisted evaluation |
| `evolution/services/proposal_service.py` | Draft, quality check, hash binding, submission |
| `evolution/services/approval_service.py` | Local human approval/rejection with hash revalidation |
| `evolution/services/improvement_execution.py` | Controlled execution, backup, tests, rollback |
| `evolution/integration/mcp_server.py` | Nine Agent-safe MCP tools |
| `evolution/cli.py` | Migration and local human operations |

## 4. Evolution Database

Current Evolution schema version: `2`.

Tables:

- `schema_meta`
- `schema_migrations`
- `experiences`
- `evaluations`
- `proposals`
- `approvals`

The schema is versioned and checks migration names/checksums. Do not edit the database manually.

### Explicit migration

Run migration explicitly:

```powershell
.\.venv\Scripts\personal-memory.exe evolution migrate
```

Status is read-only:

```powershell
.\.venv\Scripts\personal-memory.exe evolution status
```

MCP startup, module import, and ordinary queries must not migrate the database automatically.

## 5. Evolution MCP Tools

The Evolution MCP server currently exposes:

| Tool | Purpose |
|---|---|
| `record_experience` | Record a task result and evidence metadata |
| `list_experiences` | Query Experience history |
| `get_experience` | Retrieve one Experience |
| `evaluate_experience` | Create an Evaluation |
| `list_evaluations` | Query Evaluation history |
| `create_proposal` | Create a draft Proposal |
| `get_proposal` | Retrieve one Proposal with hashes and status |
| `list_proposals` | Query Proposals |
| `list_pending_approvals` | Read Proposals awaiting local approval |

The Evolution MCP server does **not** expose:

- `approve_improvement_proposal`
- `apply_improvement_proposal`
- arbitrary shell execution
- Git commit, push, or merge
- configuration changes
- database migration

## 6. Evolution CLI

The local CLI is the human-control surface:

```powershell
.\.venv\Scripts\personal-memory.exe evolution status
.\.venv\Scripts\personal-memory.exe evolution migrate
.\.venv\Scripts\personal-memory.exe evolution pending
.\.venv\Scripts\personal-memory.exe evolution show <proposal-id>
.\.venv\Scripts\personal-memory.exe evolution history <proposal-id>
.\.venv\Scripts\personal-memory.exe evolution approve <proposal-id> --proposal-hash <hash>
.\.venv\Scripts\personal-memory.exe evolution reject <proposal-id> --proposal-hash <hash>
```

Approval and rejection require an interactive terminal and exact confirmation. Execution is a separate local command requiring an approved Proposal and matching hashes.

The console entry point for the Evolution MCP server is declared in `pyproject.toml`:

```text
personal-memory-evolution-mcp
```

A fresh editable or package installation is required to create the local console shim. In the current audit environment, the existing `.venv` predates that declaration; this entry point is therefore **NOT VERIFIED** in the current environment. A fresh installation is a release validation task, not a claim already proven.

## 7. Approval and Hash Binding

The safety chain is:

```text
Proposal content
  -> proposal_sha256
  -> local human approval record
  -> execution revalidates Proposal and Patch hashes
```

If Proposal or Patch content changes, the previously expected hash no longer matches and approval/execution is rejected.

Approval is local CLI-only. Do not add approval or execution to Agent-facing MCP tools without a separate security review.

## 8. Controlled Execution

`ImprovementExecutionService` is intended to:

- require an approved Approval record;
- require matching Proposal and Patch hashes;
- reject dirty worktrees;
- reject protected Memory and migration paths;
- reject scope changes;
- back up affected files before modification;
- apply the Patch without shell interpolation;
- run a caller-specified test command;
- roll back modified files when tests fail;
- write an execution report.

Existing execution tests use temporary Git repositories. No real production Proposal has been applied by this guide.

## 9. Current Limitations

- Evolution is experimental and has not completed PME V1.0 acceptance.
- Experience archive, deprecation, merge, and retention workflows are not fully implemented.
- Operational health reporting needs stricter database/backup/quality status semantics.
- Real-world effectiveness is not established.
- Cost and latency telemetry are unavailable in the current schema.
- The current WSL environment lacks the test dependencies, so the Evolution test suite has not been verified there.
- Real external model quality has not been tested without a local API key.

## 10. Related Documents

- [Evolution architecture](architecture/evolution.md)
- [Evolution testing](evolution-testing.md)
- [Open Source Phase A](development/open-source-phase-a.md)
