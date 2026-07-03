"""GitHub integration tools.

A thin layer over PyGithub that knows how to create a branch, commit a file,
and open a pull request. This is pure integration: no LLM, no agent logic. It
is the one place that touches the GitHub API and the access token.

Safety: every *mutating* function honors dry-run mode (on by default). In
dry-run, the function prints what it would do and makes no API changes, so the
whole pipeline can be tested with zero side effects.
"""

from __future__ import annotations

from github import Github
from github.Repository import Repository

from src.config import (
    get_github_repo_slug,
    get_github_token,
    is_github_dry_run,
)


def get_repo() -> Repository:
    """Return an authenticated handle to the target repository."""
    client = Github(get_github_token())
    return client.get_repo(get_github_repo_slug())


def get_default_branch() -> str:
    """Return the repository's default branch name (e.g. 'main')."""
    return get_repo().default_branch


def create_branch(new_branch: str, base: str | None = None) -> None:
    """Create `new_branch` off `base` (defaults to the repo's default branch)."""
    if is_github_dry_run():
        print(f"[dry-run] would create branch '{new_branch}' from '{base or 'default'}'")
        return

    repo = get_repo()
    base_branch = base or repo.default_branch
    base_sha = repo.get_branch(base_branch).commit.sha
    repo.create_git_ref(ref=f"refs/heads/{new_branch}", sha=base_sha)


def commit_file(branch: str, path: str, content: str, message: str) -> None:
    """Create or update `path` on `branch` with `content`.

    Checks whether the file already exists on the branch: if so it updates it
    (which requires the existing file's blob SHA); otherwise it creates it.
    """
    if is_github_dry_run():
        print(f"[dry-run] would commit '{path}' on '{branch}' ({len(content)} chars): {message}")
        return

    repo = get_repo()
    try:
        existing = repo.get_contents(path, ref=branch)
        repo.update_file(path, message, content, existing.sha, branch=branch)
    except Exception:
        # File does not exist on this branch yet — create it.
        repo.create_file(path, message, content, branch=branch)


def open_pull_request(
    head: str,
    title: str,
    body: str,
    base: str | None = None,
) -> str:
    """Open a PR from `head` into `base` and return its URL."""
    if is_github_dry_run():
        print(f"[dry-run] would open PR '{title}' from '{head}' into '{base or 'default'}'")
        return "https://github.com/dry-run/pull/0"

    repo = get_repo()
    base_branch = base or repo.default_branch
    pull = repo.create_pull(title=title, body=body, head=head, base=base_branch)
    return pull.html_url
