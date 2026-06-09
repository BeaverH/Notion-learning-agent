"""Persistence factories for LangGraph checkpointer and store."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
from typing import Any, Optional

from .config import Settings


@dataclass
class PersistenceBundle:
    checkpointer: Any
    store: Any
    backend: str
    close: Optional[Any] = None


def _setup_if_available(resource: Any) -> None:
    setup = getattr(resource, "setup", None)
    if callable(setup):
        setup()


def build_persistence(settings: Settings) -> PersistenceBundle:
    """Create the best available LangGraph persistence backend."""

    database_url = getattr(settings, "database_url", None)
    if database_url:
        try:
            from langgraph.checkpoint.postgres import PostgresSaver
            from langgraph.store.postgres import PostgresStore

            stack = ExitStack()
            checkpointer = stack.enter_context(PostgresSaver.from_conn_string(database_url))
            store = stack.enter_context(PostgresStore.from_conn_string(database_url))
            _setup_if_available(checkpointer)
            _setup_if_available(store)
            return PersistenceBundle(checkpointer=checkpointer, store=store, backend="postgres", close=stack.close)
        except ImportError as exc:
            raise RuntimeError(
                "CHIRON_DATABASE_URL is set, but Postgres persistence packages are missing. "
                "Install langgraph-checkpoint-postgres and psycopg[binary,pool]."
            ) from exc

    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.store.memory import InMemoryStore

    return PersistenceBundle(checkpointer=InMemorySaver(), store=InMemoryStore(), backend="memory")
