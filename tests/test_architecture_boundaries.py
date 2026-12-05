from __future__ import annotations

from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "memory_engine"


def test_core_storage_do_not_import_provider_sdk_or_http_client():
    guarded = [
        PACKAGE / "core" / "memory_manager.py",
        PACKAGE / "core" / "backup.py",
        PACKAGE / "storage" / "database.py",
        PACKAGE / "storage" / "repository.py",
        PACKAGE / "retrieval" / "keyword.py",
    ]
    forbidden = ("import httpx", "from openai", "import openai", "deepseek.com")
    for path in guarded:
        source = path.read_text(encoding="utf-8").lower()
        for token in forbidden:
            assert token not in source, f"{path.name} contains provider coupling: {token}"


def test_llm_provider_settings_are_read_only_from_configuration():
    config = (PACKAGE / "config.py").read_text(encoding="utf-8")
    llm_client = (PACKAGE / "llm" / "client.py").read_text(encoding="utf-8")
    assert "PME_LLM_BASE_URL" in config
    assert "PME_LLM_MODEL" in config
    assert "https://api.deepseek.com" not in config
    assert "https://api.deepseek.com" not in llm_client
    assert "/chat/completions" in llm_client
    assert "/embeddings" in llm_client
