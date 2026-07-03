"""Verification tools: run generated code + tests in an isolated copy.

Pure capability, no LLM. The point is to actually RUN the AI-generated patch
and tests before we trust them, without ever touching the real repository.

Everything happens in a throwaway temp copy, and pytest runs in a child process
with a timeout — so broken or hanging generated code cannot harm or block us.
A Docker sandbox would be the production-grade isolation (a V2 concern); running
locally in a temp copy is acceptable for V1.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# How long (seconds) we let the generated tests run before giving up.
PYTEST_TIMEOUT: int = 120

_IGNORE = shutil.ignore_patterns(
    ".git", "__pycache__", ".venv", "venv", ".pytest_cache", ".mypy_cache"
)


def prepare_temp_repo(repo_path: Path) -> Path:
    """Copy the repo into a fresh temp folder and return the copy's path."""
    dst = Path(tempfile.mkdtemp(prefix="agent-verify-"))
    shutil.copytree(repo_path, dst, ignore=_IGNORE, dirs_exist_ok=True)
    return dst


def write_file(root: Path, relative_path: str, content: str) -> None:
    """Write `content` to root/relative_path, creating parent folders.

    Guards against path traversal: the resolved target must stay inside `root`.
    """
    root = root.resolve()
    target = (root / relative_path).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Refusing to write outside the sandbox: {relative_path}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def run_pytest(root: Path) -> tuple[bool, str]:
    """Run pytest inside `root`. Return (passed, combined_output).

    Uses the same interpreter as the app (sys.executable) so pytest is available,
    runs in a child process for isolation, and enforces a timeout.
    """
    try:
        result = subprocess.run(
            # --import-mode=importlib lets pytest handle test files that share a
            # basename across different folders (e.g. an existing tests/test_x.py
            # plus a newly written test_x.py) without an "import file mismatch".
            [sys.executable, "-m", "pytest", "-q", "--import-mode=importlib", str(root)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=PYTEST_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return False, f"Tests timed out after {PYTEST_TIMEOUT}s."

    output = (result.stdout or "") + (result.stderr or "")
    # pytest exit code 0 == all tests passed.
    return result.returncode == 0, output
