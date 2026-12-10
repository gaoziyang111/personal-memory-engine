# Security Policy

## Supported versions

The current package baseline is `0.1.0`. The development tree contains an unreleased experimental Evolution Engine; it is not covered by a published support statement until a versioned release is approved. Security fixes target the latest published release.

## Reporting a vulnerability

Do not open a public issue containing credentials, personal memory content, database files, or exploit details.

Use GitHub private vulnerability reporting or a Security Advisory when available. If those features are unavailable, use the private contact method published on the repository owner's GitHub profile. Do not post exploit details or sensitive data in a public issue.

When reporting, include:

- affected version;
- reproduction steps using synthetic data only;
- impact assessment;
- suggested mitigation, if known.

## Security model

Personal Memory Engine is a local, single-user application. It assumes:

- the operating-system account is trusted;
- the data directory is not publicly shared;
- the configured model provider is chosen by the user;
- the Codex MCP server is launched by the same user.

It does not currently provide:

- encryption at rest;
- multi-user authorization;
- remote MCP authentication;
- protection from a compromised local administrator account.

## User data isolation

Personal Memory Engine is a single-user local application, not a multi-tenant service. Isolation is provided by the operating-system account, the configured `PME_DATA_DIR`, and the local permissions on that directory.

There is no built-in per-user namespace or authorization layer inside one database. Do not point multiple users or mutually untrusted agents at the same writable data directory.

## Sensitive data

The write path rejects common credential patterns, including provider-style API keys, private-key blocks, assigned passwords/tokens and bearer tokens.

This is defense in depth, not a guarantee that every secret format can be recognized. Do not intentionally store secrets.

## Destructive operations

- Soft delete is the default.
- Hard delete requires the exact memory ID.
- Restore requires the literal value `RESTORE`.
- Restore validates the backup checksum and SQLite integrity and creates a pre-restore backup.
- History and audit operations are local and retained.

## MCP approval

The Codex example uses server-scoped `default_tools_approval_mode = "approve"` because some Codex installations use approval policy `never`. This is a broad trust setting and should be enabled only for this local trusted executable. Users may choose stricter approval behavior.

## Evolution approval boundary

The experimental Evolution Engine has a stricter separation between Agent and user actions:

- The Evolution MCP server exposes no approval tool.
- The Evolution MCP server exposes no Patch-apply tool.
- Approval and rejection are local CLI operations requiring an interactive terminal.
- Approval is bound to the Proposal hash and, when present, the Patch hash.
- Controlled execution requires an approved record, matching hashes, path checks, a clean worktree, file backups, and test execution.
- Evolution uses `evolution.db`; it must not modify `memory.db`.
- Migration is explicit and must not be triggered by MCP startup, imports, or ordinary reads.

See [Evolution Engine User Guide](docs/evolution-user-guide.md) and [Evolution Architecture](docs/architecture/evolution.md).

## Safe deployment checklist

- Use OS full-disk encryption.
- Restrict permissions on the data directory.
- Keep backups private.
- Never commit `.env`, databases, WAL/SHM files, logs, or generated memory files.
- Rotate any credential that may have been exposed.
- Review generated candidates before accepting them.
