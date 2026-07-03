# Architecture

This document explains **how the system is built and why**. It reflects the
system as actually implemented (LLM provider: Groq; a verification gate; dry-run
by default), not the original plan.

## Philosophy: decompose one hard task into specialized steps

Fixing an issue is one big, hard task. Instead of one giant prompt that tries to
"read, plan, code, and test" at once, we split it into a chain of focused agents:

```
retrieve → reason → implement → write tests → verify → act
 Reader     Planner   Writer     Test Writer  Verifier  PR Opener
```

Each agent does one kind of thinking well. This produces better output and makes
failures diagnosable: if the final code is wrong, you can inspect the plan, the
patch, and the test output separately to see *which* stage went wrong.

## AgentState — the shared clipboard

All agents communicate through a single object, `AgentState` (a `TypedDict` with
`total=False`, so it can start with just the issue and grow as agents run).

| Field          | Written by   | Read by                     | Meaning                                  |
| -------------- | ------------ | --------------------------- | ---------------------------------------- |
| `issue`        | (input)      | Reader, Planner, PR Opener  | The task to solve                        |
| `context`      | Reader       | Planner, Writer, Test Writer| Relevant code fetched from the repo      |
| `plan`         | Planner      | Writer, Test Writer         | Step-by-step fix plan (text)             |
| `patch`        | Writer       | Test Writer, Verifier, PR   | Full new content of the changed file     |
| `patch_path`   | Writer       | Verifier, PR Opener         | Which file `patch` replaces              |
| `tests`        | Test Writer  | Verifier, PR Opener         | Full content of a pytest file            |
| `tests_path`   | Test Writer  | Verifier, PR Opener         | Where the test file goes                 |
| `tests_passed` | Verifier     | router                      | Did the tests pass against the patch?    |
| `test_output`  | Verifier     | (reporting)                 | Captured pytest output                   |
| `pr_url`       | PR Opener    | (output)                    | URL of the opened pull request           |

Each node returns only the field(s) it produces; LangGraph merges the update.
Nodes are pure functions (state in → partial update out), which keeps them
testable and lets the framework own the merging.

## The graph / orchestrator

Built in `graph.py` with `StateGraph(AgentState)`. Nodes are registered with
`add_node(name, fn)`; the flow is declared with edges:

```
START → reader → planner → writer → test_writer → verifier ─┬─(pass)→ pr_opener → END
                                                            └─(fail)──────────────→ END
```

- Most edges are **fixed** (`add_edge`): "after A, always B".
- After the Verifier, a **conditional edge** (`add_conditional_edges`) calls a
  small **router** function that reads `tests_passed` and returns the next node
  name; a mapping translates that to `pr_opener` or `END`. This is the
  orchestrator making a real decision — "which node runs next".
- `compile()` validates the graph at build time (reachability, entry point).

## The agents

### Reader — *retrieve*
Lists the repo's source files (pruning `.git`, binaries; capped), asks the LLM
(with **structured output**) which files are relevant, then reads them safely and
returns their contents as `context`. Deliberately does **not** reason about the
fix — retrieval and reasoning are separate concerns.
Tools: `list_source_files`, `read_file`.

### Planner — *reason*
Pure reasoning node (no tools). Reads `issue` + `context`, returns a numbered fix
`plan` as **plain text** (its consumer is another LLM, so a rigid schema adds no
value). The prompt forbids writing code and unrelated refactoring.

### Writer — *implement*
Reads `plan` + `context`, returns the **complete new content** of one file
(full-file rewrite) plus `patch_path`, via **structured output** (the result is
written to disk later by code). Full-file rewrite is chosen over diffs because
LLMs produce diffs that frequently fail to apply. Validates the chosen path
against real repo files.

### Test Writer — *write tests*
Reads the `patch` (the fixed code) and returns a pytest file + `tests_path`.
Kept separate from the Writer so the tests aren't written by the same "mind" that
just wrote the code. Uses `context` to match the project's existing test style
and imports.

### Verifier — *verify* (non-LLM)
Copies the repo to a temp folder, applies `patch` and `tests`, and runs pytest in
a child process with a timeout. Returns `tests_passed` + `test_output`. This is
what turns "the AI wrote code" into "the code is verified to work".
Tools: `prepare_temp_repo`, `write_file`, `run_pytest`.

### PR Opener — *reason + act*
The fullest agent. First an LLM writes the PR **title + body** (structured
output). Then it uses the GitHub tools to create a unique branch, commit the
patch and tests, and open the pull request, returning `pr_url`. Honors dry-run.
Tools: `create_branch`, `commit_file`, `open_pull_request`.

## Tools vs agents

Tools are **capabilities** (touch the filesystem, GitHub, or run subprocesses);
agents are **decisions**. Keeping them separate means the risky/side-effecting
code lives in small, auditable, reusable modules, and agents stay focused on
logic.

- `tools/filesystem.py` — list/read repo files, with a path-traversal guard and
  size caps.
- `tools/github.py` — PyGithub wrapper (branch/commit/PR). Every mutating call
  honors dry-run (safe by default).
- `tools/verification.py` — temp copy + subprocess pytest with a timeout.

## Key design decisions & trade-offs

| Decision | Why |
| -------- | --- |
| **Single `get_llm()` factory** | Provider is accessed in one place, so swapping Gemini→Groq was a 2-line change. Dependency inversion. |
| **Config validated fail-fast** | Missing keys/paths error at startup with a clear message, not deep in a run. |
| **Dry-run ON by default** | Outward-facing actions require explicit opt-in; you can't accidentally spam PRs. |
| **Structured output only when code consumes the result** | Reader file list, Writer/TestWriter files, PR title/body → code consumes → structured. Plan → an LLM consumes → plain text. |
| **Full-file rewrite (not diffs)** | LLMs are unreliable at exact diffs; full files apply cleanly. Trade-off: token cost / truncation risk on large files. |
| **Retrieve vs reason split** | Reader fetches code; Planner decides. Isolates "bad retrieval" from "bad reasoning". |
| **Verification gate, not a retry loop** | A one-way fail-closed gate keeps V1 simple; `test_output` is captured to enable a retry/reflection loop later. |
| **Commit via GitHub API (no local git)** | Fewer moving parts (no push/credentials). Trade-off: the local clone and remote branch can drift. |

## Known limitations & V2 roadmap

- **No sandbox**: generated code runs locally (in a temp copy), not in Docker.
- **No retry/reflection**: failures stop the run instead of feeding back a fix.
- **Name-based retrieval**: the Reader selects files by path, not content (RAG is V2).
- **Single-file patches**; full-file rewrites; non-atomic multi-commit.
- **No rate-limit/retry handling** around API/LLM calls.

Other deferred features: human-in-the-loop, Code Review agent, LLM-as-a-judge,
parallel execution, long-term memory.
