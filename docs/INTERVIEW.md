# Interview Prep — GitHub Issue Agent

A cheat sheet for presenting this project. Pair it with
[ARCHITECTURE.md](../ARCHITECTURE.md) for the deep detail.

## 60-second pitch

> "I built a multi-agent software engineering system with LangGraph. Given a
> plain-English issue, it reads the relevant code from a repo, plans a fix,
> writes the code and tests, **runs the tests in an isolated sandbox to verify
> the fix**, and — only if they pass — opens a real pull request on GitHub with
> an LLM-written description. It's six agents sharing one state object, wired as
> a graph whose edges act as the orchestrator, including a conditional edge that
> gates the PR on test results."

## The whiteboard diagram

```
Issue
  → Reader      (retrieve relevant code)      ─ structured output, filesystem tools
  → Planner     (reason → plan)               ─ pure reasoning, plain text
  → Writer      (implement → patch)           ─ structured output, full-file rewrite
  → Test Writer (write pytest tests)          ─ structured output
  → Verifier    (run tests on a temp copy)    ─ subprocess pytest, no LLM
        ├── pass → PR Opener (branch+commits+PR)  ─ LLM description + GitHub tools
        └── fail → END (no PR)                    ─ conditional edge / router
```
All nodes share one `AgentState`; each returns only the field it produces.

## Decisions you can defend (say "we chose X because Y")

1. **One `get_llm()` factory** → provider swap (Gemini→Groq) was a 2-line change. *Dependency inversion.*
2. **Structured output only when code consumes the result** → Reader file list & Writer files are structured (Python uses them); the Planner's plan is plain text (an LLM uses it).
3. **Full-file rewrite, not diffs** → LLMs reliably reproduce whole files but botch exact diffs. Trade-off: token cost on big files (search/replace is the V2 upgrade).
4. **Retrieve (Reader) vs reason (Planner) split** → isolates bad retrieval from bad reasoning; each agent is independently debuggable.
5. **Verification gate before the PR** → never ship AI code on faith; run the tests first. Fail-closed: no proof, no PR.
6. **Dry-run ON by default** → outward-facing actions need explicit opt-in; safe by default.

## Concepts demonstrated

- **LangGraph**: `StateGraph`, nodes as functions, fixed edges, `START`/`END`,
  `compile()`, and **conditional edges + a router** (the orchestrator's decision).
- **State design**: a `TypedDict` (`total=False`) shared clipboard; nodes return
  partial updates that LangGraph merges; default overwrite reducer.
- **AI engineering**: structured output (Pydantic + `with_structured_output`),
  prompt design (role + constraints), tool use (filesystem/GitHub), and
  **verification of generated code**.
- **Software engineering**: separation of concerns (tools vs agents), fail-fast
  config, secret hygiene (.env, gitignore), path-traversal guards, process
  isolation + timeouts, safe-by-default design.

## Likely questions + short answers

**Q: What is `AgentState` and why a `TypedDict`?**
A shared object all agents read/write. `TypedDict` matches LangGraph's dict-merge
model with zero runtime overhead; `total=False` lets it start with just the issue
and grow.

**Q: What's a reducer? Why didn't you need a custom one?**
It defines how updates to a field merge. Default is "overwrite". Each field is
written once by one agent, so overwrite is correct; custom reducers (e.g. append)
matter for accumulating fields like a message log — a V2 concern.

**Q: What are conditional edges?**
After a node, a router function reads the state and returns the next node's name;
a mapping turns that into an actual node or `END`. Here it opens a PR only if
`tests_passed`.

**Q: Why structured output in some agents but not others?**
Use it when *code* consumes the result (needs a guaranteed shape); use plain text
when another *LLM* consumes it. Reader/Writer/PR-text use it; the Planner doesn't.

**Q: Why full-file rewrites instead of diffs?**
LLMs generate diffs that frequently fail to apply (line numbers/context). Full
files apply cleanly. Trade-off: cost/truncation risk on large files.

**Q: How do you keep generated code from harming your machine?**
It runs against a throwaway temp copy, in a child process, with a timeout. Full
isolation (Docker) is the V2 upgrade.

**Q: How is the LLM provider swappable?**
Every agent calls `get_llm()`; the provider/model lives only there. Swapping is a
one-file change.

**Q: What happens if the tests fail?**
The conditional edge routes to `END` — no PR is opened. The `test_output` is
captured, which is what a future retry/reflection loop would feed back to the
Writer.

**Q: Biggest limitations?**
No sandbox (local execution), no retry loop, name-based (not content-based)
retrieval, single-file patches, no rate-limit handling.

## What I'd do next (shows senior thinking)

- **Retry/reflection loop**: on test failure, feed `test_output` back to the
  Writer and re-verify (turns the gate into a loop).
- **Docker sandbox** for safe execution of untrusted code.
- **RAG** over the codebase for content-aware retrieval on large repos.
- **Human-in-the-loop** approval before opening the PR.
- **Code Review agent** + LLM-as-a-judge for quality scoring.
