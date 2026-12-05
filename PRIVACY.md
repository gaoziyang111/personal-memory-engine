# Privacy

## Local-first storage

Personal Memory Engine stores:

- SQLite database, including WAL/SHM sidecars;
- generated Markdown memory files;
- history and audit records;
- backups and JSON exports.

These are written to the configured local data directory. The default directory is outside the source repository.

## User data isolation

The default data directory is outside the repository and scoped by the operating-system user. A separate data directory can be selected with `PME_DATA_DIR`.

The current release is single-user. It does not provide application-level multi-user namespaces, per-record ACLs, or shared-agent authorization. Multiple users must use separate operating-system accounts or separate data directories.

## Optional model data flow

When automatic extraction is invoked, the supplied conversation is sent to the configured OpenAI-compatible chat provider. The provider may log or retain requests under its own policy.

When optional embeddings are enabled, memory text is sent to the configured embedding provider.

Local keyword retrieval does not require a provider. If no provider is configured or the provider fails, existing memory remains readable.

## What the application tries not to store

- API keys, passwords, tokens and private keys;
- transient calculations;
- assistant speculation presented as user fact;
- questions and one-off activities without durable value;
- uncertain information in confirmed memory.

Such items may be discarded or retained only as pending candidates. Candidate acceptance requires explicit user confirmation.

## Repository hygiene

The project `.gitignore` excludes:

- `.env` files;
- SQLite files and sidecars;
- Markdown runtime mirrors;
- logs, backups, exports and test artifacts;
- virtual environments, caches, and build metadata.

Before publishing, run a secret scan over both the working tree and Git history.

## User responsibilities

- Protect the OS account and data directory.
- Review candidates before accepting them.
- Do not store secrets in memory content.
- Use encrypted backups.
- Treat SQLite, WAL/SHM, Markdown, history, exports, and backups as sensitive user data.
- Delete or export data according to your own retention requirements.

## No analytics

The project does not include telemetry or analytics.
