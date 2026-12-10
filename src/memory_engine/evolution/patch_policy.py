from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path, PurePosixPath, PureWindowsPath

from ..security import scan_sensitive
from .errors import EvolutionPatchPolicyError

MAX_PATCH_CHARS = 1_000_000


def validate_patch_paths(paths: Sequence[str], project_root: Path) -> tuple[str, ...]:
    root = Path(project_root).expanduser().resolve()
    if not paths:
        raise EvolutionPatchPolicyError("Patch must declare at least one affected file")

    normalized: list[str] = []
    for raw_path in paths:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise EvolutionPatchPolicyError("Patch path must be a non-empty string")
        if "\x00" in raw_path:
            raise EvolutionPatchPolicyError("Patch path contains a null byte")

        posix_path = PurePosixPath(raw_path.replace("\\", "/"))
        windows_path = PureWindowsPath(raw_path)
        if posix_path.is_absolute() or windows_path.is_absolute() or windows_path.drive:
            raise EvolutionPatchPolicyError(
                "Patch paths must be relative to the project root",
                details={"path": raw_path},
            )
        if ".." in posix_path.parts:
            raise EvolutionPatchPolicyError(
                "Patch path traversal is not allowed",
                details={"path": raw_path},
            )
        if posix_path.parts and posix_path.parts[0].lower() == ".git":
            raise EvolutionPatchPolicyError(
                "Patch must not target Git internal files",
                details={"path": raw_path},
            )
        if posix_path.name == ".env" or (
            posix_path.name.startswith(".env.") and posix_path.name != ".env.example"
        ):
            raise EvolutionPatchPolicyError(
                "Patch must not target secret-bearing environment files",
                details={"path": raw_path},
            )

        candidate = (root / Path(*posix_path.parts)).resolve(strict=False)
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise EvolutionPatchPolicyError(
                "Patch path resolves outside the project root",
                details={"path": raw_path, "resolved": str(candidate)},
            ) from exc
        normalized.append(candidate.relative_to(root).as_posix())

    return tuple(normalized)


def validate_patch_text(
    patch_text: str,
    affected_files: Sequence[str],
    project_root: Path,
) -> tuple[str, ...]:
    if not isinstance(patch_text, str) or not patch_text.strip():
        raise EvolutionPatchPolicyError("Patch text must be a non-empty string")
    if len(patch_text) > MAX_PATCH_CHARS:
        raise EvolutionPatchPolicyError(
            "Patch text exceeds the maximum allowed size",
            details={"characters": len(patch_text), "maximum": MAX_PATCH_CHARS},
        )
    findings = scan_sensitive(patch_text)
    if findings:
        raise EvolutionPatchPolicyError(
            "Patch contains credential-like content",
            details={"findings": findings},
        )
    return validate_patch_paths(affected_files, project_root)


def patch_content_hash(patch_text: str, affected_files: Sequence[str]) -> str:
    payload = json.dumps(
        {
            "affected_files": sorted(affected_files),
            "patch_text": patch_text,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_patch_hash(
    patch_text: str,
    affected_files: Sequence[str],
    expected_hash: str,
) -> None:
    actual_hash = patch_content_hash(patch_text, affected_files)
    if actual_hash != expected_hash:
        raise EvolutionPatchPolicyError(
            "Patch content no longer matches its approved hash",
            details={"expected_hash": expected_hash, "actual_hash": actual_hash},
        )
