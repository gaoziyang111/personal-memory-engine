# Open Source Phase C: Engineering

Status: Implemented and pending human review.
Date: 2026-12-10

## 1. Scope

Phase C turns the documentation baseline into a repeatable engineering release process. It does not publish a package, create a GitHub Release, or claim that the experimental Evolution Engine is production-ready.

## 2. Engineering Changes

- Added `build>=1.2,<2` to the development dependencies.
- Updated `THIRD_PARTY_NOTICES.md` to identify build as a development-only MIT dependency.
- Added a public-release-surface check to CI.
- Added distribution build and wheel-install verification to CI.
- Added a manual `Release Candidate` workflow that uploads artifacts but does not publish a release.
- Aligned `SECURITY.md` with the current `0.1.0` package baseline and the unreleased Evolution status.
- Added a current 185-test report while preserving the historical 0.1.0 report.
- Added `docs/development/release-process.md` with explicit release gates and prohibited actions.

## 3. CI Contract

The normal CI matrix runs on Ubuntu and Windows with Python 3.12. Each job now performs:

```text
Ruff lint
Ruff format check
pytest
public release-surface check
distribution build
wheel installation check
import smoke test
pip dependency check
```

The manual release-candidate workflow performs the same checks on Ubuntu and uploads `dist/*` as an artifact. It has no publishing, tag, or release permission beyond reading repository contents and uploading workflow artifacts.

## 4. Local Engineering Verification

Executed in the current environment:

```text
pytest full suite: exit code 0
tests collected: 185
ruff check .: passed
ruff format --check .: 183 files already formatted
public release-surface check: passed for 90 tracked files
```

Two known synthetic-fixture warnings remain:

```text
docs/memory-quality-dataset.json
tests/test_backup_security.py
```

Wheel verification used the existing environment without installing or upgrading dependencies:

```text
command: python -m pip wheel <repo> --no-deps --no-build-isolation --wheel-dir <temp>
wheel: personal_memory_engine-0.1.0-py3-none-any.whl
wheel size: 112222 bytes
sdist: personal_memory_engine-0.1.0.tar.gz
sdist size: 130880 bytes
package import: passed from a temporary install target
Evolution module import: passed from the same target
console entry points:
  personal-memory
  personal-memory-mcp
  personal-memory-evolution-mcp
```

The wheel contains `LICENSE` and `NOTICE`, declares Apache-2.0, requires Python `>=3.12`, and includes the Evolution package.

`python -m build` was not successful in the current local environment because the ignored local `build/` directory shadows the Python module and the current virtual environment does not have the `build` distribution installed. The `pip wheel --no-build-isolation` path was therefore used for local package verification. CI installs the declared development dependency in a clean checkout and is expected to run `python -m build`.

## 5. WSL

WSL Python 3.12.3 exists, but pytest, mcp, and ruff are unavailable. The WSL test and packaging matrix remains **NOT VERIFIED**. No dependency installation was attempted.

## 6. Release Gate

A release candidate is acceptable only after:

- CI passes on Windows and Ubuntu.
- The manual release-candidate workflow produces a wheel and source archive.
- The wheel has been installed and imported in a clean environment.
- All three console entry points are present.
- Public release-surface checks pass.
- WSL is verified or its unsupported status is explicitly accepted.
- The user approves the final file list and version.

No `git add`, commit, push, tag, or GitHub Release was performed in Phase C.

## 7. Remaining Decisions

- Whether the Evolution Engine is included in the first versioned release.
- Whether a version bump is required before release.
- Whether WSL is a hard release gate.
- Whether `docs/evolution` should remain internal or a selected subset should become public after sanitization.
- Whether the next action is final release preparation or user review only.

**Status: waiting for human review; Phase D has not started.**
