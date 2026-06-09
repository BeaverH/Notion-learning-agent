from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from chiron.agent import build_chiron_graph
from chiron.config import Settings
from chiron.notion_store import InMemoryLearningStore


def settings() -> Settings:
    return Settings(
        notion_api_key=None,
        notion_database_id=None,
        openai_api_key=None,
        mock_llm=True,
    )


def build_graph(store: InMemoryLearningStore, memory_store: InMemoryStore):
    return build_chiron_graph(
        store,
        settings(),
        checkpointer=InMemorySaver(),
        memory_store=memory_store,
    )


def test_chiron_graph_starts_session_and_syncs_notion() -> None:
    notion = InMemoryLearningStore()
    graph = build_graph(notion, InMemoryStore())

    state = graph.invoke(
        {
            "action": "start_session",
            "user_id": "demo-user",
            "thread_id": "thread-1",
            "topic": "Anemia, Physiology",
            "topic_labels": ["Anemia", "Physiology"],
            "learning_goal": "Connect symptoms to oxygen transport.",
            "material": "Anemia affects hemoglobin and oxygen transport.",
            "source": "unit-test",
            "max_checkpoints": 1,
            "current_checkpoint_index": 0,
            "attempt_counts": {},
            "logs": [],
            "tool_events": [],
        },
        config={"configurable": {"thread_id": "thread-1"}},
    )

    assert len(state["checkpoints"]) == 1
    assert state["topic_labels"] == ["Anemia", "Physiology"]
    assert state["learning_goal"] == "Connect symptoms to oxygen transport."
    assert state["planner_output"].tool_names
    assert state["notion_sync"]["status"] == "succeeded"
    assert len(notion.pages) == 1


def test_chiron_graph_persists_thread_state_and_memory_updates() -> None:
    notion = InMemoryLearningStore()
    memory_store = InMemoryStore()
    graph = build_graph(notion, memory_store)
    config = {"configurable": {"thread_id": "thread-1"}}

    graph.invoke(
        {
            "action": "start_session",
            "user_id": "demo-user",
            "thread_id": "thread-1",
            "topic": "Anemia",
            "material": "Anemia affects hemoglobin and oxygen transport.",
            "source": "unit-test",
            "max_checkpoints": 1,
            "current_checkpoint_index": 0,
            "attempt_counts": {},
            "logs": [],
            "tool_events": [],
        },
        config=config,
    )
    state = graph.invoke(
        {
            "action": "submit_answer",
            "user_id": "demo-user",
            "thread_id": "thread-1",
            "current_answer": "Anemia is only low iron.",
        },
        config=config,
    )

    restored = graph.get_state(config).values
    memories = memory_store.search(("users", "demo-user", "memories"))

    assert state["verification"].passed is False
    assert state["reflection"] is not None
    assert len(state["committed_memory_ids"]) == 2
    assert len(memories) == 2
    assert restored["thread_id"] == "thread-1"


def test_chiron_graph_next_wraps_from_last_checkpoint_to_first() -> None:
    notion = InMemoryLearningStore()
    graph = build_graph(notion, InMemoryStore())
    config = {"configurable": {"thread_id": "thread-wrap"}}

    state = graph.invoke(
        {
            "action": "start_session",
            "user_id": "demo-user",
            "thread_id": "thread-wrap",
            "topic": "Anemia",
            "material": "Anemia affects hemoglobin and oxygen transport.",
            "source": "unit-test",
            "max_checkpoints": 2,
            "current_checkpoint_index": 0,
            "attempt_counts": {},
            "logs": [],
            "tool_events": [],
        },
        config=config,
    )
    assert len(state["checkpoints"]) == 2

    state = graph.invoke(
        {"action": "advance_checkpoint", "user_id": "demo-user", "thread_id": "thread-wrap"},
        config=config,
    )
    assert state["current_checkpoint_index"] == 1

    state = graph.invoke(
        {"action": "advance_checkpoint", "user_id": "demo-user", "thread_id": "thread-wrap"},
        config=config,
    )

    assert state["current_checkpoint_index"] == 0
    assert state["session_status"] == "active"
