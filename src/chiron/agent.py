"""Agent node functions and CLI-friendly orchestration."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional

from .config import Settings
from .memory import DEFAULT_USER_ID, MemoryManager
from .models import (
    AgentState,
    Checkpoints,
    LearningCheckpoint,
    LearningVerification,
    MemoryRecord,
    PlannerOutput,
    ReflectionOutput,
    ToolEvent,
)
from .notion_store import InMemoryLearningStore

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "be",
    "by",
    "can",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "or",
    "the",
    "to",
    "what",
    "why",
    "with",
}


def _json_object_from_text(text: str) -> Dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?", "", stripped).strip()
        stripped = re.sub(r"```$", "", stripped).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, flags=re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def _keywords(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z\-]{2,}", text.lower())
    normalized = {word.replace("-", " ") for word in words if word not in STOPWORDS}
    aliases = set(normalized)
    if "rbc" in normalized or "rbcs" in normalized:
        aliases.update({"red", "blood", "cell", "cells"})
    if {"tired", "tiring"} & normalized:
        aliases.add("fatigue")
    if {"weak", "weakness"} & normalized:
        aliases.update({"weak", "weakness"})
    if {"low", "lower", "less", "reduced"} & normalized:
        aliases.update({"low", "lower", "less", "reduced"})
    if {"carry", "carries", "transport", "transports", "delivery", "deliver", "delivers"} & normalized:
        aliases.update({"carry", "transport", "delivery", "deliver"})
    return aliases


def _criterion_met(answer_words: set[str], criterion: str) -> bool:
    words = _keywords(criterion)
    if not words:
        return True
    return len(words & answer_words) >= max(1, min(2, len(words)))


def _mock_anemia_checkpoints(max_checkpoints: int) -> List[LearningCheckpoint]:
    checkpoints = [
        LearningCheckpoint(
            concept="Anemia and oxygen transport",
            teach_back_question="Explain why anemia can make someone feel tired using simple language.",
            pass_criteria=[
                "Mentions red blood cells or hemoglobin",
                "Explains that hemoglobin carries oxygen",
                "Connects lower oxygen delivery to fatigue or weakness",
            ],
            sub_checkpoints=[
                "What red blood cells do",
                "What hemoglobin does",
                "Why oxygen delivery matters to tissues",
            ],
            todos=[
                "Write one sentence defining hemoglobin",
                "Draw the oxygen delivery chain from lungs to tissues",
            ],
            common_misconceptions=[
                "Anemia is only low iron",
                "Fatigue happens only because blood volume is low",
            ],
        ),
        LearningCheckpoint(
            concept="Anemia causes and iron deficiency",
            teach_back_question="Explain why iron deficiency can cause anemia, and why anemia is not always only low iron.",
            pass_criteria=[
                "Connects iron to hemoglobin production",
                "States that anemia can have multiple causes",
                "Gives at least one non-iron cause such as bleeding or vitamin deficiency",
            ],
            sub_checkpoints=[
                "Iron and hemoglobin synthesis",
                "Blood loss as a cause of anemia",
                "Vitamin deficiency and chronic disease as other causes",
            ],
            todos=[
                "Compare anemia and iron deficiency in two bullets",
                "List three possible causes of anemia",
            ],
            common_misconceptions=[
                "All anemia is iron deficiency",
                "Taking iron fixes every anemia",
            ],
        ),
        LearningCheckpoint(
            concept="Symptoms and diagnostic reasoning in anemia",
            teach_back_question="Teach back how anemia symptoms connect to oxygen transport and what basic tests help confirm it.",
            pass_criteria=[
                "Mentions symptoms such as fatigue, weakness, shortness of breath, or pallor",
                "Links symptoms to reduced oxygen delivery",
                "Mentions hemoglobin, hematocrit, red blood cell count, or CBC testing",
            ],
            sub_checkpoints=[
                "Common anemia symptoms",
                "Why low oxygen delivery causes symptoms",
                "Basic blood tests used to detect anemia",
            ],
            todos=[
                "Make a symptom-to-mechanism table",
                "Write what CBC stands for and why it matters",
            ],
            common_misconceptions=[
                "Symptoms alone are enough to diagnose anemia",
                "Normal iron always means no anemia",
            ],
        ),
    ]
    return checkpoints[:max_checkpoints]


def mock_generate_checkpoints(topic: str, material: str, max_checkpoints: int = 3) -> List[LearningCheckpoint]:
    if "anemia" in topic.lower() or "anemia" in material.lower():
        return _mock_anemia_checkpoints(max_checkpoints)

    topic_name = topic.strip() or "the topic"
    return [
        LearningCheckpoint(
            concept=f"{topic_name}: core idea",
            teach_back_question=f"Explain the core idea of {topic_name} in simple language.",
            pass_criteria=[
                "States the main definition",
                "Explains why the idea matters",
                "Uses simple language rather than memorized wording",
            ],
            sub_checkpoints=["Definition", "Purpose", "Simple example"],
            todos=["Write a one-sentence definition", "Create one simple analogy"],
            common_misconceptions=["Confusing the term with a related concept"],
        )
    ][:max_checkpoints]


def mock_verify_answer(
    answer: str,
    checkpoint: LearningCheckpoint,
    *,
    threshold: float = 0.70,
) -> LearningVerification:
    answer_words = _keywords(answer)
    criteria = checkpoint.pass_criteria or checkpoint.sub_checkpoints
    met = [_criterion_met(answer_words, criterion) for criterion in criteria]
    missing = [criterion for criterion, ok in zip(criteria, met) if not ok]
    length_bonus = 0.15 if len(answer.split()) >= 18 else 0.0
    base = (sum(met) / max(1, len(criteria))) * 0.85
    score = min(1.0, round(base + length_bonus, 2))

    lower_answer = answer.lower()
    misconception = ""
    misconception_patterns = [
        ("only low iron", "anemia is only low iron"),
        ("just low iron", "anemia is only low iron"),
        ("always iron", "all anemia is iron deficiency"),
        ("symptoms alone", "symptoms alone diagnose anemia"),
    ]
    for needle, label in misconception_patterns:
        if needle in lower_answer:
            misconception = label
            break
    if not misconception:
        for item in checkpoint.common_misconceptions:
            item_words = _keywords(item)
            if item_words and len(item_words & answer_words) >= max(2, len(item_words) - 1):
                misconception = item
                break

    passed = score >= threshold and not missing and not misconception
    if passed:
        feedback = "The teach-back covers the checkpoint in clear, simple terms."
    else:
        parts = []
        if missing:
            parts.append("Missing: " + "; ".join(missing))
        if misconception:
            parts.append("Possible misconception: " + misconception)
        feedback = " ".join(parts) or "The answer needs a clearer explanation."

    return LearningVerification(
        passed=passed,
        mastery_score=score,
        missing_key_points=missing,
        misconception_detected=bool(misconception),
        misconception_type=misconception or "none",
        feedback=feedback,
    )


def build_reflection(
    checkpoint: LearningCheckpoint,
    verification: LearningVerification,
) -> ReflectionOutput:
    sub_checkpoints = verification.missing_key_points or checkpoint.sub_checkpoints[:2]
    todos = [f"Review: {item}" for item in sub_checkpoints]
    if verification.misconception_detected:
        todos.append(f"Correct the misconception: {verification.misconception_type}")
    todos.append("Rewrite the teach-back answer in three simple sentences.")
    return ReflectionOutput(
        root_cause=verification.misconception_type
        if verification.misconception_detected
        else "The answer did not cover every pass criterion.",
        feedback=verification.feedback,
        sub_checkpoints=sub_checkpoints,
        todos=todos,
    )


def _append_tool_event(state: AgentState, event: ToolEvent) -> List[Dict[str, Any]]:
    events = list(state.get("tool_events", []))
    events.append(event.model_dump(mode="json"))
    return events


def _topic_labels_from_state(state: AgentState) -> List[str]:
    labels = [str(item).strip() for item in state.get("topic_labels", []) if str(item).strip()]
    if labels:
        return labels
    topic = str(state.get("topic", "")).strip()
    return [item.strip() for item in topic.split(",") if item.strip()]


def _topic_text_from_state(state: AgentState) -> str:
    labels = _topic_labels_from_state(state)
    return ", ".join(labels) if labels else str(state.get("topic", "")).strip()


def planner_node(state: AgentState) -> AgentState:
    """Create a visible plan for the current graph action."""

    action = state.get("action", "start_session")
    topic = _topic_text_from_state(state) or "the current topic"
    learning_goal = state.get("learning_goal", "").strip()
    goal_suffix = f" Goal: {learning_goal}" if learning_goal else ""
    plans: Dict[str, PlannerOutput] = {
        "start_session": PlannerOutput(
            action=action,
            goal=f"Create a teach-back learning path for {topic}.{goal_suffix}",
            steps=[
                "Retrieve relevant long-term memory",
                "Generate Feynman-style checkpoints",
                "Write learning records to Notion",
            ],
            tool_names=["memory_retrieval", "checkpoint_generator", "notion_writer"],
            success_criteria=["Checkpoints exist", "Each checkpoint has a Notion record"],
        ),
        "submit_answer": PlannerOutput(
            action=action,
            goal="Verify the learner answer and update durable context.",
            steps=[
                "Retrieve memory context",
                "Run the answer verifier",
                "Propose memory updates",
                "Commit memory updates",
                "Sync the attempt to Notion",
            ],
            tool_names=["memory_retrieval", "answer_verifier", "memory_store", "notion_writer"],
            success_criteria=["Verifier result is available", "Thread state is persisted"],
        ),
        "advance_checkpoint": PlannerOutput(
            action=action,
            goal="Move the active thread to the next checkpoint.",
            steps=["Advance checkpoint pointer", "Reset attempt-local fields"],
            tool_names=["thread_manager"],
            success_criteria=["Current checkpoint index changes or session completes"],
        ),
        "refresh_memory": PlannerOutput(
            action=action,
            goal="Refresh long-term memory context for the active thread.",
            steps=["Search memory store", "Expose matching memory records"],
            tool_names=["memory_retrieval"],
            success_criteria=["Memory context is visible to the frontend"],
        ),
    }
    output = plans.get(action, plans["start_session"])
    return {
        "planner_output": output,
        "tool_events": _append_tool_event(
            state,
            ToolEvent(name="planner", summary=output.goal, payload=output.model_dump(mode="json")),
        ),
    }


def memory_retrieval_node(state: AgentState, runtime: Any) -> AgentState:
    """Load user memory context from the LangGraph Store."""

    user_id = state.get("user_id", DEFAULT_USER_ID)
    query_parts = [_topic_text_from_state(state), state.get("learning_goal", ""), state.get("current_answer", "")]
    query = " ".join(part for part in query_parts if part).strip()
    if runtime.store is None:
        records: List[MemoryRecord] = []
    else:
        records = MemoryManager(runtime.store).search_records(user_id, query=query, limit=6)
    return {
        "memory_context": records,
        "tool_events": _append_tool_event(
            state,
            ToolEvent(
                name="memory_retrieval",
                summary=f"Loaded {len(records)} memory record(s).",
                payload={"query": query, "memory_ids": [record.id for record in records]},
            ),
        ),
    }


def answer_verifier_node(state: AgentState, settings: Settings) -> AgentState:
    """Verifier node used by the post-MVP graph."""

    result = verify_answer_node(state, settings)
    verification = result.get("verification")
    payload = verification.model_dump(mode="json") if verification else {}
    return {
        **result,
        "tool_events": _append_tool_event(
            state,
            ToolEvent(name="answer_verifier", summary="Verified the teach-back answer.", payload=payload),
        ),
    }


def memory_update_proposer_node(state: AgentState, runtime: Any) -> AgentState:
    """Extract candidate long-term memories after verification."""

    if runtime.store is None:
        updates: List[Any] = []
    else:
        updates = MemoryManager(runtime.store).propose_updates(state)
    return {
        "memory_updates": updates,
        "tool_events": _append_tool_event(
            state,
            ToolEvent(
                name="memory_update_proposer",
                summary=f"Proposed {len(updates)} memory update(s).",
                payload={"operations": [update.operation for update in updates]},
            ),
        ),
    }


def memory_commit_node(state: AgentState, runtime: Any) -> AgentState:
    """Commit proposed memory updates to the LangGraph Store."""

    updates = state.get("memory_updates", [])
    if runtime.store is None:
        committed: List[str] = []
    else:
        committed = MemoryManager(runtime.store).commit_updates(updates)
    return {
        "committed_memory_ids": committed,
        "tool_events": _append_tool_event(
            state,
            ToolEvent(
                name="memory_commit",
                summary=f"Committed {len(committed)} memory update(s).",
                payload={"memory_ids": committed},
            ),
        ),
    }


def advance_checkpoint_node(state: AgentState) -> AgentState:
    """Move to the next checkpoint without losing thread state."""

    checkpoints = state.get("checkpoints", [])
    if not checkpoints:
        return {
            "session_status": "completed",
            "tool_events": _append_tool_event(
                state,
                ToolEvent(name="thread_manager", summary="No checkpoints are available."),
            ),
        }
    next_index = (int(state.get("current_checkpoint_index", 0)) + 1) % len(checkpoints)
    wrapped = next_index == 0
    return {
        "current_checkpoint_index": next_index,
        "current_answer": "",
        "verification": None,
        "reflection": None,
        "session_status": "active",
        "tool_events": _append_tool_event(
            state,
            ToolEvent(
                name="thread_manager",
                summary="Returned to checkpoint 1." if wrapped else f"Advanced to checkpoint {next_index + 1}.",
            ),
        ),
    }


def notion_sync_node(state: AgentState, store: Any) -> AgentState:
    """Write learning records to Notion without using Notion as memory."""

    action = state.get("action", "start_session")
    page_ids = list(state.get("notion_page_ids", []))
    payload: Dict[str, Any] = {"action": action, "status": "skipped", "page_ids": page_ids}
    try:
        ensure_schema = getattr(store, "ensure_database_schema", None)
        if callable(ensure_schema):
            ensure_schema()
        if action == "start_session":
            checkpoints = state.get("checkpoints", [])
            if len(page_ids) != len(checkpoints):
                page_ids = []
                for checkpoint in checkpoints:
                    page_id = store.create_checkpoint_page(
                        _topic_labels_from_state(state) or state.get("topic", ""),
                        state.get("source", ""),
                        checkpoint,
                    )
                    store.append_checkpoint_blocks(page_id, checkpoint)
                    page_ids.append(page_id)
            if state.get("memory_context"):
                for page_id in page_ids:
                    store.append_memory_summary(page_id, state.get("memory_context", []))
            payload = {"action": action, "status": "succeeded", "page_ids": page_ids}
        elif action == "submit_answer":
            verification = state.get("verification")
            index = int(state.get("current_checkpoint_index", 0))
            if verification is not None and 0 <= index < len(page_ids):
                page_id = page_ids[index]
                attempt_count = state.get("attempt_counts", {}).get(index, 1)
                store.update_verification_result(page_id, verification, attempt_count, state.get("current_answer", ""))
                reflection = state.get("reflection")
                if reflection is not None and not verification.passed:
                    store.append_reflection_todos(page_id, reflection, verification)
                if state.get("memory_context"):
                    store.append_memory_summary(page_id, state.get("memory_context", []))
                payload = {"action": action, "status": "succeeded", "page_ids": page_ids, "page_id": page_id}
            else:
                payload = {"action": action, "status": "skipped", "page_ids": page_ids}
    except Exception as exc:
        payload = {"action": action, "status": "failed", "page_ids": page_ids, "error": str(exc)}

    return {
        "notion_page_ids": page_ids,
        "notion_sync": payload,
        "tool_events": _append_tool_event(
            state,
            ToolEvent(name="notion_sync", status=payload["status"], summary=f"Notion sync {payload['status']}.", payload=payload),
        ),
    }


class ChironAgent:
    """Orchestrates checkpoint generation, verification, and Notion sync."""

    def __init__(self, settings: Settings, store: Any) -> None:
        self.settings = settings
        self.store = store
        self._initialization_graph: Optional[Any] = None
        self._answer_graph: Optional[Any] = None

    def _get_initialization_graph(self) -> Any:
        if self._initialization_graph is None:
            self._initialization_graph = build_initialization_graph(self.store, self.settings)
        return self._initialization_graph

    def _get_answer_graph(self) -> Any:
        if self._answer_graph is None:
            self._answer_graph = build_answer_graph(self.store, self.settings)
        return self._answer_graph

    def start(
        self,
        *,
        topic: str,
        material: str,
        source: str,
        max_checkpoints: int = 3,
        topic_labels: Optional[List[str]] = None,
        learning_goal: str = "",
    ) -> AgentState:
        labels = [item.strip() for item in (topic_labels or []) if item.strip()]
        state: AgentState = {
            "topic": ", ".join(labels) if labels else topic,
            "topic_labels": labels,
            "learning_goal": learning_goal,
            "material": material,
            "source": source,
            "max_checkpoints": max_checkpoints,
            "current_checkpoint_index": 0,
            "attempt_counts": {},
            "logs": [],
        }
        return self._get_initialization_graph().invoke(state)

    def submit_answer(self, state: AgentState, answer: str) -> AgentState:
        state["current_answer"] = answer
        state["verification"] = None
        state["reflection"] = None
        return self._get_answer_graph().invoke(state)

    def advance_checkpoint(self, state: AgentState) -> bool:
        next_index = int(state.get("current_checkpoint_index", 0)) + 1
        if next_index >= len(state.get("checkpoints", [])):
            return False
        state["current_checkpoint_index"] = next_index
        state["current_answer"] = ""
        state["verification"] = None
        state["reflection"] = None
        return True


def generate_checkpoints_node(state: AgentState, settings: Settings) -> AgentState:
    checkpoints = generate_checkpoints(
        topic=_topic_text_from_state(state),
        material=state.get("material", ""),
        max_checkpoints=int(state.get("max_checkpoints", 3)),
        settings=settings,
        learning_goal=state.get("learning_goal", ""),
    )
    return {"checkpoints": checkpoints}


def checkpoint_generator_node(state: AgentState, settings: Settings) -> AgentState:
    checkpoints = generate_checkpoints_node(state, settings).get("checkpoints", [])
    return {
        "checkpoints": checkpoints,
        "session_status": "active",
        "tool_events": _append_tool_event(
            state,
            ToolEvent(
                name="checkpoint_generator",
                summary=f"Generated {len(checkpoints)} checkpoint(s).",
                payload={"checkpoint_titles": [checkpoint.concept for checkpoint in checkpoints]},
            ),
        ),
    }


def sync_checkpoints_to_notion_node(state: AgentState, store: Any) -> AgentState:
    page_ids = []
    for checkpoint in state.get("checkpoints", []):
        page_id = store.create_checkpoint_page(
            _topic_labels_from_state(state) or state.get("topic", ""),
            state.get("source", ""),
            checkpoint,
        )
        store.append_checkpoint_blocks(page_id, checkpoint)
        page_ids.append(page_id)
    return {"notion_page_ids": page_ids}


def verify_answer_node(state: AgentState, settings: Settings) -> AgentState:
    index = int(state.get("current_checkpoint_index", 0))
    checkpoint = state.get("checkpoints", [])[index]
    attempts = dict(state.get("attempt_counts", {}))
    attempts[index] = attempts.get(index, 0) + 1
    verification = verify_answer(
        answer=state.get("current_answer", ""),
        checkpoint=checkpoint,
        material=state.get("material", ""),
        settings=settings,
    )
    logs = list(state.get("logs", []))
    logs.append(
        {
            "checkpoint_index": index,
            "checkpoint": checkpoint.concept,
            "attempt": attempts[index],
            "answer": state.get("current_answer", ""),
            "verification": verification.model_dump(),
        }
    )
    return {"verification": verification, "attempt_counts": attempts, "logs": logs}


def update_checkpoint_status_in_notion_node(state: AgentState, store: Any) -> AgentState:
    index = int(state.get("current_checkpoint_index", 0))
    page_id = state.get("notion_page_ids", [])[index]
    verification = state.get("verification")
    if verification is None:
        return {}
    attempt_count = state.get("attempt_counts", {}).get(index, 1)
    store.update_verification_result(page_id, verification, attempt_count, state.get("current_answer", ""))
    return {}


def reflection_node(state: AgentState) -> AgentState:
    index = int(state.get("current_checkpoint_index", 0))
    checkpoint = state.get("checkpoints", [])[index]
    verification = state.get("verification")
    if verification is None:
        return {}
    return {"reflection": build_reflection(checkpoint, verification)}


def append_reflection_todos_to_notion_node(state: AgentState, store: Any) -> AgentState:
    index = int(state.get("current_checkpoint_index", 0))
    page_id = state.get("notion_page_ids", [])[index]
    reflection = state.get("reflection")
    verification = state.get("verification")
    if reflection is not None and verification is not None:
        store.append_reflection_todos(page_id, reflection, verification)
    return {}


def generate_checkpoints(
    *,
    topic: str,
    material: str,
    max_checkpoints: int,
    settings: Settings,
    learning_goal: str = "",
) -> List[LearningCheckpoint]:
    if settings.mock_llm:
        return mock_generate_checkpoints(topic, material, max_checkpoints)
    try:
        goal_block = f"\nLearning goal:\n{learning_goal.strip()}\n" if learning_goal.strip() else ""
        raw = _invoke_llm(
            settings,
            system=(
                "Generate structured Feynman-style learning checkpoints. "
                "Return only JSON with a top-level checkpoints array. Each item must include "
                "concept, teach_back_question, pass_criteria, sub_checkpoints, todos, "
                "and common_misconceptions."
            ),
            user=f"Topics: {topic}\nMax checkpoints: {max_checkpoints}{goal_block}\nMaterial:\n{material[:6000]}",
        )
        parsed = Checkpoints.model_validate(_json_object_from_text(raw))
        return parsed.checkpoints[:max_checkpoints]
    except Exception as exc:
        print(f"LLM checkpoint generation fell back to mock mode: {exc}")
        return mock_generate_checkpoints(topic, material, max_checkpoints)


def verify_answer(
    *,
    answer: str,
    checkpoint: LearningCheckpoint,
    material: str,
    settings: Settings,
) -> LearningVerification:
    if settings.mock_llm:
        return mock_verify_answer(answer, checkpoint, threshold=settings.mastery_threshold)
    try:
        raw = _invoke_llm(
            settings,
            system=(
                "You are a strict teach-back verifier. Return only JSON with fields: "
                "passed, mastery_score, missing_key_points, misconception_detected, "
                "misconception_type, feedback."
            ),
            user=(
                f"Mastery threshold: {settings.mastery_threshold}\n"
                f"Checkpoint JSON: {checkpoint.model_dump_json()}\n"
                f"Learner answer: {answer}\n"
                f"Relevant material:\n{material[:5000]}"
            ),
        )
        parsed = LearningVerification.model_validate(_json_object_from_text(raw))
        return parsed
    except Exception as exc:
        print(f"LLM verification fell back to mock mode: {exc}")
        return mock_verify_answer(answer, checkpoint, threshold=settings.mastery_threshold)


def _invoke_llm(settings: Settings, *, system: str, user: str) -> str:
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_openai import ChatOpenAI
    except ImportError as exc:
        raise RuntimeError("Install langchain-openai to use real LLM mode, or pass --mock-llm.") from exc

    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY or DEEPSEEK_API_KEY is required for real LLM mode.")

    kwargs: Dict[str, Any] = {
        "model": settings.openai_model,
        "temperature": 0,
        "api_key": settings.openai_api_key,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    llm = ChatOpenAI(**kwargs)
    response = llm.invoke([SystemMessage(content=system), HumanMessage(content=user)])
    return str(getattr(response, "content", response))


def _langgraph_primitives() -> Any:
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise RuntimeError("Install langgraph to build the LangGraph workflow.") from exc
    return END, START, StateGraph


def build_initialization_graph(store: Any, settings: Settings) -> Any:
    """Build the graph that turns material into synced Notion checkpoints."""

    END, START, StateGraph = _langgraph_primitives()

    graph = StateGraph(AgentState)
    graph.add_node("generate_checkpoints", lambda state: generate_checkpoints_node(state, settings))
    graph.add_node("sync_checkpoints_to_notion", lambda state: sync_checkpoints_to_notion_node(state, store))
    graph.add_edge(START, "generate_checkpoints")
    graph.add_edge("generate_checkpoints", "sync_checkpoints_to_notion")
    graph.add_edge("sync_checkpoints_to_notion", END)
    return graph.compile()


def build_answer_graph(store: Any, settings: Settings) -> Any:
    """Build the graph used for one teach-back answer submission."""

    END, START, StateGraph = _langgraph_primitives()

    def route_after_verify(state: AgentState) -> str:
        verification = state.get("verification")
        if verification and verification.passed:
            return END
        return "reflection"

    graph = StateGraph(AgentState)
    graph.add_node("verify_answer", lambda state: verify_answer_node(state, settings))
    graph.add_node("update_checkpoint_status_in_notion", lambda state: update_checkpoint_status_in_notion_node(state, store))
    graph.add_node("reflection", reflection_node)
    graph.add_node("append_reflection_todos_to_notion", lambda state: append_reflection_todos_to_notion_node(state, store))
    graph.add_edge(START, "verify_answer")
    graph.add_edge("verify_answer", "update_checkpoint_status_in_notion")
    graph.add_conditional_edges("update_checkpoint_status_in_notion", route_after_verify)
    graph.add_edge("reflection", "append_reflection_todos_to_notion")
    graph.add_edge("append_reflection_todos_to_notion", END)
    return graph.compile()


def build_chiron_graph(
    store: Optional[Any] = None,
    settings: Optional[Settings] = None,
    *,
    checkpointer: Optional[Any] = None,
    memory_store: Optional[Any] = None,
) -> Any:
    """Build the post-MVP graph with explicit planner/memory/verifier nodes."""

    END, START, StateGraph = _langgraph_primitives()
    runtime_settings = settings or Settings.load(require_notion=False, mock_llm=True)
    notion_writer = store or InMemoryLearningStore()

    def route_after_memory(state: AgentState) -> str:
        action = state.get("action", "start_session")
        if action == "start_session":
            return "generate_checkpoints"
        if action == "submit_answer":
            return "answer_verifier"
        if action == "advance_checkpoint":
            return "advance_checkpoint"
        return END

    def route_after_verifier(state: AgentState) -> str:
        verification = state.get("verification")
        if verification and verification.passed:
            return "memory_update_proposer"
        return "reflection"

    graph = StateGraph(AgentState)
    graph.add_node("planner", planner_node)
    graph.add_node("memory_retrieval", memory_retrieval_node)
    graph.add_node("generate_checkpoints", lambda state: checkpoint_generator_node(state, runtime_settings))
    graph.add_node("answer_verifier", lambda state: answer_verifier_node(state, runtime_settings))
    graph.add_node("reflection", reflection_node)
    graph.add_node("memory_update_proposer", memory_update_proposer_node)
    graph.add_node("memory_commit", memory_commit_node)
    graph.add_node("notion_sync", lambda state: notion_sync_node(state, notion_writer))
    graph.add_node("advance_checkpoint", advance_checkpoint_node)

    graph.add_edge(START, "planner")
    graph.add_edge("planner", "memory_retrieval")
    graph.add_conditional_edges("memory_retrieval", route_after_memory)
    graph.add_edge("generate_checkpoints", "notion_sync")
    graph.add_conditional_edges("answer_verifier", route_after_verifier)
    graph.add_edge("reflection", "memory_update_proposer")
    graph.add_edge("memory_update_proposer", "memory_commit")
    graph.add_edge("memory_commit", "notion_sync")
    graph.add_edge("notion_sync", END)
    graph.add_edge("advance_checkpoint", END)
    return graph.compile(checkpointer=checkpointer, store=memory_store, name="chiron")


def build_langgraph(store: Any, settings: Settings) -> Any:
    """Backward-compatible alias for the answer-submission LangGraph."""

    return build_answer_graph(store, settings)
