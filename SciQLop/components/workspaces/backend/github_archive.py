"""Install from GitHub without the git program: a commit's zip archive.

uv runs git for a ``git+https://`` requirement, and most Windows machines have
no git. GitHub serves every commit as a zip instead. The URL names the commit,
not a branch: it never changes content, so uv's cache stays right, and the
workspace's pyproject records exactly what it installed.

Standard library only: the thin launcher install imports this.
"""
from __future__ import annotations

import re
import urllib.error
import urllib.request

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


class GitHubUnreachable(RuntimeError):
    pass


def resolve_commit(owner: str, repo: str, ref: str, timeout: float = 15) -> str:
    """The commit sha *ref* (a branch, tag or sha) points to now.

    simplify: the unauthenticated API allows 60 calls an hour per IP; one per
    workspace start is far below it, and callers fall back to their last sha.
    """
    request = urllib.request.Request(f"https://api.github.com/repos/{owner}/{repo}/commits/{ref}",
                                     headers={"Accept": "application/vnd.github.sha"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            sha = answer.read().decode("ascii", "replace").strip()
    except (urllib.error.URLError, OSError) as error:
        raise GitHubUnreachable(f"Cannot ask GitHub which commit {owner}/{repo}@{ref} is: {error}") from error
    if not _SHA_RE.match(sha):
        raise GitHubUnreachable(f"GitHub gave no commit for {owner}/{repo}@{ref}")
    return sha


def archive_url(owner: str, repo: str, sha: str) -> str:
    return f"https://github.com/{owner}/{repo}/archive/{sha}.zip"


def archive_requirement(name: str, owner: str, repo: str, ref: str) -> str:
    """``name @ <zip of the commit ref points to>``."""
    return f"{name} @ {archive_url(owner, repo, resolve_commit(owner, repo, ref))}"
