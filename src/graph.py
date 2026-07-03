"""The LangGraph orchestrator.

This module builds the graph that connects all agents in order, then compiles
it into a runnable object. The *edges* declared here ARE the orchestration
logic: they define which agent runs next. To change the workflow later, change
the edges here — the agents themselves stay untouched.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from src.agents.planner import planner
from src.agents.pr_opener import pr_opener
from src.agents.reader import reader
from src.agents.test_writer import test_writer
from src.agents.verifier import verifier
from src.agents.writer import writer
from src.state import AgentState


def route_after_verify(state: AgentState) -> str:
    """Decide the next node after verification.

    This is the orchestrator making a real decision: open a PR only if the
    generated tests passed; otherwise stop (report the failure, no PR).
    """
    return "pr_opener" if state.get("tests_passed") else "end"


def build_graph():
    """Build and compile the agent graph.

    Returns the compiled graph, which exposes `.invoke(initial_state)` to run
    the whole pipeline from START to END.
    """
    builder = StateGraph(AgentState)

    # Register each agent as a node: a string name mapped to its function.
    builder.add_node("reader", reader)
    builder.add_node("planner", planner)
    builder.add_node("writer", writer)
    builder.add_node("test_writer", test_writer)
    builder.add_node("verifier", verifier)
    builder.add_node("pr_opener", pr_opener)

    # Declare the flow. Most edges are fixed arrows...
    builder.add_edge(START, "reader")
    builder.add_edge("reader", "planner")
    builder.add_edge("planner", "writer")
    builder.add_edge("writer", "test_writer")
    builder.add_edge("test_writer", "verifier")

    # ...but after verification the orchestrator DECIDES: open a PR only if the
    # tests passed, otherwise end. The mapping translates the router's return
    # value into the next node (or END).
    builder.add_conditional_edges(
        "verifier",
        route_after_verify,
        {"pr_opener": "pr_opener", "end": END},
    )
    builder.add_edge("pr_opener", END)

    # compile() validates the graph (reachability, entry point) and returns a
    # runnable object. Structural errors surface here, at build time.
    return builder.compile()


# Build once at import time so callers can just import and use it.
graph = build_graph()
