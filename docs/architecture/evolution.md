# Evolution Engine Architecture

Status: Experimental subsystem. Read the [user guide](../evolution-user-guide.md) first.

## Boundary

```text
Codex / local user
       |
       +-- Memory MCP Server (15 tools) ---> Runtime ---> memory.db
       |
       +-- Evolution MCP Server (9 tools) -> EvolutionRuntime
       |                                      |
       |                                      +-- Experience
       |                                      +-- Evaluation
       |                                      +-- Proposal
       |                                      +-- Approval
       |                                      +-- evolution.db
       |
       +-- personal-memory evolution CLI -> local approval / controlled execution
```

The two runtimes are independent. Evolution does not import `MemoryRepository` or `MemoryManager`, and Memory does not depend on Evolution.

## Component Map

| Layer | Path | Responsibility |
|---|---|---|
| Database | `src/memory_engine/evolution/database.py` | Read-only status, explicit migration, integrity checks |
| Migration registry | `src/memory_engine/evolution/migrations.py` | Revision 1/2 schema and checksums |
| Backup | `src/memory_engine/evolution/backup.py` | Online backup, manifest/checksum validation, isolated restore |
| Models | `src/memory_engine/evolution/models/` | Experience, Evaluation, Proposal, Approval |
| Repositories | `src/memory_engine/evolution/repositories/` | Parameterized SQLite persistence |
| Services | `src/memory_engine/evolution/services/` | Recording, evaluation, quality, approval, execution |
| MCP | `src/memory_engine/evolution/integration/mcp_server.py` | Agent-safe read/write tools |
| CLI | `src/memory_engine/evolution/cli.py` | Explicit migration and human-only decisions |

## Data Flow

```text
record_experience
  -> ExperienceRepository
  -> experiences row

evaluate_experience
  -> SelfEvaluator
  -> EvaluationRepository
  -> evaluations row

create_proposal
  -> ProposalService
  -> ProposalQualityService
  -> proposals row

submit_for_approval
  -> quality == PASS
  -> pending_approval

local CLI approval
  -> hash revalidation
  -> approvals row
  -> Proposal status update

local CLI execute
  -> approval/hash/path/worktree checks
  -> file backups
  -> Patch application
  -> test execution
  -> report or rollback
```

## Database Invariants

- `evolution.db` is separate from `memory.db`.
- Schema revisions are recorded in `schema_migrations`.
- Migration status is read-only; migration is explicit.
- Migration failures roll back the migration transaction.
- Existing migration checksums must match.
- Foreign keys and CHECK constraints are enabled.
- Experience, Evaluation, Proposal, and Approval deletes are protected.
- Proposal and Patch content is bound to hashes.

## Health Reporting

`EvolutionOperationsService.health_report()` is read-only in intent, but the Phase 6 audit found incomplete health semantics:

- missing/uninitialized databases can still look too healthy;
- backup presence does not validate manifest content, checksum, or recoverability;
- quality aggregation failures are not consistently represented;
- cost telemetry is unavailable.

Do not interpret `ok: true` alone as operational readiness until Delivery A is completed and accepted.

## Safety Invariants

- Agent-facing MCP cannot approve or apply a Proposal.
- Human approval is local and explicit.
- Execution requires an approved record and matching hashes.
- Protected Memory paths are rejected.
- Dirty worktrees are rejected before execution.
- Failed tests trigger rollback.
- No automatic commit, push, merge, deployment, or production restore.

## Related Documents

- [Memory architecture](../architecture.md)
- [Evolution user guide](../evolution-user-guide.md)
- [Evolution testing](../evolution-testing.md)
