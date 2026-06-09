"""Notion persistence for learning checkpoints."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import requests

from .models import LearningCheckpoint, LearningVerification, MemoryRecord, ReflectionOutput

NOTION_BASE_URL = "https://api.notion.com/v1"
REQUIRED_PROPERTIES: Mapping[str, set[str]] = {
    "Topic": {"select", "multi_select", "rich_text"},
    "Status": {"select", "status"},
    "Mastery Score": {"number"},
    "Attempt Count": {"number"},
    "Misconception": {"checkbox"},
    "Missing Key Points": {"rich_text"},
    "Last Feedback": {"rich_text"},
    "Due Date": {"date"},
    "Source": {"rich_text", "select", "url"},
}
TITLE_CANDIDATES = ("Checkpoint", "Name")
STATUS_ALIASES: Mapping[str, tuple[str, ...]] = {
    "Not Started": ("Not Started", "Not started", "To Do", "To do", "Todo", "Backlog"),
    "In Progress": ("In Progress", "In progress", "Doing"),
    "Passed": ("Passed", "Done", "Complete", "Completed"),
    "Needs Review": ("Needs Review", "Needs review", "Review", "In Review", "Needs Revision", "Needs revision", "In Progress", "In progress"),
}
WORKFLOW_STATUSES = ("Not Started", "Passed", "Needs Review")


class NotionError(RuntimeError):
    """Raised when Notion rejects a request or the database schema is invalid."""


def _now_label() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _clip(text: Any, limit: int = 1900) -> str:
    value = "" if text is None else str(text)
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _rich_text(text: Any) -> List[Dict[str, Any]]:
    content = _clip(text)
    return [{"type": "text", "text": {"content": content}}] if content else []


def _text_block(block_type: str, text: str) -> Dict[str, Any]:
    return {
        "object": "block",
        "type": block_type,
        block_type: {"rich_text": _rich_text(text)},
    }


def _heading(text: str, level: int = 2) -> Dict[str, Any]:
    block_type = f"heading_{level}"
    return _text_block(block_type, text)


def _paragraph(text: str) -> Dict[str, Any]:
    return _text_block("paragraph", text)


def _bulleted(text: str) -> Dict[str, Any]:
    return _text_block("bulleted_list_item", text)


def _todo(text: str, checked: bool = False) -> Dict[str, Any]:
    return {
        "object": "block",
        "type": "to_do",
        "to_do": {"rich_text": _rich_text(text), "checked": checked},
    }


def _plain_rich_text(items: Iterable[Mapping[str, Any]]) -> str:
    return "".join(str(item.get("plain_text") or item.get("text", {}).get("content", "")) for item in items)


def _property_plain_text(prop: Optional[Mapping[str, Any]]) -> str:
    if not prop:
        return ""
    prop_type = prop.get("type")
    if prop_type in {"title", "rich_text"}:
        return _plain_rich_text(prop.get(prop_type, []))
    if prop_type in {"select", "status"}:
        return str((prop.get(prop_type) or {}).get("name") or "")
    if prop_type == "multi_select":
        return ", ".join(str(item.get("name") or "") for item in prop.get("multi_select", []) if item.get("name"))
    if prop_type == "url":
        return str(prop.get("url") or "")
    if prop_type == "number":
        value = prop.get("number")
        return "" if value is None else str(value)
    return ""


def _block_plain_text(block: Mapping[str, Any]) -> str:
    block_type = block.get("type", "")
    payload = block.get(block_type, {})
    return _plain_rich_text(payload.get("rich_text", []))


def normalize_page_id(page_ref: str) -> str:
    """Extract a Notion page id from a raw id or copied Notion URL."""

    cleaned = page_ref.strip()
    uuid_match = re.search(
        r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})",
        cleaned,
    )
    if uuid_match:
        return uuid_match.group(1).replace("-", "")
    compact_match = re.search(r"([0-9a-fA-F]{32})", cleaned)
    if compact_match:
        return compact_match.group(1)
    raise NotionError(f"Could not find a Notion page id in: {page_ref}")


class NotionLearningStore:
    """Small wrapper around the Notion API used by the agent."""

    def __init__(
        self,
        api_key: str,
        database_id: str,
        *,
        notion_version: str = "2022-06-28",
        session: Optional[requests.Session] = None,
    ) -> None:
        self.api_key = api_key
        self.database_id = database_id.replace("-", "")
        self.notion_version = notion_version
        self.session = session or requests.Session()
        self.title_property = "Checkpoint"
        self.property_types: Dict[str, str] = {"Checkpoint": "title"}
        self.status_options: List[str] = []
        self._schema_validated = False

    @property
    def headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Notion-Version": self.notion_version,
            "Content-Type": "application/json",
        }

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        response = self.session.request(
            method,
            f"{NOTION_BASE_URL}{path}",
            headers=self.headers,
            json=payload,
            timeout=30,
        )
        if response.status_code >= 400:
            detail = response.text
            raise NotionError(f"Notion API {method} {path} failed with {response.status_code}: {detail}")
        return response.json() if response.content else {}

    def validate_database_schema(self) -> None:
        database = self._request("GET", f"/databases/{self.database_id}")
        properties = database.get("properties", {})
        title_property = self._find_title_property(properties)
        errors: List[str] = []
        if title_property is None:
            errors.append("missing title property named Checkpoint or Name")
        for name, accepted_types in REQUIRED_PROPERTIES.items():
            prop = properties.get(name)
            if prop is None:
                errors.append(f"missing property {name}")
                continue
            prop_type = prop.get("type")
            if prop_type not in accepted_types:
                expected = "/".join(sorted(accepted_types))
                errors.append(f"{name} should be {expected}, got {prop_type}")

        self.title_property = title_property or "Checkpoint"
        self.property_types = {name: prop.get("type", "") for name, prop in properties.items()}
        status_prop = properties.get("Status")
        if status_prop and status_prop.get("type") in {"select", "status"}:
            self.status_options = self._extract_status_options(status_prop)
            missing_statuses = [status for status in WORKFLOW_STATUSES if not self._resolve_status_name(status)]
            if missing_statuses:
                available = ", ".join(self.status_options) if self.status_options else "(none)"
                expected = ", ".join(WORKFLOW_STATUSES)
                missing = ", ".join(missing_statuses)
                errors.append(
                    "Status is missing usable options for "
                    f"{missing}. Add options compatible with {expected}, "
                    f"or keep Notion defaults Not started/In progress/Done. Available: {available}"
                )

        if errors:
            raise NotionError("Invalid Notion database schema: " + "; ".join(errors))
        self._schema_validated = True

    def ensure_database_schema(self) -> None:
        if not self._schema_validated:
            self.validate_database_schema()

    def _find_title_property(self, properties: Mapping[str, Any]) -> Optional[str]:
        for name in TITLE_CANDIDATES:
            prop = properties.get(name)
            if prop and prop.get("type") == "title":
                return name
        return None

    def _extract_status_options(self, status_property: Mapping[str, Any]) -> List[str]:
        prop_type = status_property.get("type", "")
        status_config = status_property.get(prop_type, {})
        return [
            option.get("name", "")
            for option in status_config.get("options", [])
            if option.get("name")
        ]

    def build_create_page_payload(self, topic: str | Sequence[str], source: str, checkpoint: LearningCheckpoint) -> Dict[str, Any]:
        return {
            "parent": {"database_id": self.database_id},
            "properties": self._page_properties_payload(topic, source, checkpoint),
        }

    def build_update_page_payload(self, verification: LearningVerification, attempt_count: int) -> Dict[str, Any]:
        status = "Passed" if verification.passed else "Needs Review"
        return {
            "properties": {
                "Status": self._status_property(status),
                "Mastery Score": {"number": verification.mastery_score},
                "Attempt Count": {"number": attempt_count},
                "Misconception": {"checkbox": verification.misconception_detected},
                "Missing Key Points": {"rich_text": _rich_text(", ".join(verification.missing_key_points))},
                "Last Feedback": {"rich_text": _rich_text(verification.feedback)},
            }
        }

    def build_checkpoint_blocks(self, checkpoint: LearningCheckpoint) -> List[Dict[str, Any]]:
        blocks: List[Dict[str, Any]] = [
            _heading("Teach-back question", 2),
            _paragraph(checkpoint.teach_back_question),
            _heading("Pass criteria", 2),
        ]
        blocks.extend(_bulleted(item) for item in checkpoint.pass_criteria)
        blocks.append(_heading("Sub-checkpoints", 2))
        blocks.extend(_bulleted(item) for item in checkpoint.sub_checkpoints)
        blocks.append(_heading("Todo list", 2))
        blocks.extend(_todo(item) for item in checkpoint.todos)
        blocks.append(_heading("Answer history", 2))
        return blocks

    def build_reflection_blocks(
        self,
        reflection: ReflectionOutput,
        verification: LearningVerification,
    ) -> List[Dict[str, Any]]:
        blocks = [
            _heading(f"Review attempt - {_now_label()}", 3),
            _paragraph(f"Feedback: {verification.feedback}"),
        ]
        if verification.missing_key_points:
            blocks.append(_paragraph("Missing key points: " + ", ".join(verification.missing_key_points)))
        if reflection.root_cause:
            blocks.append(_paragraph("Likely root cause: " + reflection.root_cause))
        if reflection.sub_checkpoints:
            blocks.append(_paragraph("Targeted sub-checkpoints:"))
            blocks.extend(_bulleted(item) for item in reflection.sub_checkpoints)
        blocks.extend(_todo(item) for item in reflection.todos)
        return blocks

    def build_answer_history_blocks(
        self,
        answer: str,
        verification: LearningVerification,
        attempt_count: int,
    ) -> List[Dict[str, Any]]:
        result = "Passed" if verification.passed else "Needs Review"
        blocks = [
            _heading(f"Attempt {attempt_count} - {result} - {_now_label()}", 3),
            _paragraph("Answer:"),
            _paragraph(answer or "(empty answer)"),
            _paragraph(f"Mastery score: {verification.mastery_score:.2f}"),
            _paragraph(f"Feedback: {verification.feedback or '(no feedback)'}"),
        ]
        if verification.missing_key_points:
            blocks.append(_paragraph("Missing key points: " + ", ".join(verification.missing_key_points)))
        if verification.misconception_detected:
            blocks.append(_paragraph("Misconception: " + verification.misconception_type))
        return blocks

    def build_memory_summary_blocks(self, memories: Iterable[MemoryRecord | str]) -> List[Dict[str, Any]]:
        items = []
        for memory in memories:
            if isinstance(memory, MemoryRecord):
                items.append(f"{memory.kind}: {memory.text}")
            else:
                items.append(str(memory))
        if not items:
            return []
        blocks = [_heading(f"Memory context - {_now_label()}", 3)]
        blocks.extend(_bulleted(item) for item in items)
        return blocks

    def create_checkpoint_page(self, topic: str | Sequence[str], source: str, checkpoint: LearningCheckpoint) -> str:
        payload = self.build_create_page_payload(topic, source, checkpoint)
        response = self._request("POST", "/pages", payload)
        page_id = response.get("id")
        if not page_id:
            raise NotionError("Notion did not return a page id for the checkpoint.")
        return page_id

    def append_checkpoint_blocks(self, page_id: str, checkpoint: LearningCheckpoint) -> None:
        self._append_blocks(page_id, self.build_checkpoint_blocks(checkpoint))

    def update_verification_result(
        self,
        page_id: str,
        verification: LearningVerification,
        attempt_count: int,
        answer: str = "",
    ) -> None:
        self._request("PATCH", f"/pages/{page_id}", self.build_update_page_payload(verification, attempt_count))
        self._append_blocks(page_id, self.build_answer_history_blocks(answer, verification, attempt_count))

    def append_reflection_todos(
        self,
        page_id: str,
        reflection: ReflectionOutput,
        verification: LearningVerification,
    ) -> None:
        self._append_blocks(page_id, self.build_reflection_blocks(reflection, verification))

    def append_memory_summary(self, page_id: str, memories: Iterable[MemoryRecord | str]) -> None:
        self._append_blocks(page_id, self.build_memory_summary_blocks(memories))

    def _page_properties_payload(
        self,
        topic: str | Sequence[str],
        source: str,
        checkpoint: LearningCheckpoint,
    ) -> Dict[str, Any]:
        properties: Dict[str, Any] = {
            self.title_property: {"title": _rich_text(checkpoint.concept)},
            "Status": self._status_property("Not Started"),
            "Mastery Score": {"number": None},
            "Attempt Count": {"number": 0},
            "Misconception": {"checkbox": False},
            "Missing Key Points": {"rich_text": []},
            "Last Feedback": {"rich_text": []},
        }
        properties["Topic"] = self._typed_text_property("Topic", topic)
        properties["Source"] = self._typed_text_property("Source", source)
        return properties

    def _status_property(self, value: str) -> Dict[str, Any]:
        prop_type = self.property_types.get("Status", "select")
        status_name = self._resolve_status_name(value) or value
        if prop_type == "status":
            return {"status": {"name": status_name}}
        return {"select": {"name": status_name}}

    def _resolve_status_name(self, value: str) -> str:
        if not self.status_options:
            return value
        by_lower = {option.casefold(): option for option in self.status_options}
        for candidate in STATUS_ALIASES.get(value, (value,)):
            match = by_lower.get(candidate.casefold())
            if match:
                return match
        return ""

    def _typed_text_property(self, name: str, value: Any) -> Dict[str, Any]:
        prop_type = self.property_types.get(name, "rich_text")
        values = self._property_values(value)
        if prop_type == "multi_select":
            return {"multi_select": [{"name": _clip(item, 100)} for item in values]}
        if prop_type == "select":
            return {"select": {"name": _clip(values[0] if values else "", 100)}}
        if prop_type == "url":
            return {"url": _clip(", ".join(values), 2000)}
        return {"rich_text": _rich_text(", ".join(values))}

    def _property_values(self, value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return [str(item).strip() for item in value if str(item).strip()]

    def _append_blocks(self, page_id: str, blocks: Iterable[Dict[str, Any]]) -> None:
        block_list = list(blocks)
        for start in range(0, len(block_list), 100):
            chunk = block_list[start : start + 100]
            if chunk:
                self._request("PATCH", f"/blocks/{page_id}/children", {"children": chunk})

    def load_checkpoint_page(self, page_ref: str) -> Dict[str, Any]:
        """Read an existing Notion checkpoint page and reconstruct agent input."""

        page_id = normalize_page_id(page_ref)
        page = self._request("GET", f"/pages/{page_id}")
        blocks = self._get_block_children(page_id)
        properties = page.get("properties", {})
        concept = _property_plain_text(properties.get(self.title_property))
        if not concept:
            for candidate in TITLE_CANDIDATES:
                concept = _property_plain_text(properties.get(candidate))
                if concept:
                    break

        sections = self._parse_checkpoint_sections(blocks)
        topic = _property_plain_text(properties.get("Topic"))
        source = _property_plain_text(properties.get("Source"))
        attempt_text = _property_plain_text(properties.get("Attempt Count"))
        try:
            attempt_count = int(float(attempt_text)) if attempt_text else 0
        except ValueError:
            attempt_count = 0

        checkpoint = LearningCheckpoint(
            concept=concept or "Existing Notion checkpoint",
            teach_back_question=sections.get("teach_back_question", ""),
            pass_criteria=sections.get("pass_criteria", []),
            sub_checkpoints=sections.get("sub_checkpoints", []),
            todos=sections.get("todos", []),
            common_misconceptions=sections.get("common_misconceptions", []),
        )
        material = self._blocks_to_material(blocks)
        return {
            "page_id": page_id,
            "topic": topic,
            "source": source,
            "attempt_count": attempt_count,
            "checkpoint": checkpoint,
            "material": material,
        }

    def _get_block_children(self, block_id: str) -> List[Dict[str, Any]]:
        children: List[Dict[str, Any]] = []
        cursor: Optional[str] = None
        while True:
            path = f"/blocks/{block_id}/children?page_size=100"
            if cursor:
                path += f"&start_cursor={cursor}"
            response = self._request("GET", path)
            children.extend(response.get("results", []))
            if not response.get("has_more"):
                break
            cursor = response.get("next_cursor")
        return children

    def _parse_checkpoint_sections(self, blocks: List[Mapping[str, Any]]) -> Dict[str, Any]:
        section = ""
        parsed: Dict[str, Any] = {
            "teach_back_question": "",
            "pass_criteria": [],
            "sub_checkpoints": [],
            "todos": [],
            "common_misconceptions": [],
        }
        heading_map = {
            "teach-back question": "teach_back_question",
            "teach back question": "teach_back_question",
            "pass criteria": "pass_criteria",
            "criteria": "pass_criteria",
            "sub-checkpoints": "sub_checkpoints",
            "sub checkpoints": "sub_checkpoints",
            "todo list": "todos",
            "todos": "todos",
            "common misconceptions": "common_misconceptions",
        }
        for block in blocks:
            block_type = block.get("type", "")
            text = _block_plain_text(block).strip()
            if not text:
                continue
            if block_type.startswith("heading_"):
                normalized = text.casefold()
                section = heading_map.get(normalized, "")
                continue
            if section == "teach_back_question" and not parsed["teach_back_question"]:
                parsed["teach_back_question"] = text
            elif section in {"pass_criteria", "sub_checkpoints", "todos", "common_misconceptions"}:
                parsed[section].append(text)
        return parsed

    def _blocks_to_material(self, blocks: List[Mapping[str, Any]]) -> str:
        lines = []
        for block in blocks:
            text = _block_plain_text(block).strip()
            if text:
                lines.append(text)
        return "\n".join(lines)


@dataclass
class InMemoryLearningStore:
    """Notion-compatible store used for dry-runs and tests."""

    title_property: str = "Checkpoint"
    property_types: Dict[str, str] = field(default_factory=lambda: {"Checkpoint": "title"})
    pages: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    counter: int = 0

    def validate_database_schema(self) -> None:
        return None

    def create_checkpoint_page(self, topic: str | Sequence[str], source: str, checkpoint: LearningCheckpoint) -> str:
        self.counter += 1
        page_id = f"dry-run-page-{self.counter}"
        self.pages[page_id] = {
            "topic": topic,
            "source": source,
            "checkpoint": checkpoint,
            "properties": {"Status": "Not Started", "Attempt Count": 0},
            "blocks": [],
        }
        return page_id

    def append_checkpoint_blocks(self, page_id: str, checkpoint: LearningCheckpoint) -> None:
        self.pages[page_id]["blocks"].extend(NotionLearningStore("", "").build_checkpoint_blocks(checkpoint))

    def update_verification_result(
        self,
        page_id: str,
        verification: LearningVerification,
        attempt_count: int,
        answer: str = "",
    ) -> None:
        self.pages[page_id]["properties"].update(
            {
                "Status": "Passed" if verification.passed else "Needs Review",
                "Mastery Score": verification.mastery_score,
                "Attempt Count": attempt_count,
                "Misconception": verification.misconception_detected,
                "Missing Key Points": verification.missing_key_points,
                "Last Feedback": verification.feedback,
            }
        )
        blocks = NotionLearningStore("", "").build_answer_history_blocks(answer, verification, attempt_count)
        self.pages[page_id]["blocks"].extend(blocks)

    def append_reflection_todos(
        self,
        page_id: str,
        reflection: ReflectionOutput,
        verification: LearningVerification,
    ) -> None:
        blocks = NotionLearningStore("", "").build_reflection_blocks(reflection, verification)
        self.pages[page_id]["blocks"].extend(blocks)

    def append_memory_summary(self, page_id: str, memories: Iterable[MemoryRecord | str]) -> None:
        blocks = NotionLearningStore("", "").build_memory_summary_blocks(memories)
        self.pages[page_id]["blocks"].extend(blocks)


NotionWriter = NotionLearningStore
