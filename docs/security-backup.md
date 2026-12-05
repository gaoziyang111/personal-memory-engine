# Security and Backup

## Secret handling

The write path rejects credential-like content, including common API-key prefixes, AWS/GitHub tokens, private-key blocks, assigned passwords/tokens, bearer tokens, and high-entropy mixed tokens. Findings are returned without echoing the secret value.

Extracted candidates are separately scanned. Secrets are never written to candidate storage.

## Destructive operations

- Delete defaults to soft delete (`status=deleted`).
- Hard delete requires `confirmation == memory_id`.
- Restore requires `confirmation == "RESTORE"`.
- A pre-restore backup is automatically created.
- All destructive and staging actions are audited.

## User data isolation

- Use a dedicated `PME_DATA_DIR` for each OS user or agent context.
- Do not share a writable data directory between mutually untrusted users.
- The application is currently single-user and does not enforce per-record access control.
- Backups and JSON exports contain the full memory store and must be protected like the live database.

## Backup format

Each backup is a directory containing `memory.db`, `manifest.json`, and `markdown/`.

`memory.db` is produced by SQLite's online backup API, so it is consistent with WAL writes. `manifest.json` contains a SHA-256 database checksum. Restore validates the checksum and `PRAGMA integrity_check` before replacing the live database.

## Export

JSON export includes raw memories, history, candidates and audit rows. It is intended for inspection and migration, not as a replacement for the transactional backup format.

## Operational recommendation

- Register `scripts/register-backup-task.ps1` for daily backups.
- Keep at least one backup on another physical drive.
- Never commit `.env`, API keys, database files or backups.
- Use `expected_version` on update when a caller may hold stale data.
