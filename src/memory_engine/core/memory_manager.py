from __future__ import annotations

import logging
from typing import Any

from ..config import Settings
from ..consolidation import ConsolidationService, DecisionType
from ..errors import ConflictError, NotFoundError, ProtectedOperationError
from ..models import (
    CreateMemoryResult,
    Memory,
    MemoryCategory,
    MemoryCreate,
    MemoryHistoryEntry,
    MemoryStatus,
    MemoryUpdate,
    utc_now,
)
from ..security import assert_no_secrets
from ..storage import MarkdownMirror, MemoryRepository, make_memory
from ..text import normalize_text

logger = logging.getLogger(__name__)


class MemoryManager:
    def __init__(
        self,
        repository: MemoryRepository,
        markdown: MarkdownMirror,
        settings: Settings,
        consolidation: ConsolidationService | None = None,
    ) -> None:
        self.repository = repository
        self.markdown = markdown
        self.settings = settings
        self.consolidation = consolidation or ConsolidationService(settings.similarity_threshold)

    def create_memory(
        self, request: MemoryCreate | dict[str, Any], *, actor: str = "codex"
    ) -> CreateMemoryResult:
        payload = (
            request if isinstance(request, MemoryCreate) else MemoryCreate.model_validate(request)
        )
        content = payload.content.strip()
        if not normalize_text(content):
            raise ValueError("memory content cannot be blank")
        assert_no_secrets(content)

        metadata = dict(payload.metadata)
        if payload.idempotency_key:
            metadata["idempotency_key"] = payload.idempotency_key
        observed_at = payload.observed_at or utc_now()
        prior_provenance = metadata.get("provenance", {})
        metadata["provenance"] = {
            **prior_provenance,
            "source": payload.source,
            "source_ref": payload.source_ref,
            "observed_at": observed_at,
            "assertion_type": payload.assertion_type.value,
            "stability": payload.stability.value,
            "quality_score": payload.quality_score,
        }

        memory, normalized, digest = make_memory(
            content=content,
            category=payload.category,
            tags=payload.tags,
            importance=payload.importance,
            confidence=payload.confidence,
            source=payload.source,
            subject=payload.subject,
            project=payload.project,
            metadata=metadata,
            assertion_type=payload.assertion_type,
            stability=payload.stability,
            quality_score=payload.quality_score,
            observed_at=observed_at,
            source_ref=payload.source_ref,
        )
        replaced: list[str] = []
        try:
            with self.repository.transaction() as connection:
                if payload.idempotency_key:
                    row = connection.execute(
                        "SELECT memory_id FROM memories WHERE status = 'active' "
                        "AND json_extract(metadata_json, '$.idempotency_key') = ? LIMIT 1",
                        (payload.idempotency_key,),
                    ).fetchone()
                    if row:
                        existing = self.repository.get_memory(row["memory_id"], conn=connection)
                        return CreateMemoryResult(
                            memory=existing,
                            created=False,
                            consolidated=True,
                            markdown_synced=True,
                            warning="idempotency key matched an existing memory",
                        )

                exact = self.repository.find_active_exact(payload.category, digest, conn=connection)
                if exact:
                    previous_exact = exact.model_copy(deep=True)
                    exact.tags = self._merge_tags(exact.tags, payload.tags)
                    exact.importance = max(exact.importance, payload.importance)
                    exact.confidence = max(exact.confidence, payload.confidence)
                    exact.metadata = {
                        **exact.metadata,
                        **metadata,
                        "last_operation": "duplicate_merge",
                    }
                    exact.updated_at = utc_now()
                    exact.version += 1
                    self.repository.update_memory(
                        exact, normalized_content=normalized, content_hash=digest, conn=connection
                    )
                    self.repository.add_history(
                        memory_id=exact.memory_id,
                        operation="merge",
                        actor=actor,
                        reason="exact duplicate; merged metadata",
                        previous_snapshot=previous_exact,
                        snapshot=exact,
                        conn=connection,
                    )
                    self.repository.add_audit(
                        action="memory.merge",
                        actor=actor,
                        memory_id=exact.memory_id,
                        details={"reason": "exact_duplicate"},
                        conn=connection,
                    )
                    result_memory = exact
                    created = False
                    consolidated = True
                else:
                    existing_active = self.repository.list_memories(
                        status=MemoryStatus.ACTIVE, limit=1000, conn=connection
                    )
                    decision = self.consolidation.evaluate(
                        new_content=content,
                        new_category=payload.category,
                        new_confidence=payload.confidence,
                        new_subject=memory.subject,
                        existing=existing_active,
                    )
                    if decision.decision == DecisionType.CONFLICT_PENDING and decision.existing:
                        raise ConflictError(
                            "A conflicting lower-confidence memory exists; review it instead of overwriting.",
                            details={
                                "existing_memory_id": decision.existing.memory_id,
                                "reason": decision.reason,
                            },
                        )
                    if decision.decision == DecisionType.MERGE and decision.existing:
                        previous_merged = decision.existing.model_copy(deep=True)
                        merged = decision.existing
                        merged.tags = self._merge_tags(merged.tags, payload.tags)
                        merged.importance = max(merged.importance, payload.importance)
                        merged.confidence = max(merged.confidence, payload.confidence)
                        merged.metadata = {
                            **merged.metadata,
                            **metadata,
                            "last_operation": "similarity_merge",
                        }
                        merged.updated_at = utc_now()
                        merged.version += 1
                        self.repository.update_memory(merged, conn=connection)
                        self.repository.add_history(
                            memory_id=merged.memory_id,
                            operation="merge",
                            actor=actor,
                            reason=decision.reason,
                            previous_snapshot=previous_merged,
                            snapshot=merged,
                            conn=connection,
                        )
                        self.repository.add_audit(
                            action="memory.merge",
                            actor=actor,
                            memory_id=merged.memory_id,
                            details={"similarity": decision.similarity, "reason": decision.reason},
                            conn=connection,
                        )
                        result_memory = merged
                        created = False
                        consolidated = True
                    else:
                        if decision.decision == DecisionType.SUPERSEDE and decision.existing:
                            previous = decision.existing.model_copy(deep=True)
                            previous.status = MemoryStatus.SUPERSEDED
                            previous.updated_at = utc_now()
                            previous.version += 1
                            previous.metadata = {
                                **previous.metadata,
                                "superseded_by": memory.memory_id,
                                "superseded_reason": decision.reason,
                            }
                            self.repository.update_memory(previous, conn=connection)
                            self.repository.add_history(
                                memory_id=previous.memory_id,
                                operation="supersede",
                                actor=actor,
                                reason=decision.reason,
                                snapshot=previous,
                                previous_snapshot=decision.existing,
                                conn=connection,
                            )
                            self.repository.add_audit(
                                action="memory.supersede",
                                actor=actor,
                                memory_id=previous.memory_id,
                                details={"replacement_memory_id": memory.memory_id},
                                conn=connection,
                            )
                            replaced.append(previous.memory_id)
                        self.repository.insert_memory(
                            memory,
                            normalized_content=normalized,
                            content_hash=digest,
                            conn=connection,
                        )
                        self.repository.add_history(
                            memory_id=memory.memory_id,
                            operation="create",
                            actor=actor,
                            reason=decision.reason,
                            snapshot=memory,
                            conn=connection,
                        )
                        self.repository.add_audit(
                            action="memory.create",
                            actor=actor,
                            memory_id=memory.memory_id,
                            details={
                                "category": memory.category.value,
                                "source": memory.source,
                                "replaced": replaced,
                            },
                            conn=connection,
                        )
                        result_memory = memory
                        created = True
                        consolidated = bool(replaced)
        except Exception as exc:
            if isinstance(exc, ConflictError):
                raise
            from ..errors import MemoryEngineError

            if isinstance(exc, MemoryEngineError):
                raise
            logger.exception("memory write failed")
            raise

        synced, warning = self._sync_markdown_safely()
        return CreateMemoryResult(
            memory=result_memory,
            created=created,
            consolidated=consolidated,
            replaced_memory_ids=replaced,
            markdown_synced=synced,
            warning=warning,
        )

    def update_memory(
        self,
        memory_id: str,
        update: MemoryUpdate | dict[str, Any],
        *,
        actor: str = "codex",
    ) -> Memory:
        payload = (
            update if isinstance(update, MemoryUpdate) else MemoryUpdate.model_validate(update)
        )
        with self.repository.transaction() as connection:
            previous = self.repository.get_memory(memory_id, conn=connection)
            if previous.status == MemoryStatus.DELETED:
                raise ConflictError(
                    "cannot update a deleted memory", details={"memory_id": memory_id}
                )
            if previous.status == MemoryStatus.SUPERSEDED:
                raise ConflictError(
                    "cannot update a superseded memory; create a new current memory instead",
                    details={"memory_id": memory_id},
                )
            if (
                payload.expected_version is not None
                and payload.expected_version != previous.version
            ):
                raise ConflictError(
                    "memory changed since it was read; refresh before updating",
                    details={
                        "expected_version": payload.expected_version,
                        "actual_version": previous.version,
                    },
                )

            updated = previous.model_copy(deep=True)
            if payload.content is not None:
                content = payload.content.strip()
                if not normalize_text(content):
                    raise ValueError("memory content cannot be blank")
                assert_no_secrets(content)
                updated.content = content
            if payload.category is not None:
                updated.category = payload.category
            if payload.tags is not None:
                updated.tags = payload.tags
            if payload.importance is not None:
                updated.importance = payload.importance
            if payload.confidence is not None:
                updated.confidence = payload.confidence
            if payload.subject is not None:
                updated.subject = payload.subject.strip() or None
            if payload.project is not None:
                updated.project = payload.project.strip() or None
            if payload.metadata is not None:
                updated.metadata = payload.metadata

            normalized = normalize_text(updated.content)
            digest = self._hash(updated.category, normalized)
            duplicate = self.repository.find_active_exact(updated.category, digest, conn=connection)
            if duplicate and duplicate.memory_id != memory_id:
                raise ConflictError(
                    "update would duplicate another active memory",
                    details={"duplicate_memory_id": duplicate.memory_id},
                )

            updated.updated_at = utc_now()
            updated.version += 1
            self.repository.update_memory(
                updated,
                normalized_content=normalized,
                content_hash=digest,
                conn=connection,
            )
            self.repository.add_history(
                memory_id=memory_id,
                operation="update",
                actor=actor,
                reason="manual update",
                previous_snapshot=previous,
                snapshot=updated,
                conn=connection,
            )
            self.repository.add_audit(
                action="memory.update",
                actor=actor,
                memory_id=memory_id,
                details={"previous_version": previous.version, "new_version": updated.version},
                conn=connection,
            )
        self._sync_markdown_safely()
        return updated

    def delete_memory(
        self,
        memory_id: str,
        *,
        hard: bool = False,
        confirmation: str | None = None,
        actor: str = "codex",
    ) -> dict[str, Any]:
        with self.repository.transaction() as connection:
            memory = self.repository.get_memory(memory_id, conn=connection)
            if hard:
                if confirmation != memory_id:
                    raise ProtectedOperationError(
                        "hard delete requires confirmation equal to the exact memory_id",
                        details={"memory_id": memory_id},
                    )
                self.repository.add_audit(
                    action="memory.hard_delete",
                    actor=actor,
                    memory_id=memory_id,
                    details={"content": memory.content[:500]},
                    conn=connection,
                )
                self.repository.add_history(
                    memory_id=memory_id,
                    operation="hard_delete",
                    actor=actor,
                    reason="explicit confirmed hard delete",
                    previous_snapshot=memory,
                    conn=connection,
                )
                self.repository.delete_memory_row(memory_id, conn=connection)
                result = {
                    "memory_id": memory_id,
                    "deleted": True,
                    "hard": True,
                    "already_deleted": False,
                }
            elif memory.status == MemoryStatus.DELETED:
                result = {
                    "memory_id": memory_id,
                    "deleted": True,
                    "hard": False,
                    "already_deleted": True,
                }
            else:
                previous = memory.model_copy(deep=True)
                memory.status = MemoryStatus.DELETED
                memory.deleted_at = utc_now()
                memory.updated_at = memory.deleted_at
                memory.version += 1
                self.repository.update_memory(memory, conn=connection)
                self.repository.add_history(
                    memory_id=memory_id,
                    operation="delete",
                    actor=actor,
                    reason="soft delete",
                    previous_snapshot=previous,
                    snapshot=memory,
                    conn=connection,
                )
                self.repository.add_audit(
                    action="memory.delete",
                    actor=actor,
                    memory_id=memory_id,
                    details={"mode": "soft"},
                    conn=connection,
                )
                result = {
                    "memory_id": memory_id,
                    "deleted": True,
                    "hard": False,
                    "already_deleted": False,
                }
        self._sync_markdown_safely()
        return result

    def get_memory(self, memory_id: str, *, include_deleted: bool = True) -> Memory:
        memory = self.repository.get_memory(memory_id)
        if not include_deleted and memory.status == MemoryStatus.DELETED:
            raise NotFoundError(
                f"memory {memory_id!r} was not found", details={"memory_id": memory_id}
            )
        return memory

    def list_memories(
        self,
        *,
        category: MemoryCategory | str | None = None,
        status: MemoryStatus | str | None = MemoryStatus.ACTIVE,
        tags: list[str] | None = None,
        limit: int = 100,
    ) -> list[Memory]:
        parsed_category = MemoryCategory.parse(category) if category else None
        parsed_status = MemoryStatus(status) if isinstance(status, str) else status
        return self.repository.list_memories(
            category=parsed_category,
            status=parsed_status,
            tags=tags,
            limit=limit,
        )

    def get_history(self, memory_id: str, limit: int = 100) -> list[MemoryHistoryEntry]:
        return self.repository.get_history(memory_id, limit=limit)

    def get_user_profile(self) -> list[Memory]:
        return self.repository.list_memories(
            category=MemoryCategory.PROFILE, status=MemoryStatus.ACTIVE, limit=200
        )

    def get_project_context(self, project_name: str) -> list[Memory]:
        query = normalize_text(project_name)
        active = self.repository.list_memories(status=MemoryStatus.ACTIVE, limit=1000)
        matches = []
        for memory in active:
            haystack = normalize_text(
                " ".join(
                    [
                        memory.project or "",
                        memory.subject or "",
                        memory.content,
                        " ".join(memory.tags),
                    ]
                )
            )
            if query in haystack:
                matches.append(memory)
        order = {
            MemoryCategory.STATE: 0,
            MemoryCategory.GOAL: 1,
            MemoryCategory.EPISODIC: 2,
            MemoryCategory.PROFILE: 3,
        }
        return sorted(
            matches, key=lambda item: (order[item.category], -item.importance, item.updated_at)
        )[:50]

    def get_learning_progress(self, subject: str) -> list[Memory]:
        query = normalize_text(subject)
        active = self.repository.list_memories(status=MemoryStatus.ACTIVE, limit=1000)
        matches = []
        for memory in active:
            haystack = normalize_text(
                " ".join([memory.subject or "", memory.content, " ".join(memory.tags)])
            )
            if query in haystack and memory.category in {
                MemoryCategory.STATE,
                MemoryCategory.GOAL,
                MemoryCategory.EPISODIC,
            }:
                matches.append(memory)
        return sorted(matches, key=lambda item: (-item.importance, item.updated_at))[:50]

    def get_stats(self) -> dict[str, Any]:
        stats = self.repository.stats()
        stats["markdown_dir"] = str(self.settings.markdown_dir)
        stats["llm_configured"] = self.settings.llm_configured
        stats["embedding_configured"] = self.settings.embedding_configured
        return stats

    def sync_markdown(self) -> dict[str, int]:
        active = self.repository.list_memories(status=MemoryStatus.ACTIVE, limit=10_000)
        return self.markdown.sync(active)

    def _sync_markdown_safely(self) -> tuple[bool, str | None]:
        try:
            self.sync_markdown()
            return True, None
        except Exception as exc:
            logger.exception("markdown projection failed")
            return False, f"SQLite write succeeded but Markdown sync failed: {exc}"

    @staticmethod
    def _merge_tags(existing: list[str], incoming: list[str]) -> list[str]:
        return list(dict.fromkeys([*existing, *incoming]))

    @staticmethod
    def _hash(category: MemoryCategory, normalized_content: str) -> str:
        import hashlib

        return hashlib.sha256(f"{category.value}\0{normalized_content}".encode()).hexdigest()
