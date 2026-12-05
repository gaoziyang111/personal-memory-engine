from __future__ import annotations

from pathlib import Path

import pytest

from memory_engine.config import Settings
from memory_engine.runtime import Runtime


@pytest.fixture()
def runtime(tmp_path: Path) -> Runtime:
    return Runtime.create(Settings(data_dir=tmp_path / "pme", llm_base_url=None, llm_api_key=None))


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "pme")
