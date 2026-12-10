# Current Test Report

Date: 2026-12-10
Scope: Current development tree, including the experimental Evolution Engine.

## Environment

| Item | Value |
|---|---|
| Operating system | Windows |
| Python | 3.14.6 |
| pytest | 9.2.0 |
| Ruff | 0.17.6 |
| LLM path | No real external API call |

## Results

```text
pytest: 185 tests collected
pytest full-suite exit code: 0
ruff check .: passed
ruff format --check .: passed
```

The full suite was run with a temporary `PME_DATA_DIR`, `PYTHONDONTWRITEBYTECODE=1`, and pytest cache disabled. Database tests use temporary databases through pytest fixtures.

## Scope

The suite covers:

- Memory CRUD, persistence, retrieval, history, candidates, backup, and MCP contracts.
- Evolution migrations, isolation, WAL, concurrency, and backup/restore.
- Experience recording and repository filters.
- Evaluation, evidence-aware rules, and fake-LLM fallback.
- Proposal quality and hash binding.
- Approval confirmation, history, and mutation checks.
- Controlled execution, protected paths, failed tests, and rollback.
- Evolution MCP contracts and stdio behavior.

## WSL

WSL Python 3.12.3 exists, but pytest, mcp, and ruff are unavailable in the current environment.

```text
WSL result: NOT VERIFIED
```

No dependency installation, upgrade, or downgrade was performed.

## Evidence Classification

The current result is primarily `CONTROLLED_TEST` evidence. It does not prove real-world effectiveness or long-term production behavior. Synthetic evaluation results remain `SYNTHETIC_TEST` evidence.

The historical `0.1.0` Memory baseline report remains at [test-report.md](test-report.md); it is not the current 185-test report.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\ruff.exe check . --no-cache
.\.venv\Scripts\ruff.exe format --check . --no-cache
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-public-release.ps1 -AllTracked
```
