"""Reader agent.

Retrieves the code relevant to the issue. It does NOT decide *how* to fix the
issue — that is the Planner's job. The Reader only finds and returns relevant
code, keeping retrieval and reasoning cleanly separated.

Flow:
    1. List the repository's source files.
    2. Ask the LLM to select the files most relevant to the issue.
    3. Read those files safely.
    4. Return their contents as `context`.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.config import get_llm, get_repo_path
from src.state import AgentState
from src.tools.filesystem import list_source_files, read_file

# Cap on how many files the Reader may pull in, so context stays focused.
MAX_FILES_SELECTED: int = 5

# Instruction for the file-selection step. Constrained on purpose: a clear role
# and a hard limit make the model's behavior predictable.
SYSTEM_PROMPT: str = (
    "You are a code retrieval assistant. Given a software issue and a list of "
    "files in a repository, select ONLY the files most relevant to understanding "
    "and fixing the issue. Prefer source files over configs or docs. Select at "
    f"most {MAX_FILES_SELECTED} files. If unsure, prefer fewer, more relevant files."
)


class FileSelection(BaseModel):
    """The structured shape the LLM must return."""

    files: list[str] = Field(
        description="Relative paths of the files most relevant to the issue."
    )


def reader(state: AgentState) -> AgentState:
    """Select and read the repository files relevant to the issue."""
    repo_path = get_repo_path()
    all_files = list_source_files(repo_path)

    if not all_files:
        return {"context": "No source files found in the repository."}

    # Step 1: ask the LLM which files are relevant. with_structured_output forces
    # the reply to match FileSelection, so we get validated data, not a string.
    llm = get_llm().with_structured_output(FileSelection)
    file_list = "\n".join(all_files)
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Issue:\n{state['issue']}\n\n"
                f"Repository files:\n{file_list}\n\n"
                "Return the relative paths of the files to read."
            )
        ),
    ]
    selection = llm.invoke(messages)

    # Step 2: keep only real files from the tree, dropping any hallucinated paths.
    known = set(all_files)
    chosen = [path for path in selection.files if path in known][:MAX_FILES_SELECTED]

    if not chosen:
        return {"context": "No relevant files were selected for this issue."}

    # Step 3: read the chosen files and format them as context.
    sections: list[str] = []
    for rel_path in chosen:
        contents = read_file(repo_path, rel_path)
        if contents:
            sections.append(f"### {rel_path}\n{contents}")

    context = "\n\n".join(sections) if sections else "Selected files could not be read."
    return {"context": context}
