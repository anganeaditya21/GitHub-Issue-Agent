"""Filesystem tools: list and read repository files safely.

These are *capabilities* used by agents (starting with the Reader), not agent
logic. Keeping them here means the risky parts (touching the filesystem, the
path-traversal guard, the size limits) live in one small, auditable place, and
other agents can reuse them later.
"""

from __future__ import annotations

import os
from pathlib import Path

# Directories that never contain relevant source and would only add noise.
IGNORED_DIRS: set[str] = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
}

# Extensions we treat as non-text / binary and skip.
BINARY_EXTENSIONS: set[str] = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz",
    ".tar", ".exe", ".dll", ".so", ".bin", ".pyc", ".woff", ".woff2",
    ".ttf", ".mp4", ".mp3", ".jar",
}

# Upper bound on how many files we list into a prompt (keeps the tree small).
MAX_FILES_LISTED: int = 200

# Upper bound on characters read from a single file (protects the token budget).
MAX_FILE_CHARS: int = 4000


def list_source_files(repo_path: Path) -> list[str]:
    """Return relative paths of text/source files in the repo, filtered and capped.

    Ignored directories are pruned during the walk (so we never descend into
    huge folders like .git or node_modules), binaries are skipped, and the list
    is capped at MAX_FILES_LISTED.
    """
    files: list[str] = []
    for root, dirs, filenames in os.walk(repo_path):
        # Prune ignored directories in-place so os.walk skips descending into
        # them. Sorting gives deterministic output.
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for name in sorted(filenames):
            if len(files) >= MAX_FILES_LISTED:
                return files
            path = Path(root) / name
            if path.suffix.lower() in BINARY_EXTENSIONS:
                continue
            files.append(path.relative_to(repo_path).as_posix())
    return files


def read_file(repo_path: Path, relative_path: str) -> str:
    """Safely read one file inside the repo, truncating if very large.

    Guards against path traversal: the resolved target must stay inside the
    repository root. Returns an empty string if the path is unsafe or unreadable
    (callers treat empty as "skip this file").
    """
    repo_root = repo_path.resolve()
    target = (repo_root / relative_path).resolve()

    # Path-traversal guard: never read outside the repository. We never trust a
    # path that originated from an LLM.
    if not target.is_relative_to(repo_root):
        return ""
    if not target.is_file():
        return ""

    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""

    if len(text) > MAX_FILE_CHARS:
        text = text[:MAX_FILE_CHARS] + "\n... [truncated]"
    return text
