# Evolution Engine Testing

Status: Current development-tree verification. The Evolution subsystem is not yet V1.0 production-ready.

## Test Scope

The current full test suite covers both subsystems:

- Memory CRUD, retrieval, history, candidates, backup, and MCP contracts.
- Evolution migrations, backup/restore, isolation, concurrency, and WAL behavior.
- Experience recording and repository behavior.
- Evaluation, evidence-aware scoring, and LLM fallback.
- Proposal quality and hash binding.
- Approval history, confirmation, and mutation checks.
- Controlled execution, path protection, test failure, and rollback.
- Evolution MCP tool contracts and stdio behavior.

## Windows Result

Actually executed in the current development environment:

```text
Python: 3.14.6
pytest: 9.2.0
Collected tests: 185
Full pytest exit code: 0
Ruff check: passed
Ruff format check: passed
```

The full suite was run with a temporary `PME_DATA_DIR` and with pytest cache and bytecode generation disabled. No real user database or real LLM API was used.

## WSL Result

```text
Python: 3.12.3
pytest: NOT AVAILABLE
mcp: NOT AVAILABLE
ruff: NOT AVAILABLE
Result: NOT VERIFIED
```

No dependency installation, upgrade, or downgrade was performed.

## Test Data Policy

- Database tests use temporary directories and temporary SQLite databases.
- WAL-safe comparisons use SQLite backup API snapshots (`tests/evolution_test_utils.py::logical_snapshot`).
- LLM-path tests use fake or monkeypatched clients.
- Approval and execution tests use temporary repositories and test databases.
- Do not use real Memory or Evolution databases for destructive tests.
- Real Proposal approval and Patch application are outside this test document.

## Evidence Levels

Use these labels in reports:

- `SYNTHETIC_TEST`: fixtures or synthetic scenarios only.
- `CONTROLLED_TEST`: isolated temporary database/repository.
- `REAL_TASK_TRIAL`: a representative low-risk task with recorded evidence.
- `LONG_TERM_OBSERVATION`: repeated real use and tracked outcomes.

Current Evolution evidence is primarily controlled test evidence plus limited real-world validation reports. It is not proof of long-term effectiveness.

## Known Test and CI Gaps

- WSL execution is not verified in the current environment.
- The checked-in CI matrix only covers Python 3.12 on Ubuntu and Windows.
- CI does not currently run a secret scan, package build, or install smoke test.
- The current local `personal-memory-evolution-mcp` console entry point is absent from the existing virtual environment; a fresh installation must be verified in Phase C.
- Full regression counts must be updated in public documentation whenever the suite changes.

## Commands

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\ruff.exe check . --no-cache
.\.venv\Scripts\ruff.exe format --check . --no-cache
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-public-release.ps1 -AllTracked
```

## Related Documents

- [Evolution user guide](evolution-user-guide.md)
- [Evolution architecture](architecture/evolution.md)
- [Open Source Phase A](development/open-source-phase-a.md)