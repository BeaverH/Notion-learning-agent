from chiron.models import LearningCheckpoint, LearningVerification, MemoryRecord, ReflectionOutput
from chiron.notion_store import NotionLearningStore, normalize_page_id


def sample_checkpoint() -> LearningCheckpoint:
    return LearningCheckpoint(
        concept="Anemia and oxygen transport",
        teach_back_question="Explain why anemia causes fatigue.",
        pass_criteria=["Mentions red blood cells", "Explains oxygen transport"],
        sub_checkpoints=["RBC role", "Hemoglobin role"],
        todos=["Write one simple hemoglobin sentence"],
        common_misconceptions=["Anemia is only low iron"],
    )


def test_create_payload_uses_expected_properties() -> None:
    store = NotionLearningStore("secret", "abc")
    store.title_property = "Checkpoint"
    store.property_types = {"Checkpoint": "title", "Topic": "select", "Source": "rich_text"}

    payload = store.build_create_page_payload("Anemia", "materials/anemia.txt", sample_checkpoint())

    properties = payload["properties"]
    assert properties["Checkpoint"]["title"][0]["text"]["content"] == "Anemia and oxygen transport"
    assert properties["Topic"]["select"]["name"] == "Anemia"
    assert properties["Status"]["select"]["name"] == "Not Started"
    assert properties["Attempt Count"]["number"] == 0


def test_update_payload_maps_pass_and_fail_status() -> None:
    store = NotionLearningStore("secret", "abc")
    failed = LearningVerification(
        passed=False,
        mastery_score=0.42,
        missing_key_points=["hemoglobin"],
        misconception_detected=True,
        misconception_type="anemia is only low iron",
        feedback="Missing hemoglobin.",
    )
    passed = LearningVerification(passed=True, mastery_score=0.9, feedback="Clear.")

    fail_payload = store.build_update_page_payload(failed, attempt_count=1)
    pass_payload = store.build_update_page_payload(passed, attempt_count=2)

    assert fail_payload["properties"]["Status"]["select"]["name"] == "Needs Review"
    assert fail_payload["properties"]["Misconception"]["checkbox"] is True
    assert pass_payload["properties"]["Status"]["select"]["name"] == "Passed"
    assert pass_payload["properties"]["Attempt Count"]["number"] == 2


def test_status_property_type_uses_notion_status_payload() -> None:
    store = NotionLearningStore("secret", "abc")
    store.property_types = {"Status": "status"}
    verification = LearningVerification(passed=True, mastery_score=0.9, feedback="Clear.")

    create_payload = store.build_create_page_payload("Anemia", "materials/anemia.txt", sample_checkpoint())
    update_payload = store.build_update_page_payload(verification, attempt_count=1)

    assert create_payload["properties"]["Status"]["status"]["name"] == "Not Started"
    assert update_payload["properties"]["Status"]["status"]["name"] == "Passed"


def test_status_property_maps_notion_default_status_options() -> None:
    store = NotionLearningStore("secret", "abc")
    store.property_types = {"Status": "status"}
    store.status_options = ["Not started", "In progress", "Done"]
    passed = LearningVerification(passed=True, mastery_score=0.9, feedback="Clear.")
    failed = LearningVerification(passed=False, mastery_score=0.4, feedback="Needs work.")

    create_payload = store.build_create_page_payload("Anemia", "materials/anemia.txt", sample_checkpoint())
    pass_payload = store.build_update_page_payload(passed, attempt_count=1)
    fail_payload = store.build_update_page_payload(failed, attempt_count=1)

    assert create_payload["properties"]["Status"]["status"]["name"] == "Not started"
    assert pass_payload["properties"]["Status"]["status"]["name"] == "Done"
    assert fail_payload["properties"]["Status"]["status"]["name"] == "In progress"


def test_reflection_blocks_include_todos() -> None:
    store = NotionLearningStore("secret", "abc")
    verification = LearningVerification(
        passed=False,
        mastery_score=0.4,
        missing_key_points=["oxygen transport"],
        feedback="Missing oxygen transport.",
    )
    reflection = ReflectionOutput(todos=["Review oxygen transport"])

    blocks = store.build_reflection_blocks(reflection, verification)

    assert any(block["type"] == "to_do" for block in blocks)


def test_answer_history_blocks_include_original_answer() -> None:
    store = NotionLearningStore("secret", "abc")
    verification = LearningVerification(
        passed=True,
        mastery_score=0.85,
        feedback="Clear route explanation.",
    )

    blocks = store.build_answer_history_blocks(
        "上下腔静脉到右心房，再到肺和全身。",
        verification,
        attempt_count=2,
    )
    combined = "\n".join(
        block[block["type"]]["rich_text"][0]["text"]["content"]
        for block in blocks
        if block[block["type"]]["rich_text"]
    )

    assert "上下腔静脉到右心房" in combined
    assert "Mastery score: 0.85" in combined


def test_normalize_page_id_accepts_notion_urls() -> None:
    page_id = "36f55c5013f180bd9bc6d15590175d52"
    url = f"https://www.notion.so/workspace/Checkpoint-{page_id}?pvs=4"

    assert normalize_page_id(url) == page_id


def test_parse_checkpoint_sections_from_blocks() -> None:
    store = NotionLearningStore("secret", "abc")
    blocks = store.build_checkpoint_blocks(sample_checkpoint())

    parsed = store._parse_checkpoint_sections(blocks)

    assert parsed["teach_back_question"] == "Explain why anemia causes fatigue."
    assert parsed["pass_criteria"] == ["Mentions red blood cells", "Explains oxygen transport"]
    assert parsed["sub_checkpoints"] == ["RBC role", "Hemoglobin role"]
    assert parsed["todos"] == ["Write one simple hemoglobin sentence"]


def test_memory_summary_blocks_include_memory_kind_and_text() -> None:
    store = NotionLearningStore("secret", "abc")
    memory = MemoryRecord(kind="weakness", text="Needs reinforcement on hemoglobin.")

    blocks = store.build_memory_summary_blocks([memory])
    combined = str(blocks)

    assert "Memory context" in combined
    assert "weakness: Needs reinforcement on hemoglobin." in combined


class FakeSchemaSession:
    def __init__(self) -> None:
        self.requests = []

    def request(self, method, url, headers=None, json=None, timeout=None):
        self.requests.append({"method": method, "url": url, "json": json})
        if method == "GET" and "/databases/" in url:
            return FakeResponse(
                {
                    "properties": {
                        "Name": {"type": "title"},
                        "Topic": {"type": "select"},
                        "Status": {
                            "type": "status",
                            "status": {"options": [{"name": "Not started"}, {"name": "In progress"}, {"name": "Done"}]},
                        },
                        "Mastery Score": {"type": "number"},
                        "Attempt Count": {"type": "number"},
                        "Misconception": {"type": "checkbox"},
                        "Missing Key Points": {"type": "rich_text"},
                        "Last Feedback": {"type": "rich_text"},
                        "Due Date": {"type": "date"},
                        "Source": {"type": "rich_text"},
                    }
                }
            )
        if method == "POST" and url.endswith("/pages"):
            return FakeResponse({"id": "notion-page-1"})
        if method == "PATCH":
            return FakeResponse({})
        return FakeResponse({})


class FakeResponse:
    status_code = 200
    content = b"{}"
    text = "{}"

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def test_ensure_schema_discovers_name_title_and_status_payload() -> None:
    session = FakeSchemaSession()
    store = NotionLearningStore("secret", "abc", session=session)

    store.ensure_database_schema()
    page_id = store.create_checkpoint_page("Anemia", "unit-test", sample_checkpoint())

    create_payload = session.requests[-1]["json"]
    assert page_id == "notion-page-1"
    assert "Name" in create_payload["properties"]
    assert "Checkpoint" not in create_payload["properties"]
    assert create_payload["properties"]["Status"]["status"]["name"] == "Not started"
    assert create_payload["properties"]["Topic"]["select"]["name"] == "Anemia"


def test_topic_property_supports_multi_select_payload() -> None:
    store = NotionLearningStore("secret", "abc")
    store.property_types = {"Checkpoint": "title", "Topic": "multi_select", "Status": "select", "Source": "rich_text"}

    payload = store.build_create_page_payload(["Anemia", "Physiology"], "unit-test", sample_checkpoint())

    assert payload["properties"]["Topic"]["multi_select"] == [{"name": "Anemia"}, {"name": "Physiology"}]
