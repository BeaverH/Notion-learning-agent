"""Thread metadata registry backed by LangGraph Store."""

from __future__ import annotations

from typing import Any, List, Optional
from uuid import uuid4

from .models import AgentState, ThreadRecord, utc_now

DEFAULT_USER_ID = "demo-user"


def thread_namespace(user_id: str) -> tuple[str, ...]:
    return ("users", user_id or DEFAULT_USER_ID, "threads")


def _item_to_thread(item: Any) -> ThreadRecord:
    value = dict(getattr(item, "value", item) or {})
    key = getattr(item, "key", None)
    if key and not value.get("id"):
        value["id"] = key
    return ThreadRecord.model_validate(value)


class ThreadRegistry:
    """Small metadata layer for frontend thread management."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def create(
        self,
        *,
        user_id: str = DEFAULT_USER_ID,
        title: str = "",
        topic: str = "",
        topic_labels: Optional[List[str]] = None,
        learning_goal: str = "",
        thread_id: Optional[str] = None,
    ) -> ThreadRecord:
        record = ThreadRecord(
            id=thread_id or uuid4().hex,
            user_id=user_id or DEFAULT_USER_ID,
            title=title or topic or "Untitled learning thread",
            topic=topic,
            topic_labels=topic_labels or [],
            learning_goal=learning_goal,
        )
        self.put(record)
        return record

    def put(self, record: ThreadRecord) -> ThreadRecord:
        record.updated_at = utc_now()
        self.store.put(thread_namespace(record.user_id), record.id, record.model_dump(mode="json"))
        return record

    def get(self, user_id: str, thread_id: str) -> Optional[ThreadRecord]:
        item = self.store.get(thread_namespace(user_id), thread_id)
        return _item_to_thread(item) if item else None

    def list(self, user_id: str = DEFAULT_USER_ID, *, include_archived: bool = False) -> List[ThreadRecord]:
        items = self.store.search(thread_namespace(user_id), limit=100)
        records = [_item_to_thread(item) for item in items]
        if not include_archived:
            records = [record for record in records if record.status != "archived"]
        return sorted(records, key=lambda record: record.updated_at, reverse=True)

    def rename(self, user_id: str, thread_id: str, title: str) -> Optional[ThreadRecord]:
        record = self.get(user_id, thread_id)
        if record is None:
            return None
        record.title = title.strip() or record.title
        return self.put(record)

    def archive(self, user_id: str, thread_id: str) -> Optional[ThreadRecord]:
        record = self.get(user_id, thread_id)
        if record is None:
            return None
        record.status = "archived"
        return self.put(record)

    def restore(self, user_id: str, thread_id: str) -> Optional[ThreadRecord]:
        record = self.get(user_id, thread_id)
        if record is None:
            return None
        record.status = "active"
        return self.put(record)

    def delete(self, user_id: str, thread_id: str) -> bool:
        if self.get(user_id, thread_id) is None:
            return False
        self.store.delete(thread_namespace(user_id), thread_id)
        return True

    def update_from_state(self, state: AgentState) -> Optional[ThreadRecord]:
        user_id = state.get("user_id", DEFAULT_USER_ID)
        thread_id = state.get("thread_id", "")
        if not thread_id:
            return None
        record = self.get(user_id, thread_id) or self.create(
            user_id=user_id,
            title=state.get("session_title", ""),
            topic=state.get("topic", ""),
            topic_labels=state.get("topic_labels", []),
            learning_goal=state.get("learning_goal", ""),
            thread_id=thread_id,
        )
        record.topic = state.get("topic", record.topic)
        record.topic_labels = state.get("topic_labels", record.topic_labels)
        record.learning_goal = state.get("learning_goal", record.learning_goal)
        record.title = state.get("session_title", record.title) or record.title
        record.current_checkpoint_index = int(state.get("current_checkpoint_index", 0))
        record.checkpoint_count = len(state.get("checkpoints", []))
        if state.get("session_status") == "completed":
            record.status = "completed"
        return self.put(record)
