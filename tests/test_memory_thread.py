from langgraph.store.memory import InMemoryStore

from chiron.memory import MemoryManager
from chiron.models import AgentState, LearningCheckpoint, LearningVerification, MemoryRecord
from chiron.threads import ThreadRegistry


def test_memory_manager_commits_and_archives_records() -> None:
    manager = MemoryManager(InMemoryStore())
    record = manager.put_record(
        MemoryRecord(
            user_id="demo-user",
            kind="preference",
            text="Learner prefers concise examples.",
        )
    )

    assert manager.get_record("demo-user", record.id) is not None
    assert len(manager.list_records("demo-user")) == 1

    archived = manager.archive_record("demo-user", record.id)

    assert archived is not None
    assert archived.archived is True
    assert manager.list_records("demo-user") == []


def test_memory_manager_proposes_updates_from_failed_verification() -> None:
    manager = MemoryManager(InMemoryStore())
    state: AgentState = {
        "user_id": "demo-user",
        "thread_id": "thread-1",
        "current_checkpoint_index": 0,
        "current_answer": "Anemia is only low iron.",
        "checkpoints": [
            LearningCheckpoint(
                concept="Anemia and oxygen transport",
                teach_back_question="Explain fatigue.",
                pass_criteria=["Mentions hemoglobin"],
            )
        ],
        "verification": LearningVerification(
            passed=False,
            mastery_score=0.3,
            missing_key_points=["Mentions hemoglobin"],
            misconception_detected=True,
            misconception_type="anemia is only low iron",
            feedback="Missing hemoglobin.",
        ),
    }

    updates = manager.propose_updates(state)
    committed = manager.commit_updates(updates)

    assert len(updates) == 2
    assert len(committed) == 2
    assert {record.kind for record in manager.list_records("demo-user")} == {"weakness", "misconception"}


def test_thread_registry_manages_thread_lifecycle() -> None:
    registry = ThreadRegistry(InMemoryStore())

    thread = registry.create(
        user_id="demo-user",
        title="Anemia",
        topic="Anemia, Physiology",
        topic_labels=["Anemia", "Physiology"],
        learning_goal="Connect symptoms to oxygen transport.",
    )
    renamed = registry.rename("demo-user", thread.id, "Anemia review")
    archived = registry.archive("demo-user", thread.id)
    restored = registry.restore("demo-user", thread.id)

    assert renamed is not None
    assert renamed.title == "Anemia review"
    assert archived is not None
    assert archived.status == "archived"
    assert restored is not None
    assert restored.status == "active"
    assert restored.topic_labels == ["Anemia", "Physiology"]
    assert restored.learning_goal == "Connect symptoms to oxygen transport."
    assert registry.list("demo-user")[0].id == thread.id


def test_thread_registry_deletes_thread_metadata() -> None:
    registry = ThreadRegistry(InMemoryStore())
    thread = registry.create(user_id="demo-user", title="Anemia", topic="Anemia")

    assert registry.delete("demo-user", thread.id) is True
    assert registry.get("demo-user", thread.id) is None
    assert registry.delete("demo-user", thread.id) is False
