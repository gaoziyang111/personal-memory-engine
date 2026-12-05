from __future__ import annotations

import math
import re
from collections import Counter

from .errors import SensitiveContentError

_SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI/DeepSeek-style API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    (
        "assigned secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|access[_-]?token|refresh[_-]?token|password|passwd|pwd)"
            r"\s*[:=]\s*['\"]?([A-Za-z0-9_./+=\-]{8,})"
        ),
    ),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}")),
)


def _entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def scan_sensitive(value: str) -> list[str]:
    findings: list[str] = []
    for label, pattern in _SENSITIVE_PATTERNS:
        if pattern.search(value):
            findings.append(label)
    for token in re.findall(r"[A-Za-z0-9_./+=\-]{32,}", value):
        if (
            any(char.isdigit() for char in token)
            and any(char.isalpha() for char in token)
            and _entropy(token) >= 4.1
        ):
            findings.append("high-entropy credential-like token")
            break
    return sorted(set(findings))


def assert_no_secrets(value: str) -> None:
    findings = scan_sensitive(value)
    if findings:
        raise SensitiveContentError(
            "Refusing to persist credential-like content. Remove secrets before saving.",
            details={"findings": findings},
        )
