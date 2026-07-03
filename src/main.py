"""Entry point: run the agent graph on an issue and print the final state.

Run with:  uv run python -m src.main
"""

from __future__ import annotations

from src.graph import graph
from src.state import AgentState


def main() -> None:
    """Invoke the graph with a sample issue and print the resulting state."""
    initial_state: AgentState = {
    "issue": """Division by zero is not handled in calculator.py:34-36:
    def divide(a, b):
        # TODO: handle division by zero
        return a / b""",
    }

    final_state = graph.invoke(initial_state)

    print("Final AgentState:")
    for key, value in final_state.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
