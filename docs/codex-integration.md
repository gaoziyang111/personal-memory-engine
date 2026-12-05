# Codex MCP Integration

Personal Memory Engine runs as a stdio MCP server and exposes 15 tools.

## Automated registration

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-codex-mcp.ps1
codex mcp list
codex mcp get personal_memory
```

The script:

1. verifies the MCP executable exists;
2. refuses to replace an existing registration unless `-Force` is used;
3. backs up `~/.codex/config.toml`;
4. registers the server and UTF-8 environment settings;
5. adds a server-scoped approval setting.

## Manual registration

See [config.toml.example](../codex/config.toml.example). Replace placeholders; do not publish a completed local configuration.

## Approval model

The `personal_memory` server is local and trusted. The example uses:

```toml
default_tools_approval_mode = "approve"
```

This is required when Codex is configured with approval policy `never`. It applies only to this server. Application-level protections still require explicit confirmation for candidate acceptance and hard deletes.

Users who prefer visible approvals can use a stricter Codex approval mode.

## Agent rules

Copy the policy in [AGENTS.md.example](../codex/AGENTS.md.example) into a global or project-level Codex instruction file. MCP itself does not guarantee that an agent will retrieve memory in every task; the policy tells the agent when to call the tools.

Recommended behavior:

- retrieve only task-relevant top-K memories;
- never turn inference into a user fact;
- require user confirmation for candidates;
- never store credentials or transient data.

## Restart requirement

A new or restarted Codex session is required after changing MCP configuration.
