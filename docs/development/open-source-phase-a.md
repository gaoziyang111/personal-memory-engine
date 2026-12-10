# Open Source Phase A: Security and Public Surface

Status: Implemented and pending human review.
Date: 2026-12-10

## 1. Purpose

Phase A establishes a conservative security gate before any public-source commit. It does not publish files, rewrite history, remove user data, or approve a release.

The release rule is:

> Publish only files explicitly admitted by the allowlist and passing the release checker.

Do not use `git add .` or `git add -A` for this repository.

## 2. Public Allowlist

The machine-readable allowlist is:

```text
.github/public-release-allowlist.txt
```

It permits the existing public project surface:

- root project metadata and policies;
- `.github/`, `codex/`, `examples/`, `scripts/`;
- `src/memory_engine/**`;
- `tests/**`;
- `docs/**` except `docs/evolution/**`.

`docs/evolution/**` is intentionally excluded by default. It contains a mixture of design records, audit reports, local-path evidence, and internal validation notes. User-facing Evolution documentation must be added to the allowlist only after review and sanitization in a later phase.

## 3. Forbidden Public Content

The release checker rejects these paths and file classes:

```text
work/
internal/
.venv/
build/
dist/
.pytest_cache/
.ruff_cache/
**/__pycache__/
*.db
*.db-*
*.sqlite
*.sqlite-*
*.sqlite3
*.sqlite3-*
*.log
*.pem
*.key
*.p12
*.pfx
.env
.env.*
```

It also rejects the known zero-byte root artifacts until the user decides their provenance:

```text
0
0.0860
ApprovalService
ExperienceRecorder
ProposalService
SelfEvaluator
efficiency_target
```

These files are now ignored so they do not appear as accidental staging candidates. They have not been deleted.

## 4. Sensitive-Content Checks

`scripts/check-public-release.ps1` performs three checks:

1. Every selected file must match the include rules and no exclude rule.
2. The path must not match a forbidden generated/local-data pattern.
3. Text content is scanned for common credential forms and local user paths.

The scanner detects:

- OpenAI/DeepSeek-style `sk-...` values;
- GitHub tokens;
- AWS access keys;
- private-key blocks;
- long bearer tokens;
- non-empty assigned secrets;
- Windows/Unix user-home paths.

Known synthetic fixtures are reported as warnings rather than hard failures:

```text
tests/test_backup_security.py
tests/test_evolution_patch_policy.py
tests/test_evolution_secret_references.py
docs/memory-quality-dataset.json
docs/evolution/4b-secret-scanner-analysis.md
```

A warning still requires human review. The scanner is a guardrail, not a substitute for a dedicated secret-scanning tool.

## 5. Local Path and Document Policy

The following untracked audit reports contain local absolute paths or Codex configuration paths and are excluded from the public allowlist:

```text
docs/evolution/1b-0-baseline.md
docs/evolution/3a-codex-integration-plan.md
docs/evolution/3a-codex-integration-report.md
docs/evolution/3a-real-codex-validation.md
docs/evolution/phase-3-final-audit.md
```

They must not be added to a public commit until:

- local usernames and home directories are replaced with placeholders;
- Codex configuration paths and backup paths are generalized;
- internal test evidence is reviewed;
- the user approves the specific public subset.

## 6. Git History Policy

Current history has three commits and no known real credential was found in the scanned history.

If a real secret is discovered later:

1. Stop release work.
2. Rotate or revoke the credential.
3. Report the affected path and commit without printing the secret.
4. Obtain explicit user approval before history rewriting or force-pushing.
5. Re-run the release scan after remediation.

History rewriting, `filter-repo`, force-push, and destructive cleanup are not part of Phase A.

## 7. User Data Isolation

- Runtime data belongs outside the source repository by default.
- Tests use temporary directories and temporary databases.
- `work/` and `internal/` remain ignored local-only directories.
- SQLite databases, WAL/SHM sidecars, logs, backups, and exports must not enter the public allowlist.
- The release checker does not open or migrate any database.
- No production database is used for Phase A validation.

## 8. Release Workflow

Before a future commit:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-public-release.ps1
```

The default mode checks staged files only. Explicit alternatives:

```powershell
# Check the complete tracked public baseline
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-public-release.ps1 -AllTracked

# Check an explicit review set
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-public-release.ps1 -Files @(
  'README.md',
  'src/memory_engine/evolution/database.py',
  'tests/test_evolution_patch_policy.py'
)
```

After the checker passes, files must still be added explicitly by path. The user must approve the final file list before `git add`, and separately approve commit, push, and release actions.

## 9. Phase A Validation

The following checks were run in the local workspace:

```text
-AllTracked: passed for 90 tracked files
- Explicit Phase A files: passed for the allowlist, checker script, and policy document
```

Known warnings from synthetic fixtures:

```text
tests/test_backup_security.py
docs/memory-quality-dataset.json
```

Negative checks:

```text
internal/release-audit.md
  -> rejected as not in the public allowlist

docs/evolution/3a-codex-integration-report.md
  -> rejected by the docs/evolution exclusion
```

No files, databases, configuration, or Git history were modified by these negative checks.

## 10. Remaining Phase A Decisions

Before Phase B:

1. Decide whether any `docs/evolution` files should become public after sanitization.
2. Decide whether the Evolution implementation is part of the first public release or remains experimental.
3. Decide whether the seven zero-byte root artifacts should eventually be removed.
4. Decide whether `work/` evidence must be retained locally.
5. Decide whether Apache-2.0 remains the final license.

## 11. Changes in This Phase

- Added `.github/public-release-allowlist.txt`.
- Added `scripts/check-public-release.ps1`.
- Hardened `.gitignore` for SQLite sidecars and accidental root artifacts.
- Added this Phase A policy document.
- Did not delete, move, commit, push, or publish any file.
