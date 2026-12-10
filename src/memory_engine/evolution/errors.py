from __future__ import annotations

from ..errors import ErrorCode, MemoryEngineError


class EvolutionError(MemoryEngineError):
    """Base class for Evolution persistence errors."""

    code = ErrorCode.STORAGE


class EvolutionValidationError(EvolutionError):
    """Raised when Evolution domain data violates a safety rule."""


class EvolutionSchemaError(EvolutionError):
    """Raised when the Evolution database schema is unknown or incompatible."""


class EvolutionMigrationError(EvolutionError):
    """Raised when an Evolution migration cannot be applied safely."""


class EvolutionBackupError(EvolutionError):
    """Raised when an Evolution backup or restore operation is unsafe."""


class EvolutionPatchPolicyError(EvolutionError):
    """Raised when a candidate patch violates the safety policy."""


class EvolutionProposalQualityError(EvolutionError):
    """Raised when a Proposal fails required quality checks before submission."""


class EvolutionExecutionError(EvolutionError):
    """Raised when controlled improvement execution cannot proceed safely."""
