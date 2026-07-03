"""Reader agent (RAG-based).

Retrieves the code most relevant to the issue using semantic search over
embeddings, rather than asking an LLM to guess by file name. This makes the
Reader a non-LLM node: it embeds the issue and the code chunks and returns the
closest chunks as context. It still only retrieves — it never reasons about the
fix (that stays the Planner's job).
"""

from __future__ import annotations

from src.config import get_repo_path
from src.state import AgentState
from src.tools.rag import retrieve


def reader(state: AgentState) -> AgentState:
    """Return the code chunks most semantically relevant to the issue."""
    context = retrieve(state["issue"], get_repo_path())
    return {"context": context}
