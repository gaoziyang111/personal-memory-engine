# Contributing to Personal Memory Engine

Thank you for helping improve Personal Memory Engine.

## Development setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

On Linux:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
```

## Before opening a pull request

- Run `pytest`.
- Run `ruff check src tests scripts`.
- Run `ruff format --check src tests scripts`.
- Add or update tests for behavioral changes.
- Update documentation and `CHANGELOG.md` when relevant.
- Use synthetic data in tests and examples.
- Never include API keys, databases, backups, logs, or real user memory.

## Pull request scope

Keep pull requests focused. Describe:

- the problem;
- the chosen approach;
- security and privacy implications;
- tests performed;
- limitations or follow-up work.

## Coding guidelines

- Python 3.12+.
- Preserve provider independence outside the LLM adapter.
- Keep SQLite as the source of truth and Markdown as a projection.
- Automatic extraction must not write directly to confirmed memory.
- Destructive operations require explicit protection.
- Prefer deterministic local validation over model claims.
- Add type annotations for public interfaces and core logic.

## Tests and fixtures

Do not use real personal information or real credentials. Construct synthetic fixtures for sensitive-data tests. If a scanner flags a fake fixture, document why it is present and keep it narrowly scoped.

## Evolution Changes

The development tree includes an experimental Evolution Engine. When changing it:

- keep `memory.db` and `evolution.db` separate;
- preserve explicit migration and no-auto-migration behavior;
- never add approval or Patch application to Agent-facing MCP tools;
- keep Proposal and Patch hash validation intact;
- use temporary databases and temporary Git repositories in tests;
- never call a real LLM API in the default test suite;
- update the Evolution user guide, architecture, and testing notes when behavior changes.

Do not describe controlled or synthetic tests as real-world validation.

## License of contributions

By submitting a contribution, you agree that it may be distributed under the project's Apache License 2.0, unless you explicitly state otherwise before the contribution is accepted.
