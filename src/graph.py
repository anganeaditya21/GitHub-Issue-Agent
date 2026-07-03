"""The LangGraph orchestrator.

This module builds the graph that connects all agents in order, then compiles
it into a runnable object. The *edges* declared here ARE the orchestration
logic: they define which agent runs next. To change the workflow later, change
the edges here — the agents themselves stay untouched.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from src.agents.classifier import classifier
from src.agents.planner import planner
from src.agents.pr_opener import pr_opener
from src.agents.reader import reader
from src.agents.test_writer import test_writer
from src.agents.verifier import verifier
from src.agents.writer import writer
from src.state import AgentState
from src.tracing import traced


# Hard cap on Writer attempts, so the retry loop can never run forever.
MAX_ATTEMPTS = 3


def route_after_verify(state: AgentState) -> str:
    """Decide the next node after verification (the orchestrator's decision).

    - tests passed            -> open the PR
    - failed, retries left    -> loop back to the Writer to fix it
    - failed, out of retries  -> stop (report the failure, no PR)
    """
    if state.get("tests_passed"):
        return "pr_opener"
    if state.get("attempts", 0) < MAX_ATTEMPTS:
        return "writer"
    return "end"


def route_after_writer(state: AgentState) -> str:
    """Decide how to verify the patch, based on the issue type.

    Behavioral issues get freshly written tests; refactors skip test writing and
    are verified by running the repo's existing tests (a regression check).
    """
    return "verifier" if state.get("issue_type") == "refactor" else "test_writer"


def build_graph():
    """Build and compile the agent graph.

    Returns the compiled graph, which exposes `.invoke(initial_state)` to run
    the whole pipeline from START to END.
    """
    builder = StateGraph(AgentState)

    # Register each agent as a node: a string name mapped to its function.
    # Each node is wrapped with `traced(...)` so the terminal shows when it runs
    # and a preview of what it produced. Tracing stays out of the agent files.
    builder.add_node("classifier", traced("Classifier")(classifier))
    builder.add_node("reader", traced("Reader agent")(reader))
    builder.add_node("planner", traced("Planner agent")(planner))
    builder.add_node("writer", traced("Writer agent")(writer))
    builder.add_node("test_writer", traced("Test Writer agent")(test_writer))
    builder.add_node("verifier", traced("Verifier")(verifier))
    builder.add_node("pr_opener", traced("PR Opener agent")(pr_opener))

    # Declare the flow. Most edges are fixed arrows...
    builder.add_edge(START, "classifier")
    builder.add_edge("classifier", "reader")
    builder.add_edge("reader", "planner")
    builder.add_edge("planner", "writer")

    # After the Writer, verify the right way for the issue type:
    #   behavioral -> write tests then verify;  refactor -> verify existing tests.
    builder.add_conditional_edges(
        "writer",
        route_after_writer,
        {"test_writer": "test_writer", "verifier": "verifier"},
    )
    builder.add_edge("test_writer", "verifier")

    # ...but after verification the orchestrator DECIDES: open a PR only if the
    # tests passed, otherwise end. The mapping translates the router's return
    # value into the next node (or END).
    # The "writer" arm creates a CYCLE: verifier -> writer -> test_writer (no-op
    # on retries) -> verifier -> ... until tests pass or MAX_ATTEMPTS is hit.
    builder.add_conditional_edges(
        "verifier",
        route_after_verify,
        {"pr_opener": "pr_opener", "writer": "writer", "end": END},
    )
    builder.add_edge("pr_opener", END)

    # compile() validates the graph (reachability, entry point) and returns a
    # runnable object. Structural errors surface here, at build time.
    return builder.compile()


# Build once at import time so callers can just import and use it.
graph = build_graph()
