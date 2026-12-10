# Release Process

Status: Proposed Phase C process. It does not authorize a release by itself.

## 1. Release Principles

- A release is an explicitly approved human action.
- CI is a verification gate, not approval to publish.
- The release candidate must be built from a reviewed commit, not a dirty worktree.
- Internal audit data, local databases, and test artifacts must not enter the distribution.
- Synthetic or controlled test evidence must not be described as real-world validation.

## 2. Local Pre-Release Checks

Before requesting release approval:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\ruff.exe check . --no-cache
.\.venv\Scripts\ruff.exe format --check . --no-cache
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-public-release.ps1 -AllTracked
git status --short --branch
```

Expected:

- tests exit successfully;
- Ruff checks pass;
- the public release checker passes or has only documented synthetic-fixture warnings;
- the worktree and staged set are intentionally reviewed;
- no real user database or real LLM API was used.

## 3. Build the Candidate

The `build` package is included in the development dependencies.

```powershell
.\.venv\Scripts\python.exe -m build
```

If the local ignored `build/` directory shadows the Python `build` module, run the command from a clean temporary directory or use:

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --no-build-isolation --wheel-dir <TEMP_OUTPUT>
```

This should produce a wheel and source archive under `dist/`. Do not add `dist/` to a commit; it is a generated artifact.

Verify the wheel metadata and imports:

```powershell
python -c "from pathlib import Path; import subprocess, sys; wheel = next(Path('dist').glob('*.whl')); subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--no-deps', '--force-reinstall', str(wheel)])"
python -c "import memory_engine, memory_engine.evolution; print(memory_engine.__version__)"
python -m pip check
```

The wheel must contain the declared console entry points:

- `personal-memory`
- `personal-memory-mcp`
- `personal-memory-evolution-mcp`

## 4. GitHub Actions

The regular CI workflow runs on pull requests and `main` pushes. It tests on Ubuntu and Windows with Python 3.12 and builds/verifies the wheel.

The manual `Release Candidate` workflow is started with `workflow_dispatch`. It runs the same checks and uploads `dist/*` as a workflow artifact. It does not create a GitHub Release and does not publish to a package registry.

## 5. Versioning

Do not change the package version without a separate user decision.

Current metadata is `0.2.0a1`. This is a prerelease containing the experimental Evolution Engine. The stable published baseline is `0.1.0`. Any subsequent release must update version metadata, changelog, SECURITY.md, README status, and test reporting together.

## 6. Release Gates

All of the following must be true before publication:

1. The final file list is reviewed against `.github/public-release-allowlist.txt`.
2. `docs/evolution/**` remains excluded unless a specific user-facing file is approved and sanitized.
3. No real secrets, local paths, databases, logs, or private audit artifacts are present.
4. Windows full tests pass.
5. WSL tests pass, or unsupported WSL behavior is explicitly accepted and documented.
6. CI and the manual release-candidate workflow pass.
7. The wheel installation and console-entry-point checks pass.
8. License and third-party notices are present.
9. The changelog and version metadata agree.
10. The user explicitly approves `git add`, commit, push, tag, and GitHub Release separately.

## 7. Prohibited Actions

Do not:

- run `git add .` or `git add -A`;
- publish the current dirty worktree;
- publish internal audit data;
- publish from a failed or partially verified CI run;
- create a release automatically from a code change;
- rewrite history or force-push without explicit approval.

No commit, push, tag, or GitHub Release is performed by this document.