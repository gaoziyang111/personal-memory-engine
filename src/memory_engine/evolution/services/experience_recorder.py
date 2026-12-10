from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from ...errors import ConflictError
from ..models import (
    Experience,
    ExperienceCreate,
    ExperienceOutcome,
    ExperienceUpdate,
    RecordExperienceResult,
)
from ..models.common import utc_now
from ..repositories import ExperienceRepository


class ExperienceRecorder:
    """Pure-rule Experience recording service. It does not call an LLM."""

    def __init__(self, repository: ExperienceRepository) -> None:
        self.repository = repository

    def record_experience(
        self,
        *,
        task_type: str,
        task_summary: str,
        outcome: ExperienceOutcome | str,
        lesson: str = "",
        failure_category: str | None = None,
        metadata: dict | None = None,
        idempotency_key: str | None = None,
    ) -> RecordExperienceResult:
        request = ExperienceCreate(
            task_type=task_type,
            task_summary=task_summary,
            outcome=outcome,
            lesson=lesson,
            failure_category=failure_category,
            metadata=metadata or {},
            idempotency_key=idempotency_key,
        )
        now = utc_now()
        experience = Experience(
            experience_id=_experience_id(request.idempotency_key),
            task_type=request.task_type.strip(),
            task_summary=request.task_summary.strip(),
            outcome=request.outcome,
            failure_category=request.failure_category,
            lesson=request.lesson,
            metadata=request.metadata,
            created_at=now,
            updated_at=now,
        )

        with self.repository.database.transaction() as connection:
            existing = self.repository.find_experience(experience.experience_id, conn=connection)
            if existing is not None:
                if _same_experience_content(existing, experience):
                    return RecordExperienceResult(experience=existing, created=False)
                raise ConflictError(
                    "idempotency key was already used for different experience content",
                    details={"experience_id": existing.experience_id},
                )
            self.repository.insert_experience(experience, conn=connection)
        return RecordExperienceResult(experience=experience, created=True)

    def get_experience(self, experience_id: str) -> Experience:
        return self.repository.get_experience(experience_id)

    def list_experiences(
        self,
        *,
        task_type: str | None = None,
        outcome: ExperienceOutcome | str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Experience]:
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        if offset < 0:
            raise ValueError("offset must be non-negative")
        from_time = _normalize_time(created_from, "created_from")
        to_time = _normalize_time(created_to, "created_to")
        if from_time and to_time and from_time > to_time:
            raise ValueError("created_from must not be after created_to")
        parsed_outcome = ExperienceOutcome(outcome) if outcome is not None else None
        return self.repository.list_experiences(
            task_type=task_type.strip() if task_type else None,
            outcome=parsed_outcome,
            created_from=from_time,
            created_to=to_time,
            limit=limit,
            offset=offset,
        )

    def update_experience(
        self,
        experience_id: str,
        update: ExperienceUpdate | dict,
    ) -> Experience:
        payload = (
            update
            if isinstance(update, ExperienceUpdate)
            else ExperienceUpdate.model_validate(update)
        )
        fields = payload.model_dump(exclude_unset=True)
        if "lesson" in fields and fields["lesson"] is None:
            raise ValueError("lesson cannot be null")
        if "metadata" in fields and fields["metadata"] is None:
            raise ValueError("metadata cannot be null")

        with self.repository.database.transaction() as connection:
            existing = self.repository.get_experience(experience_id, conn=connection)
            if existing.outcome == ExperienceOutcome.SUCCESS and fields.get("failure_category"):
                raise ValueError("failure_category must be empty for successful experiences")
            return self.repository.update_experience(
                experience_id,
                fields=fields,
                updated_at=utc_now(),
                conn=connection,
            )


def _experience_id(idempotency_key: str | None) -> str:
    if idempotency_key:
        digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:32]
        return f"exp_{digest}"
    return f"exp_{uuid.uuid4().hex}"


def _same_experience_content(left: Experience, right: Experience) -> bool:
    return (
        left.task_type == right.task_type
        and left.task_summary == right.task_summary
        and left.outcome == right.outcome
        and (left.failure_category or None) == (right.failure_category or None)
        and left.lesson == right.lesson
        and left.metadata == right.metadata
    )


def _normalize_time(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
