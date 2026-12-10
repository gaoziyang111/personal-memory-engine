from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _default_data_dir() -> Path:
    custom = os.environ.get("PME_DATA_DIR")
    if custom:
        return Path(custom).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return (base / "personal-memory-engine").resolve()
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return (base / "personal-memory-engine").resolve()


@dataclass(frozen=True)
class Settings:
    """Runtime configuration. Paths are resolved once so MCP cwd does not matter."""

    data_dir: Path
    project_root: Path | None = None
    db_path: Path | None = None
    markdown_dir: Path | None = None
    backup_dir: Path | None = None
    evolution_db_path: Path | None = None
    evolution_backup_dir: Path | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = field(default=None, repr=False)
    llm_model: str = "deepseek-flash"
    llm_json_mode: bool = True
    llm_timeout_seconds: float = 45.0
    embedding_enabled: bool = False
    embedding_base_url: str | None = None
    embedding_api_key: str | None = field(default=None, repr=False)
    embedding_model: str | None = None
    similarity_threshold: float = 0.86
    recency_half_life_days: float = 180.0
    max_context_chars: int = 6000
    log_level: str = "INFO"
    max_memory_chars: int = 20_000
    max_candidates_per_extraction: int = 20

    def __post_init__(self) -> None:
        data_dir = Path(self.data_dir).expanduser().resolve()
        object.__setattr__(self, "data_dir", data_dir)
        object.__setattr__(
            self,
            "project_root",
            Path(self.project_root).expanduser().resolve()
            if self.project_root
            else Path.cwd().resolve(),
        )
        object.__setattr__(
            self,
            "db_path",
            Path(self.db_path).expanduser().resolve() if self.db_path else data_dir / "memory.db",
        )
        object.__setattr__(
            self,
            "markdown_dir",
            Path(self.markdown_dir).expanduser().resolve()
            if self.markdown_dir
            else data_dir / "markdown",
        )
        object.__setattr__(
            self,
            "backup_dir",
            Path(self.backup_dir).expanduser().resolve()
            if self.backup_dir
            else data_dir / "backups",
        )
        object.__setattr__(
            self,
            "evolution_db_path",
            Path(self.evolution_db_path).expanduser().resolve()
            if self.evolution_db_path
            else data_dir / "evolution.db",
        )
        object.__setattr__(
            self,
            "evolution_backup_dir",
            Path(self.evolution_backup_dir).expanduser().resolve()
            if self.evolution_backup_dir
            else data_dir / "backups" / "evolution",
        )
        object.__setattr__(
            self, "similarity_threshold", min(max(self.similarity_threshold, 0.5), 0.99)
        )
        object.__setattr__(self, "max_context_chars", max(500, self.max_context_chars))

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> Settings:
        env = environ or os.environ
        return cls(
            data_dir=Path(env.get("PME_DATA_DIR", _default_data_dir())),
            project_root=Path(env["PME_PROJECT_ROOT"]) if env.get("PME_PROJECT_ROOT") else None,
            db_path=Path(env["PME_DB_PATH"]) if env.get("PME_DB_PATH") else None,
            markdown_dir=Path(env["PME_MARKDOWN_DIR"]) if env.get("PME_MARKDOWN_DIR") else None,
            backup_dir=Path(env["PME_BACKUP_DIR"]) if env.get("PME_BACKUP_DIR") else None,
            evolution_db_path=Path(env["PME_EVOLUTION_DB_PATH"])
            if env.get("PME_EVOLUTION_DB_PATH")
            else None,
            evolution_backup_dir=Path(env["PME_EVOLUTION_BACKUP_DIR"])
            if env.get("PME_EVOLUTION_BACKUP_DIR")
            else None,
            llm_base_url=(env.get("PME_LLM_BASE_URL") or None),
            llm_api_key=(env.get("PME_LLM_API_KEY") or env.get("DEEPSEEK_API_KEY") or None),
            llm_model=env.get("PME_LLM_MODEL", "deepseek-flash"),
            llm_json_mode=_as_bool(env.get("PME_LLM_JSON_MODE"), True),
            llm_timeout_seconds=float(env.get("PME_LLM_TIMEOUT_SECONDS", "45")),
            embedding_enabled=_as_bool(env.get("PME_EMBEDDING_ENABLED"), False),
            embedding_base_url=(env.get("PME_EMBEDDING_BASE_URL") or None),
            embedding_api_key=(env.get("PME_EMBEDDING_API_KEY") or None),
            embedding_model=(env.get("PME_EMBEDDING_MODEL") or None),
            similarity_threshold=float(env.get("PME_SIMILARITY_THRESHOLD", "0.86")),
            recency_half_life_days=float(env.get("PME_RECENCY_HALF_LIFE_DAYS", "180")),
            max_context_chars=int(env.get("PME_MAX_CONTEXT_CHARS", "6000")),
            log_level=env.get("PME_LOG_LEVEL", "INFO").upper(),
        )

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)

    @property
    def embedding_configured(self) -> bool:
        return bool(
            self.embedding_enabled
            and self.embedding_base_url
            and self.embedding_api_key
            and self.embedding_model
        )

    def ensure_directories(self) -> None:
        for path in (self.data_dir, self.db_path, self.markdown_dir, self.backup_dir):
            if path is None:
                continue
            if path.suffix:
                path.parent.mkdir(parents=True, exist_ok=True)
            else:
                path.mkdir(parents=True, exist_ok=True)
