# Open Source Phase D: Release Candidate Audit

Status: Release candidate approved by the user; prerelease version `0.2.0a1` prepared for publication.

Date: 2026-12-10

## 1. Repository State

- Branch: `feature/self-evolving-agent-1b`
- Initial feature commit: `332144c5cb8298aa0981e12874867d6df2ac721e`
- The candidate includes the Memory Engine, experimental Evolution Engine, documentation, tests, CI, release tooling, and public release checks.
- The remote feature branch has been pushed and CI has passed on Ubuntu and Windows.

## 2. Public Release Set

The machine-readable release set is:

```text
.github/public-release-files.txt
```

It contains only reviewed public files. Excluded from publication:

- `docs/evolution/**` internal audit material;
- `work/`;
- `internal/`;
- databases and WAL/SHM files;
- logs, caches, virtual environments, and build products;
- the accidental zero-byte root artifacts.

The manifest is regenerated for the `0.2.0a1` version bump before the final commit.

## 3. Verification

- Full pytest suite: 185 tests, exit code `0`.
- Ruff lint: passed.
- Ruff format check: passed.
- Public release checker: passed with documented synthetic-fixture warnings.
- Wheel and sdist built and inspected.
- Wheel imports `memory_engine` and `memory_engine.evolution`.
- Console entry points verified:
  - `personal-memory`
  - `personal-memory-mcp`
  - `personal-memory-evolution-mcp`
- Remote GitHub CI passed on Ubuntu and Windows.
- WSL remains **NOT VERIFIED** because pytest, mcp, and ruff are unavailable.
- No real external LLM API was called.

## 4. Version and Release Decision

The new version is a prerelease because the Evolution Engine remains experimental:

```text
package version: 0.2.0a1
git tag:         v0.2.0a1
release type:    GitHub prerelease
```

The stable published baseline remains `0.1.0`.

## 5. Publication Sequence

The approved sequence is:

1. Commit the version bump and regenerated public manifest.
2. Push the release commit.
3. Merge the release branch into `main`.
4. Run the manual release-candidate workflow on `main`.
5. Create the `v0.2.0a1` tag and GitHub prerelease with wheel/sdist artifacts.
6. Verify the tag, release, and main branch state.

## 6. Safety Boundaries

- No real Memory or Evolution database is published.
- No API key, password, token, or private key is published.
- No internal audit record is added to the release manifest.
- No automatic self-modification or approval path is introduced.
- No real Proposal is approved or applied.

**Release target: `v0.2.0a1` prerelease.**