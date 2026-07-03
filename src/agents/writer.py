"""Writer agent.

Implements the approved plan as actual code. Given the issue, the plan, and the
current code, it produces the COMPLETE new content of the single source file
that must change (a "full-file rewrite"). It does not touch tests (that is the
Test Writer's job) and does not write to disk (that happens at the PR stage).

Structured output is used here because the result is consumed by *code* later
(the PR Opener writes the file), so it needs a guaranteed shape: a file path
plus the new content.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.config import get_llm, get_repo_path
from src.state import AgentState
from src.tools.filesystem import list_source_files

SYSTEM_PROMPT: str = (
    "You are a senior software engineer implementing an approved fix plan. You "
    "will be given an issue, a step-by-step plan, and the current source code. "
    "Produce the COMPLETE updated content of the ONE source file that must change "
    "to implement the plan.\n\n"
    "Rules:\n"
    "- Return the full, final content of that file — not a diff, not a snippet.\n"
    "- Change only what the plan requires; preserve all other code exactly as-is.\n"
    "- Match the existing code style and conventions.\n"
    "- Do NOT modify or create test files; tests are handled by a separate step.\n"
    "- Choose the single most relevant source file to change."
)


class CodeEdit(BaseModel):
    """The structured shape the LLM must return: which file, and its new content."""

    file_path: str = Field(description="Repo-relative path of the file to change.")
    new_content: str = Field(description="The COMPLETE new content of that file.")


def _first_attempt_prompt(state: AgentState) -> str:
    """Human message for the first attempt."""
    return (
        f"Issue:\n{state['issue']}\n\n"
        f"Plan:\n{state['plan']}\n\n"
        f"Current code:\n{state['context']}\n\n"
        "Return the file path and its complete new content."
    )


def _retry_prompt(state: AgentState) -> str:
    """Human message for a retry: reflect on the previous failure and fix it."""
    return (
        f"Issue:\n{state['issue']}\n\n"
        f"Plan:\n{state['plan']}\n\n"
        "Your PREVIOUS attempt FAILED the tests below. Fix the code so the tests "
        "pass. Change only what is needed.\n\n"
        f"Your previous code ({state['patch_path']}):\n{state['patch']}\n\n"
        f"The tests (do not change these):\n{state['tests']}\n\n"
        f"Test failure output:\n{state['test_output']}\n\n"
        "Return the file path and its complete corrected content."
    )


def writer(state: AgentState) -> AgentState:
    """Produce the full new content of the file that implements the plan.

    On a retry (a previous attempt exists and its tests failed), the Writer
    reflects on the failure — it is shown its previous code and the pytest
    output — and produces a corrected version.
    """
    is_retry = bool(state.get("test_output")) and not state.get("tests_passed")
    human = _retry_prompt(state) if is_retry else _first_attempt_prompt(state)

    llm = get_llm().with_structured_output(CodeEdit)
    edit = llm.invoke(
        [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=human)]
    )

    # Anti-hallucination check: warn (in logs) if the chosen path is not a real
    # repo file. We still keep it — the path is validated again at apply time.
    known_files = set(list_source_files(get_repo_path()))
    if edit.file_path not in known_files:
        print(f"[writer] warning: '{edit.file_path}' is not an existing repo file.")

    return {
        "patch": edit.new_content,
        "patch_path": edit.file_path,
        "attempts": state.get("attempts", 0) + 1,
    }
