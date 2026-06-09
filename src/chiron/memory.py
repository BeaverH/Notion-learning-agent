"""Long-term memory helpers backed by LangGraph Store."""

from __future__ import annotations

from typing import Any, Iterable, List, Optional

from .models import AgentState, MemoryRecord, MemoryUpdate, utc_now

MEMORY_LIMIT = 20
DEFAULT_USER_ID = "demo-user"


def memory_namespace(user_id: str) -> tuple[str, ...]:
    return ("users", user_id or DEFAULT_USER_ID, "memories")


def _item_to_record(item: Any) -> MemoryRecord:
    value = dict(getattr(item, "value", item) or {})
    key = getattr(item, "key", None)
    if key and not value.get("id"):
        value["id"] = key
    return MemoryRecord.model_validate(value)


def _memory_summary(record: MemoryRecord) -> str:
    return f"{record.kind}: {record.text}"


class MemoryManager:
    """CRUD and agent-side extraction for long-term memory records."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def list_records(self, user_id: str = DEFAULT_USER_ID, *, include_archived: bool = False) -> List[MemoryRecord]:
        items = self.store.search(memory_namespace(user_id), limit=MEMORY_LIMIT)
        records = [_item_to_record(item) for item in items]
        if include_archived:
            return records
        return [record for record in records if not record.archived]

    def search_records(self, user_id: str, query: str = "", *, limit: int = 6) -> List[MemoryRecord]:
        items = self.store.search(memory_namespace(user_id), query=query or None, limit=limit)
        return [record for record in (_item_to_record(item) for item in items) if not record.archived]

    def get_record(self, user_id: str, memory_id: str) -> Optional[MemoryRecord]:
        item = self.store.get(memory_namespace(user_id), memory_id)
        return _item_to_record(item) if item else None

    def put_record(self, record: MemoryRecord) -> MemoryRecord:
        record.updated_at = utc_now()
        self.store.put(memory_namespace(record.user_id), record.id, record.model_dump(mode="json"))
        return record

    def archive_record(self, user_id: str, memory_id: str) -> Optional[MemoryRecord]:
        record = self.get_record(user_id, memory_id)
        if record is None:
            return None
        record.archived = True
        return self.put_record(record)

    def delete_record(self, user_id: str, memory_id: str) -> None:
        self.store.delete(memory_namespace(user_id), memory_id)

    def propose_updates(self, state: AgentState) -> List[MemoryUpdate]:
        user_id = state.get("user_id", DEFAULT_USER_ID)
        thread_id = state.get("thread_id", "")
        verification = state.get("verification")
        if verification is None:
            return []

        index = int(state.get("current_checkpoint_index", 0))
        checkpoints = state.get("checkpoints", [])
        checkpoint = checkpoints[index] if 0 <= index < len(checkpoints) else None
        checkpoint_id = checkpoint.concept if checkpoint else str(index)
        evidence = [state.get("current_answer", ""), verification.feedback]

        updates: List[MemoryUpdate] = []
        if verification.passed and checkpoint:
            updates.append(
                MemoryUpdate(
                    operation="create",
                    draft=MemoryRecord(
                        user_id=user_id,
                        kind="mastery",
                        text=f"Understands {checkpoint.concept}.",
                        confidence=max(0.70, verification.mastery_score),
                        evidence=[item for item in evidence if item],
                        source_thread_ids=[thread_id] if thread_id else [],
                        source_checkpoint_ids=[checkpoint_id],
                    ),
                    rationale="A passed teach-back answer is durable evidence of mastery.",
                )
            )

        if verification.missing_key_points:
            updates.append(
                MemoryUpdate(
                    operation="create",
                    draft=MemoryRecord(
                        user_id=user_id,
                        kind="weakness",
                        text="Needs reinforcement on: " + "; ".join(verification.missing_key_points),
                        confidence=max(0.55, 1.0 - verification.mastery_score),
                        evidence=[item for item in evidence if item],
                        source_thread_ids=[thread_id] if thread_id else [],
                        source_checkpoint_ids=[checkpoint_id],
                    ),
                    rationale="Verifier found missing key points during teach-back.",
                )
            )

        if verification.misconception_detected:
            updates.append(
                MemoryUpdate(
                    operation="create",
                    draft=MemoryRecord(
                        user_id=user_id,
                        kind="misconception",
                        text=f"Possible misconception: {verification.misconception_type}.",
                        confidence=0.80,
                        evidence=[item for item in evidence if item],
                        source_thread_ids=[thread_id] if thread_id else [],
                        source_checkpoint_ids=[checkpoint_id],
                    ),
                    rationale="Verifier explicitly detected a misconception.",
                )
            )
        return updates

    def commit_updates(self, updates: Iterable[MemoryUpdate]) -> List[str]:
        committed: List[str] = []
        for update in updates:
            if update.operation == "create" and update.draft is not None:
                record = self.put_record(update.draft)
                update.target_id = record.id
                update.committed = True
                committed.append(record.id)
            elif update.operation == "archive" and update.target_id and update.draft:
                if self.archive_record(update.draft.user_id, update.target_id):
                    update.committed = True
                    committed.append(update.target_id)
            elif update.operation in {"update", "merge"} and update.draft is not None:
                record = self.put_record(update.draft)
                update.target_id = record.id
                update.committed = True
                committed.append(record.id)
        return committed

    def summarize_for_notion(self, records: Iterable[MemoryRecord]) -> List[str]:
        return [_memory_summary(record) for record in records if not record.archived]
