"""Entry point: run the agent graph on an issue and print the final state.

Run with:  uv run python -m src.main
"""

from __future__ import annotations

from src.graph import graph
from src.state import AgentState


def main() -> None:
    """Invoke the graph with a sample issue and print the resulting state."""
    initial_state: AgentState = {
    "issue": """Duplicate helper function
    Location: is_number_check(), calculator.py:53-58
    This is byte-for-byte identical to is_number() in utils.py. Two copies of the same logic means a fix or bugfix must be made in two places — a classic maintenance trap (violates DRY).""",
    }

    final_state = graph.invoke(initial_state)

    print("Final AgentState:")
    for key, value in final_state.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
