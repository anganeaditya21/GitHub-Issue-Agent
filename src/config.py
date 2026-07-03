"""Central configuration for the whole project.

This module has two jobs:

1. Load and validate environment variables (secrets and settings) in ONE place.
2. Expose `get_llm()`, the single factory that every agent uses to obtain the
   language model. Agents never construct an LLM directly, so switching the
   provider or model later is a change in this file only.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq

# Read the .env file (if present) and load its values into environment
# variables. If the file is missing, this is a no-op and validation below
# will produce a clear error instead.
load_dotenv()

# The default model. Overridable via the LLM_MODEL environment variable so we
# never have to touch code to try a different Groq model.
DEFAULT_MODEL: str = "llama-3.3-70b-versatile"


def _require_env(name: str) -> str:
    """Return a required environment variable, or fail loudly if it is missing.

    We validate at startup rather than deep inside an agent, so a missing key
    is caught immediately with a message that says exactly how to fix it.
    """
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"{name} is not set. Add it to your .env file "
            f"(copy .env.example to .env and fill in the value)."
        )
    return value


def get_llm() -> ChatGroq:
    """Return the configured chat model.

    This is the single source of truth for "which LLM do we use?". Every agent
    calls this function. To change provider or model later, change it here.
    """
    api_key = _require_env("GROQ_API_KEY")
    model = os.getenv("LLM_MODEL") or DEFAULT_MODEL

    return ChatGroq(
        model=model,
        api_key=api_key,
        # temperature=0 makes the model as deterministic as possible, which is
        # what we want for code generation and reproducible behavior.
        temperature=0,
    )


def get_repo_path() -> Path:
    """Return the local repository path the agents operate on.

    Validated to be an existing directory, so a bad path fails immediately
    with a clear message instead of surfacing as a confusing error later.
    """
    raw = _require_env("REPO_PATH")
    path = Path(raw)
    if not path.is_dir():
        raise RuntimeError(
            f"REPO_PATH points to '{raw}', which is not an existing directory. "
            f"Set REPO_PATH in your .env to a valid local repository path."
        )
    return path


def get_github_token() -> str:
    """Return the GitHub personal access token (required)."""
    return _require_env("GITHUB_TOKEN")


def get_github_repo_slug() -> str:
    """Return the target repository as 'owner/name'.

    Accepts either a full URL (https://github.com/owner/name[.git]) or the
    'owner/name' form, and normalizes to 'owner/name'. Being liberal in what we
    accept means the user does not have to reformat their .env value.
    """
    raw = _require_env("GITHUB_REPO")
    slug = (
        raw.replace("https://github.com/", "")
        .replace("http://github.com/", "")
        .removesuffix(".git")
        .strip("/")
    )
    return slug


def is_github_dry_run() -> bool:
    """Whether GitHub writes are simulated instead of performed.

    Defaults to True (safe): outward-facing actions require an explicit opt-in.
    Set GITHUB_DRY_RUN=false in .env to perform real branches, commits, and PRs.
    """
    return os.getenv("GITHUB_DRY_RUN", "true").strip().lower() != "false"
