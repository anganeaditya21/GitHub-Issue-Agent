# Architecture

This document explains **how the system is built and why**. It reflects the
system as actually implemented, including the V2 additions: an issue
**Classifier**, **RAG** retrieval, a **verification gate**, and a bounded
**retry/reflection loop**. LLM provider is Groq; GitHub writes are dry-run by
default.

> A rendered diagram of the whole system lives in
> [`docs/architecture_diagram.ipynb`](docs/architecture_diagram.ipynb).

## Philosophy: decompose one hard task into specialized steps

Fixing an issue is one big, hard task. Instead of one giant prompt that tries to
"read, plan, code, and test" at once, we split it into a chain of focused agents:

```
classify → retrieve → reason → implement → (write tests) → verify → act
Classifier  Reader     Planner   Writer      Test Writer    Verifier  PR Opener
```

Each agent does one kind of thinking well. This produces better output and makes
failures diagnosable: if the final code is wrong, you can inspect the plan, the
patch, and the test output separately to see *which* stage went wrong.

## AgentState — the shared clipboard

All agents communicate through a single object, `AgentState` (a `TypedDict` with
`total=False`, so it can start with just the issue and grow as agents run).

| Field          | Written by   | Meaning                                          |
| -------------- | ------------ | ------------------------------------------------ |
| `issue`        | (input)      | The task to solve                                |
| `issue_type`   | Classifier   | `behavioral` or `refactor` (decides verification)|
| `context`      | Reader       | Relevant code chunks (retrieved via RAG)         |
| `plan`         | Planner      | Step-by-step fix plan (text)                     |
| `patch`        | Writer       | Full new content of the changed file             |
| `patch_path`   | Writer       | Which file `patch` replaces                      |
| `attempts`     | Writer       | Retry counter (stop condition of the loop)       |
| `tests`        | Test Writer  | Full content of a pytest file (behavioral only)  |
| `tests_path`   | Test Writer  | Where the test file goes                         |
| `tests_passed` | Verifier     | Gate signal — did verification pass?             |
| `test_output`  | Verifier     | Captured pytest output (also fed back on retry)  |
| `pr_url`       | PR Opener    | URL of the opened pull request                   |

Each node returns only the field(s) it produces; LangGraph merges the update.
Nodes are pure functions (state in → partial update out), which keeps them
testable and lets the framework own the merging.

## The graph / orchestrator

Built in `graph.py` with `StateGraph(AgentState)`. There are **two decision
points** (conditional edges) and one **cycle** (the retry loop):

```
START → Classifier → Reader → Planner → Writer ─┬─(behavioral)→ Test Writer → Verifier
                                                └─(refactor)──────────────→ Verifier
Verifier ─┬─(tests pass)──────────────→ PR Opener → END
          ├─(fail & attempts < MAX)───→ Writer        (retry loop)
          └─(fail & attempts == MAX)──→ END           (report, no PR)
```

- Fixed edges (`add_edge`): "after A, always B".
- **`route_after_writer`** (conditional): behavioral issues get freshly written
  tests; refactors skip test-writing and go straight to verification.
- **`route_after_verify`** (conditional, 3-way): pass → open the PR; fail with
  retries left → loop back to the Writer; fail with no retries → stop. The
  "writer" arm is what makes the graph **cyclic**; `MAX_ATTEMPTS` (3) guarantees
  termination.
- `compile()` validates the graph at build time (reachability, entry point).
- Every node is wrapped by `traced(...)` (see `tracing.py`) so the terminal
  shows each agent starting and a preview of its output. Tracing is applied at
  wiring time, keeping the agent files clean.

## The agents

### Classifier — *classify* 
One LLM call (structured output) that labels the issue `behavioral` (a testable
change in what the code does) or `refactor` (no behavior change — rename,
dedupe, cleanup). This decides *how* the fix is verified. Without it, refactors
have no meaningful behavioral test and could never pass the gate.

### Reader — *retrieve* (RAG, non-LLM)
Retrieves the code most relevant to the issue by **semantic search**: it chunks
the repo's files, embeds each chunk and the issue with a local model, and returns
the closest chunks as `context`. No LLM call — retrieval is pure vector math. It
only retrieves; it never reasons about the fix.
Tools: `tools/rag.py` (which reuses `list_source_files`, `read_file`).

### Planner — *reason*
Pure reasoning node (no tools). Reads `issue` + `context`, returns a numbered fix
`plan` as **plain text** (its consumer is another LLM, so a rigid schema adds no
value). The prompt forbids writing code and unrelated refactoring.

### Writer — *implement* (reflection-aware)
Reads `plan` + `context`, returns the **complete new content** of one file
(full-file rewrite) plus `patch_path`, via **structured output**. On a **retry**
(a previous attempt failed) it also sees its previous `patch` and the failing
`test_output`, and is asked to fix it — changing only what's needed. Increments
`attempts`. Full-file rewrite is chosen over diffs because LLMs produce diffs
that frequently fail to apply.

### Test Writer — *write tests* (behavioral only; scoped + idempotent)
Runs only for behavioral issues. Returns a pytest file + `tests_path`, scoped to
the function/behavior the issue is about. **Idempotent**: it generates tests
once and is a no-op on retries, so the tests act as a **stable spec** while the
Writer iterates. Kept separate from the Writer so tests aren't written by the
same "mind" that wrote the code.

### Verifier — *verify* (non-LLM)
Copies the repo to a temp folder, applies the `patch` (and the new `tests` if
present), and runs pytest in a child process with a timeout and
`--import-mode=importlib` (avoids same-basename collisions). For **behavioral**
issues it runs the new tests; for **refactors** (no new tests) it runs the repo's
**existing** tests as a regression check. Returns `tests_passed` + `test_output`.
Tools: `prepare_temp_repo`, `write_file`, `run_pytest`.

### PR Opener — *reason + act*
The fullest agent. First an LLM writes the PR **title + body** (structured
output). Then it uses the GitHub tools to create a unique branch, commit the
patch (and tests, if any), and open the pull request, returning `pr_url`. Honors
dry-run.
Tools: `create_branch`, `commit_file`, `open_pull_request`.

## Tools vs agents

Tools are **capabilities**; agents are **decisions**. Keeping them separate means
the risky/side-effecting code lives in small, auditable, reusable modules.

- `tools/filesystem.py` — list/read repo files, with a path-traversal guard and size caps.
- `tools/rag.py` — chunk files, embed with `fastembed`, retrieve top-k chunks by cosine similarity (in-memory).
- `tools/verification.py` — temp copy + subprocess pytest with a timeout.
- `tools/github.py` — PyGithub wrapper (branch/commit/PR); every mutating call honors dry-run.

## Key design decisions & trade-offs

| Decision | Why |
| -------- | --- |
| **Single `get_llm()` factory** | Provider is accessed in one place, so swapping Gemini→Groq was a 2-line change. Dependency inversion. |
| **Config validated fail-fast** | Missing keys/paths error at startup with a clear message, not deep in a run. |
| **Dry-run ON by default** | Outward-facing actions require explicit opt-in; you can't accidentally spam PRs. |
| **Structured output only when code consumes the result** | Classifier/Reader-era file lists, Writer/TestWriter files, PR title/body → code consumes → structured. Plan → an LLM consumes → plain text. |
| **RAG retrieval (content, not name)** | Scales to large repos where file names don't reveal content. In-memory + naive chunking here for clarity; production uses a persistent vector DB + AST chunking. |
| **Full-file rewrite (not diffs)** | LLMs are unreliable at exact diffs; full files apply cleanly. Trade-off: token cost / truncation risk on large files. |
| **Classify behavioral vs refactor** | Refactors have no behavioral change to assert; verifying them by running the *existing* tests (regression) is the correct check. |
| **Bounded retry/reflection loop** | Feeding `test_output` back lets the Writer self-correct; `MAX_ATTEMPTS` + scoped stable tests keep it terminating and on-topic. |
| **Commit via GitHub API (no local git)** | Fewer moving parts. Trade-off: the local clone and remote branch can drift. |

## Known limitations & remaining V2 roadmap

- **No sandbox**: generated code runs locally (in a temp copy), not in Docker.
- **Naive chunking + in-memory vectors**: RAG re-embeds the whole repo each run and can split functions; a real system persists vectors and chunks by AST.
- **Refactor with no existing tests**: pytest reports "no tests" (exit 5) and reads as a fail — unhandled edge case.
- **Single-file patches**; full-file rewrites; non-atomic multi-commit.
- **No rate-limit/retry handling** around API/LLM calls.

Remaining deferred features: Code Review agent, human-in-the-loop, Docker
sandbox, LLM-as-a-judge, parallel execution, long-term memory.
