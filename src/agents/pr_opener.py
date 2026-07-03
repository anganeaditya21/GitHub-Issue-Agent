"""PR Opener agent.

The final agent: it ships the work. It has two halves:

1. REASON — an LLM writes a clean pull request title and description.
2. ACT     — the GitHub tools create a branch, commit the patch and the tests,
             and open the pull request.

It reads the artifacts the pipeline produced and writes the resulting PR URL
into the state. Outward-facing writes honor dry-run mode (see tools/github.py).
"""

from __future__ import annotations

from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.config import get_llm
from src.state import AgentState
from src.tools.github import commit_file, create_branch, open_pull_request

SYSTEM_PROMPT: str = (
    "You are a senior engineer writing a clear, professional pull request. Given "
    "an issue, the fix plan, and the changed files, produce:\n"
    "- A concise, descriptive PR title (one line, no trailing period).\n"
    "- A markdown PR body with short sections: Summary, Changes, Testing.\n\n"
    "Keep it factual and based only on the provided information. Do not invent "
    "changes that are not present."
)


class PullRequestText(BaseModel):
    """The structured PR text the LLM must return."""

    title: str = Field(description="Concise, one-line PR title.")
    body: str = Field(description="Markdown PR description (Summary, Changes, Testing).")


def _make_branch_name() -> str:
    """Return a unique branch name so repeated runs never collide."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"fix/agent-{stamp}"


def pr_opener(state: AgentState) -> AgentState:
    """Create a branch, commit the fix and tests, and open a pull request."""
    # Guard: without a patch there is nothing to ship.
    if not state.get("patch") or not state.get("patch_path"):
        return {"pr_url": "No patch produced; pull request not opened."}

    # HALF 1 — REASON: write the PR title and body.
    llm = get_llm().with_structured_output(PullRequestText)
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Issue:\n{state['issue']}\n\n"
                f"Plan:\n{state['plan']}\n\n"
                f"Changed file ({state['patch_path']}):\n{state['patch']}\n\n"
                f"Test file ({state.get('tests_path', 'n/a')}):\n{state.get('tests', '')}\n\n"
                "Write the PR title and body."
            )
        ),
    ]
    pr_text = llm.invoke(messages)

    # HALF 2 — ACT: branch, commit the files, open the PR.
    branch = _make_branch_name()
    create_branch(branch)
    commit_file(branch, state["patch_path"], state["patch"], "Apply fix for issue")
    if state.get("tests") and state.get("tests_path"):
        commit_file(branch, state["tests_path"], state["tests"], "Add tests for fix")

    url = open_pull_request(head=branch, title=pr_text.title, body=pr_text.body)
    return {"pr_url": url}
