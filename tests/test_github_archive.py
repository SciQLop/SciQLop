"""Installing from GitHub must not need the git program.

uv runs git for a ``git+https://`` requirement, and most Windows machines have
no git: installing SciQLop main or a ``gh:`` package simply failed there.
"""
import urllib.error

import pytest

from SciQLop.components.workspaces.backend import github_archive as ga

SHA = "0123456789abcdef0123456789abcdef01234567"
_REAL_RESOLVE_COMMIT = ga.resolve_commit


@pytest.fixture(autouse=True)
def _real_resolution(monkeypatch):
    """conftest answers every commit lookup with a fixed sha; these tests check the lookup itself."""
    monkeypatch.setattr(ga, "resolve_commit", _REAL_RESOLVE_COMMIT)


class _Answer:
    def __init__(self, body: bytes):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def github(monkeypatch):
    asked = []

    def urlopen(request, timeout):
        asked.append(request)
        return _Answer(SHA.encode() + b"\n")

    monkeypatch.setattr(ga.urllib.request, "urlopen", urlopen)
    return asked


@pytest.fixture
def offline(monkeypatch):
    def urlopen(request, timeout):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(ga.urllib.request, "urlopen", urlopen)


def test_a_ref_resolves_to_its_commit_through_the_api(github):
    assert ga.resolve_commit("SciQLop", "SciQLop", "main") == SHA
    request = github[0]
    assert request.full_url == "https://api.github.com/repos/SciQLop/SciQLop/commits/main"
    assert request.get_header("Accept") == "application/vnd.github.sha"


def test_the_requirement_names_an_immutable_archive_not_git(github):
    assert ga.archive_requirement("sciqlop[all]", "SciQLop", "SciQLop", "main") == (
        f"sciqlop[all] @ https://github.com/SciQLop/SciQLop/archive/{SHA}.zip")


def test_an_unreachable_github_is_a_clear_error(offline):
    with pytest.raises(ga.GitHubUnreachable, match="SciQLop/SciQLop.*main"):
        ga.resolve_commit("SciQLop", "SciQLop", "main")


def test_an_answer_that_is_not_a_sha_is_refused(monkeypatch):
    monkeypatch.setattr(ga.urllib.request, "urlopen", lambda request, timeout: _Answer(b"<html>rate limited</html>"))
    with pytest.raises(ga.GitHubUnreachable):
        ga.resolve_commit("SciQLop", "SciQLop", "main")
