"""Core data models for the Chiron learning workflow."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, TypedDict
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(timezone.utc)


class LearningCheckpoint(BaseModel):
    """A teach-back checkpoint that can be stored in Notion."""

    concept: str = Field(..., description="Checkpoint concept/title.")
    teach_back_question: str = Field(..., description="Question the learner answers.")
    pass_criteria: List[str] = Field(default_factory=list)
    sub_checkpoints: List[str] = Field(default_factory=list)
    todos: List[str] = Field(default_factory=list)
    common_misconceptions: List[str] = Field(default_factory=list)

    @field_validator("pass_criteria", "sub_checkpoints", "todos", "common_misconceptions", mode="before")
    @classmethod
    def _listify(cls, value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(item) for item in value]


class Checkpoints(BaseModel):
    """Container for generated checkpoints."""

    checkpoints: List[LearningCheckpoint] = Field(default_factory=list)


class LearningVerification(BaseModel):
    """Structured verifier result for one learner answer."""

    passed: bool = False
    mastery_score: float = Field(..., ge=0.0, le=1.0)
    missing_key_points: List[str] = Field(default_factory=list)
    misconception_detected: bool = False
    misconception_type: str = "none"
    feedback: str = ""

    @field_validator("missing_key_points", mode="before")
    @classmethod
    def _missing_listify(cls, value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(item) for item in value]

    @field_validator("misconception_type", mode="before")
    @classmethod
    def _nullable_misconception_type(cls, value: Any) -> str:
        if value is None or value == "":
            return "none"
        return str(value)

    @field_validator("feedback", mode="before")
    @classmethod
    def _nullable_feedback(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @property
    def pass_checkpoint(self) -> bool:
        """Backward-compatible alias for the old notebook naming."""

        return self.passed


class ReflectionOutput(BaseModel):
    """Follow-up work generated after a failed checkpoint attempt."""

    root_cause: str = ""
    feedback: str = ""
    sub_checkpoints: List[str] = Field(default_factory=list)
    todos: List[str] = Field(default_factory=list)


class PlannerOutput(BaseModel):
    """Visible plan for the current graph run."""

    action: str = "start_session"
    goal: str = ""
    steps: List[str] = Field(default_factory=list)
    tool_names: List[str] = Field(default_factory=list)
    success_criteria: List[str] = Field(default_factory=list)

    @field_validator("steps", "tool_names", "success_criteria", mode="before")
    @classmethod
    def _listify(cls, value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(item) for item in value]


class ToolEvent(BaseModel):
    """Small event shown in the frontend execution panel."""

    name: str
    status: Literal["pending", "running", "succeeded", "failed"] = "succeeded"
    summary: str = ""
    payload: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


MemoryKind = Literal["preference", "weakness", "mastery", "misconception", "learning_plan", "note"]


class MemoryRecord(BaseModel):
    """Long-term memory item owned by the learning agent, not by Notion."""

    id: str = Field(default_factory=lambda: uuid4().hex)
    user_id: str = "demo-user"
    kind: MemoryKind = "note"
    text: str
    confidence: float = Field(default=0.70, ge=0.0, le=1.0)
    evidence: List[str] = Field(default_factory=list)
    source_thread_ids: List[str] = Field(default_factory=list)
    source_checkpoint_ids: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    archived: bool = False

    @field_validator("evidence", "source_thread_ids", "source_checkpoint_ids", mode="before")
    @classmethod
    def _listify(cls, value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(item) for item in value]


class MemoryUpdate(BaseModel):
    """Proposed or committed edit against long-term memory."""

    operation: Literal["create", "update", "merge", "archive", "delete"] = "create"
    target_id: Optional[str] = None
    draft: Optional[MemoryRecord] = None
    rationale: str = ""
    committed: bool = False


class ThreadRecord(BaseModel):
    """Thread metadata shown in the frontend sidebar."""

    id: str = Field(default_factory=lambda: uuid4().hex)
    user_id: str = "demo-user"
    title: str = "Untitled learning thread"
    topic: str = ""
    topic_labels: List[str] = Field(default_factory=list)
    learning_goal: str = ""
    status: Literal["active", "archived", "completed"] = "active"
    current_checkpoint_index: int = 0
    checkpoint_count: int = 0
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("topic_labels", mode="before")
    @classmethod
    def _topic_labels_listify(cls, value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return [str(item).strip() for item in value if str(item).strip()]

    @property
    def progress_label(self) -> str:
        if self.checkpoint_count <= 0:
            return "0/0"
        shown = min(self.current_checkpoint_index + 1, self.checkpoint_count)
        return f"{shown}/{self.checkpoint_count}"


class AgentState(TypedDict, total=False):
    """State passed between Chiron node functions."""

    action: Literal["start_session", "submit_answer", "advance_checkpoint", "refresh_memory"]
    user_id: str
    thread_id: str
    session_title: str
    session_status: str
    topic: str
    topic_labels: List[str]
    learning_goal: str
    material: str
    source: str
    max_checkpoints: int
    checkpoints: List[LearningCheckpoint]
    notion_page_ids: List[str]
    current_checkpoint_index: int
    current_answer: str
    verification: Optional[LearningVerification]
    reflection: Optional[ReflectionOutput]
    planner_output: Optional[PlannerOutput]
    tool_events: List[Dict[str, Any]]
    memory_context: List[MemoryRecord]
    memory_updates: List[MemoryUpdate]
    committed_memory_ids: List[str]
    notion_sync: Dict[str, Any]
    attempt_counts: Dict[int, int]
    logs: List[Dict[str, Any]]
