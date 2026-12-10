# Installation and Configuration

## Requirements

- Python 3.12+
- SQLite with FTS5
- Windows, Linux, or WSL2
- Optional DeepSeek or other OpenAI-compatible Chat Completions endpoint
- Optional OpenAI-compatible embedding endpoint

## Windows

```powershell
cd <PROJECT_ROOT>
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:PME_DATA_DIR="$env:LOCALAPPDATA\personal-memory-engine"
.\.venv\Scripts\personal-memory.exe init
```

If `pypi.org` is not your preferred package index, pass `--index-url` explicitly.

## Linux and WSL2

```bash
cd <PROJECT_ROOT>
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[dev]'
export PME_DATA_DIR="$HOME/.local/share/personal-memory-engine"
.venv/bin/personal-memory init
```

## Default Data Location

When `PME_DATA_DIR` is not set:

- Windows: `%LOCALAPPDATA%\personal-memory-engine`
- Linux/WSL: `$XDG_DATA_HOME/personal-memory-engine` or `~/.local/share/personal-memory-engine`

The default is outside the repository so runtime memory is not accidentally committed.

## Data Files

```text
memory.db       SQLite source of truth
markdown/       Generated human-readable projection
backups/        SQLite backup and manifest
exports/        JSON exports
```

## Evolution Engine

Evolution is an experimental subsystem with a separate database. It uses `evolution.db` in the same data directory by default.

```powershell
.\.venv\Scripts\personal-memory.exe evolution status
.\.venv\Scripts\personal-memory.exe evolution migrate
```

Migration is explicit; MCP startup and ordinary reads must not migrate the database automatically. The `personal-memory-evolution-mcp` console entry point is declared in `pyproject.toml`; a fresh installation is required to create it. The current audit virtual environment predates that declaration, so the entry point is **NOT VERIFIED** in this environment. See [Evolution Engine User Guide](evolution-user-guide.md) for the full setup and safety boundary.

## Verify Installation

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\personal-memory.exe stats
```

For an isolated example database:

```powershell
$env:PME_DATA_DIR="<PROJECT_ROOT>/work/example-data"
.\.venv\Scripts\personal-memory.exe init
```

## Configuration Reference

| Variable | Purpose |
|---|---|
| `PME_DATA_DIR` | Root directory for databases, backups, and Markdown |
| `PME_DB_PATH` | Override the SQLite file path |
| `PME_MARKDOWN_DIR` | Override the generated Markdown directory |
| `PME_BACKUP_DIR` | Override the backup directory |
| `PME_LLM_BASE_URL` | OpenAI-compatible API base URL |
| `PME_LLM_API_KEY` | API key; `DEEPSEEK_API_KEY` is also recognized |
| `PME_LLM_MODEL` | Chat model name |
| `PME_LLM_JSON_MODE` | Enable JSON response mode |
| `PME_EMBEDDING_*` | Optional embedding provider configuration |
| `PME_MAX_CONTEXT_CHARS` | Maximum retrieval context size |
