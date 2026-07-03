"""The shared state for the multi-agent system.

`AgentState` is the single object that flows through the whole graph. Every
agent reads the fields it needs and returns an update containing only the
field(s) it produces; LangGraph merges that update back into the state.

Think of it as a clipboard attached to the job: each agent writes its part.

For Version 1 every field is a plain string, because agents produce and consume
text. Richer types (a structured Issue, a real diff/patch) can replace these
later without changing this contract's role in the system.
"""

from __future__ import annotations

from typing import TypedDict


class AgentState(TypedDict, total=False):
    """State passed between all agents in the graph.

    `total=False` marks every key as optional. The graph starts with only
    `issue` set; each later field appears once the agent that produces it runs.
    In V1 the pipeline is strictly linear, so a field is always present before
    a downstream agent reads it.
    """

    # Input: the GitHub issue description — the task to solve.
    issue: str

    # Written by the Classifier: "behavioral" (testable output change) or
    # "refactor" (no behavior change). Decides how the fix is verified.
    issue_type: str

    # Written by the Reader agent: relevant code/files gathered for the issue.
    context: str

    # Written by the Planner agent: the step-by-step plan to fix the issue.
    plan: str

    # Written by the Writer agent: the complete new content of the changed file.
    # (In V1 the "patch" is a full-file rewrite, not a diff.)
    patch: str

    # Written by the Writer agent: repo-relative path of the file `patch` replaces.
    patch_path: str

    # Written by the Writer agent: how many times it has attempted the fix.
    # Drives the retry loop's stop condition (see MAX_ATTEMPTS in graph.py).
    attempts: int

    # Written by the Test Writer agent: the full content of a test file.
    tests: str

    # Written by the Test Writer agent: repo-relative path where `tests` should live.
    tests_path: str

    # Written by the Verifier node: did the generated tests pass against the patch?
    tests_passed: bool

    # Written by the Verifier node: captured pytest output (for reporting/debugging).
    test_output: str

    # Written by the PR Opener agent: the URL of the opened pull request.
    pr_url: str
