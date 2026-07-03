"""Planner agent.

Reads the issue and the code the Reader fetched, then produces a step-by-step
plan describing what to change and where — without writing the actual code
(that is the Writer's job). It is a pure reasoning node: no tools, no file
access, it works only on what is already in the state.

The plan is returned as plain text (not structured output) because its consumer
is another LLM (the Writer), which reads prose well. We reserve structured
output for results that *code* must consume.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage

from src.config import get_llm
from src.state import AgentState

# Role + rules. The prompt enforces the architectural split (plan, don't code)
# and keeps the fix minimal and reviewable.
SYSTEM_PROMPT: str = (
    "You are a senior software engineer writing a fix plan for another engineer. "
    "Given an issue and the relevant source code, produce a concise, numbered, "
    "step-by-step plan describing EXACTLY what changes to make and in which file "
    "and function.\n\n"
    "Rules:\n"
    "- Describe the changes; do NOT write the final code.\n"
    "- Be specific: name the file, the function, and what to change.\n"
    "- Keep it focused on fixing the issue — no unrelated refactoring.\n"
    "- If the provided code does not contain what's needed, say so briefly."
)


def planner(state: AgentState) -> AgentState:
    """Produce a step-by-step fix plan from the issue and context."""
    llm = get_llm()
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Issue:\n{state['issue']}\n\n"
                f"Relevant code:\n{state['context']}\n\n"
                "Write the step-by-step fix plan."
            )
        ),
    ]
    response = llm.invoke(messages)
    return {"plan": response.content}
