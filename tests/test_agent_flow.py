from chiron.agent import ChironAgent, build_answer_graph, build_initialization_graph
from chiron.config import Settings
from chiron.notion_store import InMemoryLearningStore


def settings() -> Settings:
    return Settings(
        notion_api_key=None,
        notion_database_id=None,
        openai_api_key=None,
        mock_llm=True,
    )


def test_mock_agent_creates_pages_and_updates_failed_attempt() -> None:
    store = InMemoryLearningStore()
    agent = ChironAgent(settings(), store)
    state = agent.start(
        topic="Anemia",
        material="Anemia affects hemoglobin and oxygen transport.",
        source="unit-test",
        max_checkpoints=1,
    )

    assert len(state["checkpoints"]) == 1
    assert len(store.pages) == 1

    state = agent.submit_answer(state, "Anemia is only low iron.")
    page_id = state["notion_page_ids"][0]

    assert store.pages[page_id]["properties"]["Status"] == "Needs Review"
    assert store.pages[page_id]["properties"]["Misconception"] is True
    assert state["reflection"] is not None
    combined_blocks = str(store.pages[page_id]["blocks"])
    assert "Anemia is only low iron." in combined_blocks


def test_mock_agent_can_pass_checkpoint() -> None:
    store = InMemoryLearningStore()
    agent = ChironAgent(settings(), store)
    state = agent.start(
        topic="Anemia",
        material="Anemia affects red blood cells, hemoglobin, and oxygen transport.",
        source="unit-test",
        max_checkpoints=1,
    )

    answer = (
        "Anemia means there are too few red blood cells or too little hemoglobin. "
        "Hemoglobin carries oxygen, so tissues get less oxygen and the person feels tired and weak."
    )
    state = agent.submit_answer(state, answer)
    page_id = state["notion_page_ids"][0]

    assert state["verification"].passed is True
    assert store.pages[page_id]["properties"]["Status"] == "Passed"
    assert "Hemoglobin carries oxygen" in str(store.pages[page_id]["blocks"])


def test_langgraph_end_to_end_routes_failed_answer_to_reflection() -> None:
    store = InMemoryLearningStore()
    runtime_settings = settings()
    state = {
        "topic": "Anemia",
        "material": "Anemia affects hemoglobin and oxygen transport.",
        "source": "unit-test",
        "max_checkpoints": 1,
        "current_checkpoint_index": 0,
        "attempt_counts": {},
        "logs": [],
    }

    state = build_initialization_graph(store, runtime_settings).invoke(state)
    state["current_answer"] = "Anemia is only low iron."
    state = build_answer_graph(store, runtime_settings).invoke(state)

    page_id = state["notion_page_ids"][0]
    page = store.pages[page_id]

    assert state["verification"].passed is False
    assert state["reflection"] is not None
    assert page["properties"]["Status"] == "Needs Review"
    assert page["properties"]["Misconception"] is True
    assert "Review:" in str(page["blocks"])
