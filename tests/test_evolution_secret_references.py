from __future__ import annotations

from memory_engine.security import scan_sensitive


def test_standalone_audit_ids_are_not_flagged_as_credentials() -> None:
    assert scan_sensitive("exp_ea51d7fd0c0b2a655fb05bf242fc959a") == []
    assert scan_sensitive("eval_b00cdd1f01c7c8a516f69f503773e27d") == []


def test_docs_reference_path_is_current_false_positive() -> None:
    findings = scan_sensitive("docs/evolution/3c-final-report.md")
    assert "high-entropy credential-like token" in findings


def test_simulated_credentials_are_still_rejected() -> None:
    assert "assigned secret" in scan_sensitive("api_key=" + ("a" * 32))
    assert "bearer token" in scan_sensitive("Bearer " + ("a" * 32))
