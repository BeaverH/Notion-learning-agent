"""Runtime assembly for API, LangGraph dev server, and tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .agent import build_chiron_graph
from .config import Settings
from .memory import MemoryManager
from .notion_store import InMemoryLearningStore, NotionLearningStore
from .persistence import PersistenceBundle, build_persistence
from .threads import ThreadRegistry


@dataclass
class ChironRuntime:
    settings: Settings
    persistence: PersistenceBundle
    notion_writer: Any
    graph: Any
    threads: ThreadRegistry
    memories: MemoryManager


def build_notion_writer(settings: Settings) -> Any:
    if settings.disable_notion:
        return InMemoryLearningStore()
    if settings.notion_api_key and settings.notion_database_id:
        return NotionLearningStore(
            settings.notion_api_key,
            settings.notion_database_id,
            notion_version=settings.notion_version,
        )
    return InMemoryLearningStore()


def build_runtime(settings: Settings | None = None) -> ChironRuntime:
    resolved = settings or Settings.load(require_notion=False)
    persistence = build_persistence(resolved)
    notion_writer = build_notion_writer(resolved)
    graph = build_chiron_graph(
        notion_writer,
        resolved,
        checkpointer=persistence.checkpointer,
        memory_store=persistence.store,
    )
    return ChironRuntime(
        settings=resolved,
        persistence=persistence,
        notion_writer=notion_writer,
        graph=graph,
        threads=ThreadRegistry(persistence.store),
        memories=MemoryManager(persistence.store),
    )
