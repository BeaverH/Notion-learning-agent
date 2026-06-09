from fastapi.testclient import TestClient

from chiron.api import create_app
from chiron.config import Settings
from chiron.runtime import build_runtime


def runtime():
    return build_runtime(
        Settings(
            notion_api_key=None,
            notion_database_id=None,
            openai_api_key=None,
            mock_llm=True,
        )
    )


def test_api_creates_thread_and_submits_answer() -> None:
    client = TestClient(create_app(runtime()))

    created = client.post(
        "/api/threads",
        json={
            "title": "Anemia review",
            "topic": "Anemia, Physiology",
            "topic_labels": ["Anemia", "Physiology"],
            "learning_goal": "Connect symptoms to oxygen transport.",
            "material": "Anemia affects hemoglobin and oxygen transport.",
            "max_checkpoints": 1,
        },
    )
    assert created.status_code == 200
    thread_id = created.json()["thread"]["id"]
    assert created.json()["thread"]["topic_labels"] == ["Anemia", "Physiology"]
    assert created.json()["state"]["learning_goal"] == "Connect symptoms to oxygen transport."

    answered = client.post(
        f"/api/threads/{thread_id}/answer",
        json={"answer": "Anemia is only low iron."},
    )

    assert answered.status_code == 200
    assert answered.json()["state"]["verification"]["passed"] is False
    assert client.get("/api/memories").json()["memories"]


def test_api_thread_archive_and_restore() -> None:
    client = TestClient(create_app(runtime()))
    created = client.post(
        "/api/threads",
        json={
            "title": "Anemia review",
            "topic": "Anemia",
            "material": "Anemia affects hemoglobin and oxygen transport.",
            "max_checkpoints": 1,
        },
    )
    thread_id = created.json()["thread"]["id"]

    archived = client.post(f"/api/threads/{thread_id}/archive")
    restored = client.post(f"/api/threads/{thread_id}/restore")

    assert archived.json()["thread"]["status"] == "archived"
    assert restored.json()["thread"]["status"] == "active"


def test_api_deletes_thread() -> None:
    client = TestClient(create_app(runtime()))
    created = client.post(
        "/api/threads",
        json={
            "title": "Anemia review",
            "topic": "Anemia",
            "material": "Anemia affects hemoglobin and oxygen transport.",
            "max_checkpoints": 1,
        },
    )
    thread_id = created.json()["thread"]["id"]

    deleted = client.delete(f"/api/threads/{thread_id}")
    missing = client.get(f"/api/threads/{thread_id}")

    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert missing.status_code == 404
