"""LangGraph export used by langgraph.json."""

from __future__ import annotations

from .runtime import build_runtime

runtime = build_runtime()
graph = runtime.graph
