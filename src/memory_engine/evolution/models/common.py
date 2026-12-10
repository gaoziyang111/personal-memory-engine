from __future__ import annotations

from datetime import UTC, datetime

from ...security import scan_sensitive
from ..errors import EvolutionValidationError


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_sha256(value: str, *, field_name: str) -> str:
    normalized = value.strip().lower()
    if len(normalized) != 64 or any(char not in "0123456789abcdef" for char in normalized):
        raise ValueError(f"{field_name} must be a 64-character lowercase SHA-256 hex digest")
    return normalized


def ensure_no_secrets(*values: str | None) -> None:
    findings: set[str] = set()
    for value in values:
        if value:
            findings.update(scan_sensitive(value))
    if findings:
        raise EvolutionValidationError(
            "Text contains credential-like content",
            details={"findings": sorted(findings)},
        )


def ensure_no_secrets_deep(value: object) -> None:
    strings: list[str] = []
    _collect_strings(value, strings)
    ensure_no_secrets(*strings)


def _collect_strings(value: object, output: list[str]) -> None:
    if isinstance(value, str):
        output.append(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                output.append(key)
            _collect_strings(item, output)
    elif isinstance(value, list | tuple | set):
        for item in value:
            _collect_strings(item, output)
