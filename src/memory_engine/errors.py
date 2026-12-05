from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    VALIDATION = "validation_error"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    SENSITIVE_CONTENT = "sensitive_content"
    STORAGE = "storage_error"
    LLM_UNAVAILABLE = "llm_unavailable"
    LLM_INVALID_RESPONSE = "llm_invalid_response"
    PROTECTED_OPERATION = "protected_operation"
    BACKUP = "backup_error"


class MemoryEngineError(Exception):
    code = ErrorCode.VALIDATION

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict:
        return {
            "ok": False,
            "code": self.code.value,
            "error": self.message,
            "details": self.details,
        }


class NotFoundError(MemoryEngineError):
    code = ErrorCode.NOT_FOUND


class ConflictError(MemoryEngineError):
    code = ErrorCode.CONFLICT


class SensitiveContentError(MemoryEngineError):
    code = ErrorCode.SENSITIVE_CONTENT


class StorageError(MemoryEngineError):
    code = ErrorCode.STORAGE


class LLMUnavailableError(MemoryEngineError):
    code = ErrorCode.LLM_UNAVAILABLE


class LLMInvalidResponseError(MemoryEngineError):
    code = ErrorCode.LLM_INVALID_RESPONSE


class ProtectedOperationError(MemoryEngineError):
    code = ErrorCode.PROTECTED_OPERATION


class BackupError(MemoryEngineError):
    code = ErrorCode.BACKUP
