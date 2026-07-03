"""Classifier agent.

Labels the issue as "behavioral" or "refactor" so the graph can verify it the
right way:

- behavioral: the fix changes what the code does -> write new tests and run them.
- refactor:   no behavior change (rename, dedupe, cleanup) -> there is nothing
              new to assert, so we instead run the EXISTING tests to prove the
              change didn't break anything.

This is what makes verification work for both kinds of issue.
"""

from __future__ import annotations

from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.config import get_llm
from src.state import AgentState

SYSTEM_PROMPT: str = (
    "You classify a software issue into exactly one category:\n"
    "- 'behavioral': fixing it changes what the code DOES (wrong output, a crash, "
    "a missing case) — it can be verified by asserting outputs.\n"
    "- 'refactor': fixing it does NOT change behavior (renaming, removing "
    "duplication, formatting, cleanup) — there is nothing new to assert.\n"
    "Choose the single best category."
)


class IssueType(BaseModel):
    """The structured classification the LLM must return."""

    type: Literal["behavioral", "refactor"] = Field(
        description="Whether fixing the issue changes behavior or is a pure refactor."
    )


def classifier(state: AgentState) -> AgentState:
    """Classify the issue as behavioral or refactor."""
    llm = get_llm().with_structured_output(IssueType)
    result = llm.invoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=f"Issue:\n{state['issue']}"),
        ]
    )
    return {"issue_type": result.type}
