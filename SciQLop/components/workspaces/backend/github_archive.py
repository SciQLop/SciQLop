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


class GitHubLookupFailed(RuntimeError):
    """GitHub answered, but gave no commit: unknown repo or ref, or a refused request."""


class GitHubUnreachable(GitHubLookupFailed):
    """No answer at all: the machine is offline, or GitHub is out of reach."""


def resolve_commit(owner: str, repo: str, ref: str, timeout: float = 15) -> str:
    """The commit sha *ref* (``HEAD``, a branch, tag or sha) points to now.

    Read from git's own ref advertisement, the one ``git ls-remote`` reads, and
    not from api.github.com: the API allows 60 unauthenticated calls an hour per
    IP, and a whole lab often shares one IP.
    """
    if _SHA_RE.match(ref):
        return ref
    refs = _parse_advertisement(_fetch_advertisement(owner, repo, ref, timeout), f"{owner}/{repo}")
    for name in (ref, f"refs/tags/{ref}^{{}}", f"refs/heads/{ref}", f"refs/tags/{ref}"):
        if name in refs:
            return refs[name]
    raise GitHubLookupFailed(f"GitHub repository {owner}/{repo} has no branch or tag named {ref}.")


def _fetch_advertisement(owner: str, repo: str, ref: str, timeout: float) -> bytes:
    url = f"https://github.com/{owner}/{repo}.git/info/refs?service=git-upload-pack"
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=timeout) as answer:
            return answer.read()
    except urllib.error.HTTPError as error:
        raise _http_failure(owner, repo, error) from error
    except (urllib.error.URLError, OSError) as error:
        raise GitHubUnreachable(
            f"GitHub cannot be reached to look up {owner}/{repo}@{ref} ({error}). "
            "Check the network connection.") from error


def _http_failure(owner: str, repo: str, error: urllib.error.HTTPError) -> GitHubLookupFailed:
    if error.code in (401, 404):
        # GitHub answers 401, not 404, for a repo it will not show: it may be private.
        return GitHubLookupFailed(f"GitHub repository {owner}/{repo} is private or does not exist.")
    return GitHubLookupFailed(
        f"GitHub refused to look up {owner}/{repo} (HTTP {error.code}: {error.reason}). Try again later.")


def _parse_advertisement(data: bytes, repo: str) -> dict[str, str]:
    """``{ref name: sha}`` from a pkt-line ref advertisement.

    https://git-scm.com/docs/http-protocol#_smart_clients
    """
    refs, position = {}, 0
    while position + 4 <= len(data):
        try:
            length = int(data[position:position + 4], 16)
        except ValueError:
            raise GitHubLookupFailed(f"GitHub gave no list of commits for {repo}.") from None
        line, position = data[position + 4:position + length], position + max(length, 4)
        sha, _, name = line.split(b"\0")[0].rstrip(b"\n").decode("utf-8", "replace").partition(" ")
        if _SHA_RE.match(sha):
            refs[name] = sha
    if not refs:
        raise GitHubLookupFailed(f"GitHub gave no list of commits for {repo}.")
    return refs


def archive_url(owner: str, repo: str, sha: str) -> str:
    return f"https://github.com/{owner}/{repo}/archive/{sha}.zip"


def archive_requirement(name: str, owner: str, repo: str, ref: str) -> str:
    """``name @ <zip of the commit ref points to>``."""
    return f"{name} @ {archive_url(owner, repo, resolve_commit(owner, repo, ref))}"
