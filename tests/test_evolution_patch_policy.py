from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from memory_engine.evolution.errors import EvolutionPatchPolicyError
from memory_engine.evolution.patch_policy import (
    patch_content_hash,
    validate_patch_paths,
    validate_patch_text,
    verify_patch_hash,
)


def test_valid_patch_paths_and_hash_are_stable(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    paths = validate_patch_paths(["src/example.py", "tests/example_test.py"], root)
    assert paths == ("src/example.py", "tests/example_test.py")

    patch = "*** Begin Patch\n*** Update File: src/example.py\n@@\n-old\n+new\n*** End Patch\n"
    validated_paths = validate_patch_text(patch, ["src/example.py"], root)
    content_hash = patch_content_hash(patch, validated_paths)

    assert validated_paths == ("src/example.py",)
    assert content_hash == patch_content_hash(patch, validated_paths)
    verify_patch_hash(patch, validated_paths, content_hash)


def test_patch_content_hash_changes_when_content_changes(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    original = "*** Begin Patch\n*** Update File: src/example.py\n@@\n-old\n+new\n*** End Patch\n"
    changed = original.replace("+new", "+changed")
    files = ("src/example.py",)
    original_hash = patch_content_hash(original, files)

    with pytest.raises(EvolutionPatchPolicyError):
        verify_patch_hash(changed, files, original_hash)


@pytest.mark.parametrize(
    "path",
    [
        "../outside.py",
        "src/../../outside.py",
        "C:\\Windows\\System32\\example.py",
        "/etc/passwd",
        ".git/config",
        ".env",
    ],
)
def test_patch_paths_outside_or_sensitive_are_rejected(tmp_path: Path, path: str) -> None:
    root = tmp_path / "project"
    root.mkdir()

    with pytest.raises(EvolutionPatchPolicyError):
        validate_patch_paths([path], root)


def test_patch_with_credential_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    patch = "*** Begin Patch\n+API_KEY=sk-" + ("a" * 32) + "\n*** End Patch\n"

    with pytest.raises(EvolutionPatchPolicyError):
        validate_patch_text(patch, ["src/example.py"], root)


def test_patch_policy_exposes_no_apply_or_execute_helpers() -> None:
    policy = importlib.import_module("memory_engine.evolution.patch_policy")

    assert not hasattr(policy, "apply_patch")
    assert not hasattr(policy, "execute_patch")
