# Open Source Phase B: Documentation

Status: Implemented and pending human review.
Date: 2026-12-10

## 1. Scope

Phase B adds a public-facing explanation of the Memory and Evolution subsystems without changing product code, tests, databases, or runtime configuration.

The documentation deliberately separates:

- verified Memory Engine behavior;
- the experimental Evolution Engine;
- current limitations and unverified environments;
- human approval and execution boundaries.

## 2. Updated Documents

| File | Purpose |
|---|---|
| `README.md` | English project overview, two subsystems, status, safety, MCP, CLI, testing |
| `README_CN.md` | Chinese counterpart with the same release distinctions |
| `docs/evolution-user-guide.md` | Public Evolution quick start, CLI, MCP, approval, and limitations |
| `docs/evolution-testing.md` | Test scope, actual Windows result, WSL limitation, evidence levels |
| `docs/architecture/evolution.md` | Evolution module map, data flow, database and safety invariants |
| `docs/architecture.md` | Memory architecture now links to the Evolution architecture |
| `docs/installation.md` | Evolution database and explicit migration guidance |
| `docs/testing.md` | Evolution test scope and current verification limitations |
| `SECURITY.md` | Separate Evolution approval and execution boundary |
| `CONTRIBUTING.md` | Evolution-specific contribution and safety expectations |
| `CHANGELOG.md` | Unreleased documentation entry; no release completion claim |

## 3. Key Documentation Decisions

- The published `0.1.0` baseline remains the Memory Engine release baseline.
- The current development tree contains an experimental Evolution Engine.
- Evolution is not described as production-ready or V1.0-complete.
- Memory and Evolution are documented as separate runtimes and separate SQLite databases.
- Evolution MCP is documented as nine Agent-safe tools with no approval or Patch-apply tool.
- Approval is documented as local, interactive, and hash-bound.
- Migration is documented as explicit, never automatic.
- Windows test execution is separated from WSL, which remains NOT VERIFIED.
- No synthetic or controlled result is presented as real-world effectiveness.

## 4. Validation

Executed after the documentation changes:

```text
pytest: exit code 0
ruff check .: passed
ruff format --check .: 180 files already formatted
```

The full suite previously collected 185 tests. This Phase B changed documentation only; it did not modify Python source or test source.

Release-surface checks:

```text
check-public-release.ps1 -AllTracked
  -> passed for 90 tracked files; two known synthetic-fixture warnings

check-public-release.ps1 with the Phase B public documents
  -> passed for all selected documents
```

Local link checks passed for the updated README and documentation set. No broken local links were found.

## 5. Safety

- No real Memory or Evolution database was modified.
- No real LLM API was called.
- No dependency was installed, upgraded, or downgraded.
- No Codex or CC Switch configuration was changed.
- No `git add`, commit, push, merge, or release was performed.
- `work/`, `internal/`, and databases remain excluded from the public allowlist.

## 6. Remaining Work

Open Source Phase C still needs to address:

- CI secret scanning and release build checks.
- Fresh package/editable installation verification.
- `personal-memory-evolution-mcp` console entry-point verification.
- WSL test execution or an explicit unsupported-platform decision.
- Final version, SECURITY.md version, and test-report alignment.
- GitHub issue/PR templates and release workflow if desired.

**Status: awaiting human review; Phase C has not started.**
