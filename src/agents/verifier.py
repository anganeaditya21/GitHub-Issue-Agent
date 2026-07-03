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
    """Apply the patch (and any new tests) to a temp copy and run pytest.

    For behavioral issues, new tests were written and are run alongside the
    existing ones. For refactors, no new tests exist, so we run only the repo's
    EXISTING tests — a regression check that the change broke nothing.
    """
    if not state.get("patch"):
        return {
            "tests_passed": False,
            "test_output": "No patch was produced; nothing to verify.",
        }

    temp_repo = prepare_temp_repo(get_repo_path())
    write_file(temp_repo, state["patch_path"], state["patch"])

    # New tests only exist for behavioral issues; refactors skip the Test Writer.
    if state.get("tests") and state.get("tests_path"):
        write_file(temp_repo, state["tests_path"], state["tests"])

    passed, output = run_pytest(temp_repo)
    return {"tests_passed": passed, "test_output": output}
