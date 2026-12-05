# FAQ

## Does this upload my memory to a server?

No. SQLite, Markdown, backups, and history stay in the local data directory. The optional chat or embedding provider receives only the content required for the operation you invoke. Extraction sends the supplied conversation to the configured provider; local retrieval does not.

## What if no API key is configured?

CRUD, retrieval, backup, and local rule-based extraction continue to work. LLM extraction is skipped and a deterministic fallback is used.

## Can I use OpenAI instead of DeepSeek?

Yes. Configure `PME_LLM_BASE_URL`, `PME_LLM_API_KEY`, and `PME_LLM_MODEL` for any compatible Chat Completions endpoint.

## Why do extracted memories stay pending?

The model proposes; local policy decides. A user must explicitly confirm a candidate before it becomes confirmed memory. This prevents a model assumption or temporary statement from silently becoming a long-term fact.

## Does Markdown get searched?

No. Markdown is generated from SQLite for human readability. Retrieval uses SQLite FTS5 and optional embeddings.

## How do I update a goal?

Save a newer goal with the same subject. The previous active goal becomes `superseded`, and its snapshots remain in history. Do not resurrect a superseded record by updating it.

## How do I remove a memory?

`delete_memory` is a soft delete by default. Hard deletion requires the exact memory ID as confirmation. Keep a backup before destructive maintenance.

## Why is `default_tools_approval_mode = "approve"` used?

Codex can otherwise reject MCP tool calls when its global approval policy is `never`. The setting is scoped to this local server. Review [Security](../SECURITY.md) before enabling it.

## Is the SQLite database encrypted?

Not yet. Use OS disk encryption and protect the data directory. Application-level encryption is on the roadmap.

## Is this production-ready for multiple users?

No. The current release is single-user and local-first. Multi-user namespace isolation is not implemented.
