"""FastAPI adapter for the Chiron frontend."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .memory import DEFAULT_USER_ID
from .models import MemoryRecord
from .runtime import ChironRuntime, build_runtime


class StartSessionRequest(BaseModel):
    user_id: str = DEFAULT_USER_ID
    title: str = ""
    topic: str = ""
    topic_labels: list[str] = Field(default_factory=list)
    learning_goal: str = ""
    material: str
    source: str = "frontend"
    max_checkpoints: int = Field(default=3, ge=1, le=12)


class AnswerRequest(BaseModel):
    user_id: str = DEFAULT_USER_ID
    answer: str = ""


class RenameThreadRequest(BaseModel):
    user_id: str = DEFAULT_USER_ID
    title: str


class MemoryWriteRequest(BaseModel):
    user_id: str = DEFAULT_USER_ID
    kind: str = "note"
    text: str
    confidence: float = Field(default=0.70, ge=0.0, le=1.0)
    evidence: list[str] = Field(default_factory=list)
    archived: bool = False


def _json(data: Any) -> Any:
    return jsonable_encoder(data)


def _config(thread_id: str) -> Dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def _topic_labels(request: StartSessionRequest) -> list[str]:
    labels = [item.strip() for item in request.topic_labels if item.strip()]
    if labels:
        return labels
    return [item.strip() for item in request.topic.split(",") if item.strip()]


def _topic_text(labels: list[str], fallback: str = "") -> str:
    return ", ".join(labels) if labels else fallback.strip()


def create_app(runtime: Optional[ChironRuntime] = None) -> FastAPI:
    chiron = runtime or build_runtime()
    app = FastAPI(title="Chiron Learning Agent API", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> Dict[str, Any]:
        return {
            "ok": True,
            "persistence": chiron.persistence.backend,
            "mock_llm": chiron.settings.mock_llm,
            "notion_writer": type(chiron.notion_writer).__name__,
        }

    @app.get("/api/threads")
    def list_threads(
        user_id: str = Query(DEFAULT_USER_ID),
        include_archived: bool = Query(False),
    ) -> Dict[str, Any]:
        return {"threads": _json(chiron.threads.list(user_id, include_archived=include_archived))}

    @app.post("/api/threads")
    def start_session(request: StartSessionRequest) -> Dict[str, Any]:
        labels = _topic_labels(request)
        topic = _topic_text(labels, request.topic)
        thread = chiron.threads.create(
            user_id=request.user_id,
            title=request.title,
            topic=topic,
            topic_labels=labels,
            learning_goal=request.learning_goal,
        )
        state = chiron.graph.invoke(
            {
                "action": "start_session",
                "user_id": request.user_id,
                "thread_id": thread.id,
                "session_title": thread.title,
                "topic": topic,
                "topic_labels": labels,
                "learning_goal": request.learning_goal,
                "material": request.material,
                "source": request.source,
                "max_checkpoints": request.max_checkpoints,
                "current_checkpoint_index": 0,
                "attempt_counts": {},
                "logs": [],
                "tool_events": [],
            },
            config=_config(thread.id),
        )
        thread = chiron.threads.update_from_state(state) or thread
        return {"thread": _json(thread), "state": _json(state)}

    @app.get("/api/threads/{thread_id}")
    def get_thread(thread_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        thread = chiron.threads.get(user_id, thread_id)
        if thread is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        state = chiron.graph.get_state(_config(thread_id)).values
        return {"thread": _json(thread), "state": _json(state)}

    @app.patch("/api/threads/{thread_id}")
    def rename_thread(thread_id: str, request: RenameThreadRequest) -> Dict[str, Any]:
        thread = chiron.threads.rename(request.user_id, thread_id, request.title)
        if thread is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        return {"thread": _json(thread)}

    @app.post("/api/threads/{thread_id}/archive")
    def archive_thread(thread_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        thread = chiron.threads.archive(user_id, thread_id)
        if thread is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        return {"thread": _json(thread)}

    @app.post("/api/threads/{thread_id}/restore")
    def restore_thread(thread_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        thread = chiron.threads.restore(user_id, thread_id)
        if thread is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        return {"thread": _json(thread)}

    @app.delete("/api/threads/{thread_id}")
    def delete_thread(thread_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        deleted = chiron.threads.delete(user_id, thread_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Thread not found")
        checkpointer = getattr(chiron.graph, "checkpointer", None)
        delete_thread_fn = getattr(checkpointer, "delete_thread", None)
        if callable(delete_thread_fn):
            delete_thread_fn(thread_id)
        return {"deleted": True, "id": thread_id}

    @app.post("/api/threads/{thread_id}/answer")
    def submit_answer(thread_id: str, request: AnswerRequest) -> Dict[str, Any]:
        thread = chiron.threads.get(request.user_id, thread_id)
        if thread is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        state = chiron.graph.invoke(
            {
                "action": "submit_answer",
                "user_id": request.user_id,
                "thread_id": thread_id,
                "current_answer": request.answer,
            },
            config=_config(thread_id),
        )
        thread = chiron.threads.update_from_state(state) or thread
        return {"thread": _json(thread), "state": _json(state)}

    @app.post("/api/threads/{thread_id}/advance")
    def advance_thread(thread_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        thread = chiron.threads.get(user_id, thread_id)
        if thread is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        state = chiron.graph.invoke(
            {"action": "advance_checkpoint", "user_id": user_id, "thread_id": thread_id},
            config=_config(thread_id),
        )
        thread = chiron.threads.update_from_state(state) or thread
        return {"thread": _json(thread), "state": _json(state)}

    @app.post("/api/threads/{thread_id}/refresh-memory")
    def refresh_memory(thread_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        state = chiron.graph.invoke(
            {"action": "refresh_memory", "user_id": user_id, "thread_id": thread_id},
            config=_config(thread_id),
        )
        return {"state": _json(state)}

    @app.post("/api/threads/{thread_id}/answer-stream")
    def stream_answer(thread_id: str, request: AnswerRequest) -> StreamingResponse:
        def events() -> Any:
            updates = chiron.graph.stream(
                {
                    "action": "submit_answer",
                    "user_id": request.user_id,
                    "thread_id": thread_id,
                    "current_answer": request.answer,
                },
                config=_config(thread_id),
                stream_mode="updates",
            )
            for update in updates:
                yield "data: " + json.dumps(_json(update), ensure_ascii=False) + "\n\n"
            state = chiron.graph.get_state(_config(thread_id)).values
            chiron.threads.update_from_state(state)
            yield "data: " + json.dumps({"done": True, "state": _json(state)}, ensure_ascii=False) + "\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    @app.get("/api/memories")
    def list_memories(
        user_id: str = Query(DEFAULT_USER_ID),
        include_archived: bool = Query(False),
    ) -> Dict[str, Any]:
        return {"memories": _json(chiron.memories.list_records(user_id, include_archived=include_archived))}

    @app.post("/api/memories")
    def create_memory(request: MemoryWriteRequest) -> Dict[str, Any]:
        record = MemoryRecord(
            user_id=request.user_id,
            kind=request.kind,  # type: ignore[arg-type]
            text=request.text,
            confidence=request.confidence,
            evidence=request.evidence,
            archived=request.archived,
        )
        return {"memory": _json(chiron.memories.put_record(record))}

    @app.patch("/api/memories/{memory_id}")
    def update_memory(memory_id: str, request: MemoryWriteRequest) -> Dict[str, Any]:
        existing = chiron.memories.get_record(request.user_id, memory_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        existing.kind = request.kind  # type: ignore[assignment]
        existing.text = request.text
        existing.confidence = request.confidence
        existing.evidence = request.evidence
        existing.archived = request.archived
        return {"memory": _json(chiron.memories.put_record(existing))}

    @app.post("/api/memories/{memory_id}/archive")
    def archive_memory(memory_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        record = chiron.memories.archive_record(user_id, memory_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        return {"memory": _json(record)}

    @app.delete("/api/memories/{memory_id}")
    def delete_memory(memory_id: str, user_id: str = Query(DEFAULT_USER_ID)) -> Dict[str, Any]:
        chiron.memories.delete_record(user_id, memory_id)
        return {"deleted": True, "id": memory_id}

    return app


app = create_app()
