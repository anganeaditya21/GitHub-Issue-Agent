# GitHub Issue Agent

A multi-agent software engineering system built with **LangGraph**. Given a
software issue, it reads the relevant code, plans a fix, writes the code and
tests, **runs the tests to verify the fix**, and — only if they pass — opens a
pull request.

> **Status:** Version 1 — functionally complete. Built incrementally, one
> milestone at a time. See [ARCHITECTURE.md](ARCHITECTURE.md) for the design
> and [docs/INTERVIEW.md](docs/INTERVIEW.md) for a talking-point summary.

## Architecture at a glance

```
Issue
  → Reader      (retrieve relevant code)
  → Planner     (reason about the fix)
  → Writer      (implement the fix)
  → Test Writer (write tests)
  → Verifier    (run the tests on an isolated copy)
        ├── tests pass → PR Opener (open a real pull request)
        └── tests fail → stop (no PR)
```

All agents communicate through a shared `AgentState`. The graph's edges are the
orchestrator; after the Verifier, a **conditional edge** decides whether to open
a PR.

## Features

- Reads a real local repository and selects the files relevant to an issue.
- Produces a step-by-step fix plan, then the actual code change (full-file rewrite).
- Generates pytest tests for the fix.
- **Verifies** the patch by running the tests in an isolated temp copy.
- Opens a pull request (branch + commits + LLM-written description) via the GitHub API.
- **Safe by default**: GitHub writes are simulated unless explicitly enabled.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) and Python 3.11+
- A [Groq API key](https://console.groq.com/keys) (free)
- A GitHub repository you own + a Personal Access Token (fine-grained:
  **Contents** and **Pull requests** = read/write)
- A local clone of that repository (its root must match the GitHub repo root)

## Setup

```bash
# 1. Install dependencies (uv creates the virtual environment automatically)
uv sync

# 2. Create your .env from the template and fill in the values
cp .env.example .env
#    edit .env: GROQ_API_KEY, REPO_PATH, GITHUB_TOKEN, GITHUB_REPO
```

## Usage

Set the issue you want to fix in `src/main.py` (the `initial_state["issue"]`
string), then run:

```bash
uv run python -m src.main
```

- By default (`GITHUB_DRY_RUN=true`) the run **simulates** all GitHub writes and
  prints what it *would* do — safe for experimenting.
- To open a **real** pull request, set `GITHUB_DRY_RUN=false` (in `.env`, or as a
  one-off: `GITHUB_DRY_RUN=false uv run python -m src.main`).

The final state prints each field, ending with `pr_url` (a real URL when live and
the tests passed).

## Configuration

| Variable         | Required | Description                                               |
| ---------------- | -------- | --------------------------------------------------------- |
| `GROQ_API_KEY`   | Yes      | Groq API key (https://console.groq.com/keys)              |
| `REPO_PATH`      | Yes      | Absolute path to the local clone of the GitHub repo       |
| `GITHUB_TOKEN`   | Yes      | GitHub PAT (Contents + Pull requests: read/write)         |
| `GITHUB_REPO`    | Yes      | Target repo as `owner/name` or a full URL                 |
| `GITHUB_DRY_RUN` | No       | `true` (default) simulates GitHub writes; `false` is live |
| `LLM_MODEL`      | No       | Override the default Groq model                           |

## How it works (short)

Six graph nodes share one `AgentState`. Each agent reads what it needs and
returns only the field(s) it produces; LangGraph merges the update. The Verifier
runs the generated tests in an isolated temp copy of the repo; a conditional edge
opens a PR only if they pass. See [ARCHITECTURE.md](ARCHITECTURE.md) for details.

## Safety

- **Dry-run by default**: no branches/commits/PRs are created unless
  `GITHUB_DRY_RUN=false`.
- **Isolated verification**: the patch and tests are applied to a throwaway temp
  copy, never your real repo, and pytest runs in a child process with a timeout.

## Limitations & V2 roadmap

Deliberately out of scope for V1 (candidates for V2):

- Human-in-the-loop approval, reflection, and **retry-on-failure loops**
- **Docker sandbox** for running untrusted generated code
- **RAG / embeddings** for content-aware code retrieval (V1 selects by file name)
- Multi-file patches, search/replace edits for large files, atomic commits
- A dedicated Code Review agent, LLM-as-a-judge, parallel execution, long-term memory

## Project structure

```
src/
├─ config.py              # env loading, get_llm(), repo/GitHub settings (fail-fast)
├─ state.py               # AgentState (the shared TypedDict)
├─ graph.py               # the LangGraph orchestrator (nodes + edges + conditional gate)
├─ main.py                # entry point: build initial state, invoke the graph
├─ agents/
│  ├─ reader.py           # retrieve relevant code
│  ├─ planner.py          # reason about the fix
│  ├─ writer.py           # implement the fix (full-file rewrite)
│  ├─ test_writer.py      # write pytest tests
│  ├─ verifier.py         # run tests in isolation (non-LLM node)
│  └─ pr_opener.py        # write PR description + create branch/commits/PR
└─ tools/
   ├─ filesystem.py       # list/read repo files (safe)
   ├─ github.py           # branch/commit/PR via PyGithub (dry-run aware)
   └─ verification.py     # temp copy + run pytest
```
