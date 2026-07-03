"""Test Writer agent.

Reads the fix (the patch) plus the issue/plan and writes pytest tests that
verify the fix works. It produces the COMPLETE content of a single test file
(a full-file approach, like the Writer) plus the path where it should live.

Structured output is used because the result is written to disk by code later
(the PR Opener), so it needs a guaranteed (path, content) shape.

Kept separate from the Writer on purpose: the same model that wrote the code
tends to test only what it wrote, so a distinct step re-reads the issue as the
source of truth and keeps responsibilities cleanly split.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.config import get_llm
from src.state import AgentState

SYSTEM_PROMPT: str = (
    "You are a software engineer writing automated tests with pytest that verify "
    "a fix. You are given the issue, the fix plan, the path of the changed file, "
    "and its new content. Write a single pytest test file that:\n"
    "- Tests the specific behavior from the issue (the bug case).\n"
    "- Includes at least one normal/expected-behavior case.\n"
    "- Imports the code under test correctly, based on the given file path.\n"
    "- Is self-contained and runnable with pytest.\n\n"
    "Rules:\n"
    "- Return the full content of ONE test file.\n"
    "- Use pytest conventions (test_ functions and assert statements).\n"
    "- Do NOT modify the source code; only write tests.\n"
    "- Test ONLY the function/behavior the issue is about; do NOT add tests for "
    "unrelated functions in the file.\n"
    "- Match the project's existing test style and imports if shown."
)


class TestFile(BaseModel):
    """The structured shape the LLM must return: where the tests go, and their content."""

    file_path: str = Field(description="Repo-relative path for the new test file.")
    content: str = Field(description="The complete content of the pytest test file.")


def test_writer(state: AgentState) -> AgentState:
    """Generate a pytest test file that verifies the patch.

    Idempotent: the tests are the stable "spec" for the retry loop, so they are
    generated once. On a retry (tests already present) this is a no-op and the
    same tests are reused while the Writer iterates on the code.
    """
    if state.get("tests"):
        return {}

    llm = get_llm().with_structured_output(TestFile)
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Issue:\n{state['issue']}\n\n"
                f"Plan:\n{state['plan']}\n\n"
                f"Changed file: {state['patch_path']}\n"
                f"New content of the changed file:\n{state['patch']}\n\n"
                f"Existing code / tests for style reference:\n{state['context']}\n\n"
                "Return the test file path and its complete content."
            )
        ),
    ]
    result = llm.invoke(messages)
    return {"tests": result.content, "tests_path": result.file_path}
