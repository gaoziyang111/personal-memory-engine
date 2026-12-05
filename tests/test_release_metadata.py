from __future__ import annotations

import tomllib
from pathlib import Path

import memory_engine

ROOT = Path(__file__).resolve().parents[1]


def test_public_release_metadata_is_consistent():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    assert memory_engine.__version__ == version
    assert project["license"] == "Apache-2.0"
    assert f"Current version: **{version}**" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"当前版本：**{version}**" in (ROOT / "README_CN.md").read_text(encoding="utf-8")
    assert f"## [{version}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
