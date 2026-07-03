"""Lightweight progress logging for graph nodes.

`traced` wraps a node function so the terminal shows when each agent starts and
a short preview of what it produced. Tracing is a cross-cutting concern, so we
apply it at graph-wiring time (in graph.py) and keep the agent files clean.
"""

from __future__ import annotations

from typing import Callable

from src.state import AgentState

# Node functions all share this shape: state in -> partial update out.
Node = Callable[[AgentState], AgentState]

# Long fields (context, patch, tests, test_output) are truncated in the preview.
_PREVIEW_LIMIT = 400


def traced(label: str) -> Callable[[Node], Node]:
    """Return a decorator that announces a node and previews its output."""

    def decorator(node: Node) -> Node:
        def wrapper(state: AgentState) -> AgentState:
            print(f"\n{'=' * 60}")
            print(f">> {label} is working...")
            print("=" * 60)

            update = node(state)

            for key, value in update.items():
                preview = str(value)
                if len(preview) > _PREVIEW_LIMIT:
                    preview = preview[:_PREVIEW_LIMIT] + " ...[truncated]"
                print(f"   [{key}]:\n{preview}\n")
            return update

        return wrapper

    return decorator
