# GitHub Issue Agent

A multi-agent software engineering system built with **LangGraph**. Given a
software issue, it classifies the issue, retrieves the relevant code (semantic
search), plans a fix, writes the code and tests, **runs the tests to verify the
fix** (retrying on failure), and — only if verification passes — opens a pull
request.

> **Status:** V1 complete; V2 in progress. Added so far in V2: an issue
> **Classifier**, **RAG** retrieval, and a bounded **retry/reflection loop**.
> See [ARCHITECTURE.md](ARCHITECTURE.md) for the design,
> [docs/architecture_diagram.ipynb](docs/architecture_diagram.ipynb) for diagrams,
> and [docs/INTERVIEW.md](docs/INTERVIEW.md) for a talking-point summary.

## Architecture at a glance

```
Issue
  → Classifier  (behavioral vs refactor)
  → Reader      (RAG: retrieve relevant code by meaning)
  → Planner     (reason about the fix)
  → Writer      (implement the fix; reflects on failures on retry)
        ├── behavioral → Test Writer (write tests) → Verifier
        └── refactor   ───────────────────────────→ Verifier
  → Verifier    (run tests on an isolated copy)
        ├── pass                 → PR Opener (open a real pull request) → END
        ├── fail, retries left   → back to Writer (fix and re-verify)
        └── fail, out of retries → END (no PR)
```

All agents share one `AgentState`. The graph's edges are the orchestrator; two
**conditional edges** (after the Writer and after the Verifier) make the real
decisions, and the Verifier→Writer arm forms a bounded **retry loop**.

## Features

- **Classifies** the issue as behavioral or refactor to verify it the right way.
- **RAG retrieval**: finds relevant code by meaning (local embeddings), not file names.
- Produces a step-by-step fix plan, then the actual code change (full-file rewrite).
- Generates pytest tests (behavioral issues) scoped to the issue.
- **Verifies** the patch by running tests in an isolated temp copy — new tests for
  behavioral fixes, existing tests (regression) for refactors.
- **Retry/reflection loop**: on failure, feeds the test output back to the Writer
  to fix and re-verify, up to a hard cap.
- Opens a pull request (branch + commits + LLM-written description) via the GitHub API.
- **Safe by default**: GitHub writes are simulated unless explicitly enabled.
- **Per-agent tracing**: the terminal shows each agent working and its output.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) and Python 3.11+
- A [Groq API key](https://console.groq.com/keys) (free)
- A GitHub repository you own + a Personal Access Token (fine-grained:
  **Contents** and **Pull requests** = read/write)
- A local clone of that repository (its root must match the GitHub repo root)
- Internet on the first run (downloads the local embedding model once, ~130 MB)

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
  one-off — PowerShell: `$env:GITHUB_DRY_RUN="false"; uv run python -m src.main`).

The terminal traces each agent as it runs; the final state ends with `pr_url`
(a real URL when live and verification passed).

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

Seven graph nodes share one `AgentState`. Each reads what it needs and returns
only the field(s) it produces; LangGraph merges the update. The Classifier picks
a verification strategy; the RAG-based Reader retrieves relevant chunks; the
Verifier runs tests in an isolated temp copy; a conditional gate either opens a
PR, loops back to the Writer to retry, or stops. See
[ARCHITECTURE.md](ARCHITECTURE.md) for details.

## Safety

- **Dry-run by default**: no branches/commits/PRs are created unless `GITHUB_DRY_RUN=false`.
- **Isolated verification**: the patch and tests are applied to a throwaway temp
  copy, never your real repo, and pytest runs in a child process with a timeout.
- **Bounded retries**: the Writer retries at most `MAX_ATTEMPTS` (3) times.

## Limitations & remaining V2 roadmap

- **No sandbox**: generated code runs locally (in a temp copy), not in Docker.
- **Naive chunking + in-memory vectors**: RAG re-embeds the repo each run and can
  split functions; production would persist vectors and chunk by AST.
- **Refactor with no existing tests**: pytest reports "no tests" and reads as a
  fail (unhandled edge case).
- Multi-file patches, search/replace edits for large files, atomic commits.
- No rate-limit/retry handling around API/LLM calls.

Deferred features: Code Review agent, human-in-the-loop, Docker sandbox,
LLM-as-a-judge, parallel execution, long-term memory.

## Project structure

```
src/
├─ config.py              # env loading, get_llm(), repo/GitHub settings (fail-fast)
├─ state.py               # AgentState (the shared TypedDict)
├─ graph.py               # the LangGraph orchestrator (nodes, edges, conditional routers, retry cycle)
├─ tracing.py             # traced() wrapper: per-agent terminal output
├─ main.py                # entry point: build initial state, invoke the graph
├─ agents/
│  ├─ classifier.py       # label issue: behavioral vs refactor
│  ├─ reader.py           # retrieve relevant code (RAG, non-LLM)
│  ├─ planner.py          # reason about the fix
│  ├─ writer.py           # implement the fix (full-file; reflection-aware on retry)
│  ├─ test_writer.py      # write pytest tests (behavioral; scoped + idempotent)
│  ├─ verifier.py         # run tests in isolation (non-LLM node)
│  └─ pr_opener.py        # write PR description + create branch/commits/PR
└─ tools/
   ├─ filesystem.py       # list/read repo files (safe)
   ├─ rag.py              # chunk + embed (fastembed) + retrieve top-k
   ├─ github.py           # branch/commit/PR via PyGithub (dry-run aware)
   └─ verification.py     # temp copy + run pytest
```

```
ARCHITECTURE.md             # design + rationale (repo root)
docs/
├─ INTERVIEW.md              # talking points & Q&A
└─ architecture_diagram.ipynb # Mermaid diagrams (+ live graph export)
```
