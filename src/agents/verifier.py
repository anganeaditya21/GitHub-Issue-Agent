"""Verifier node.

Not an LLM agent — it *runs code*. It applies the generated patch and tests to
an isolated copy of the repository and runs pytest, recording whether the tests
passed. The orchestrator uses that result to decide whether to open a PR.

This is what turns "the AI wrote code" into "the code is verified to work".
"""

from __future__ import annotations

from src.config import get_repo_path
from src.state import AgentState
from src.tools.verification import prepare_temp_repo, run_pytest, write_file


def verifier(state: AgentState) -> AgentState:
    """Apply the patch + tests to a temp copy and run pytest."""
    if not state.get("patch") or not state.get("tests"):
        return {
            "tests_passed": False,
            "test_output": "No patch or tests were produced; nothing to verify.",
        }

    temp_repo = prepare_temp_repo(get_repo_path())
    write_file(temp_repo, state["patch_path"], state["patch"])
    write_file(temp_repo, state["tests_path"], state["tests"])

    passed, output = run_pytest(temp_repo)
    return {"tests_passed": passed, "test_output": output}
