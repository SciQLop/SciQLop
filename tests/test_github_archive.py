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


def _pkt(line: bytes) -> bytes:
    return b"%04x" % (len(line) + 4) + line


TAG_OBJECT = "fedcba9876543210fedcba9876543210fedcba98"
TAGGED_COMMIT = "1111111111111111111111111111111111111111"
ADVERTISEMENT = (_pkt(b"# service=git-upload-pack\n") + b"0000"
                 + _pkt(SHA.encode() + b" HEAD\0multi_ack symref=HEAD:refs/heads/main\n")
                 + _pkt(SHA.encode() + b" refs/heads/main\n")
                 + _pkt(b"2222222222222222222222222222222222222222 refs/heads/dev\n")
                 + _pkt(TAG_OBJECT.encode() + b" refs/tags/v1.0\n")
                 + _pkt(TAGGED_COMMIT.encode() + b" refs/tags/v1.0^{}\n")
                 + b"0000")


@pytest.fixture
def github(monkeypatch):
    asked = []

    def urlopen(request, timeout):
        asked.append(request)
        return _Answer(ADVERTISEMENT)

    monkeypatch.setattr(ga.urllib.request, "urlopen", urlopen)
    return asked


def _http_error(code: int, reason: str):
    def urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, reason, {}, None)
    return urlopen


@pytest.fixture
def offline(monkeypatch):
    def urlopen(request, timeout):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(ga.urllib.request, "urlopen", urlopen)


def test_a_branch_resolves_through_git_refs_not_the_rate_limited_api(github):
    assert ga.resolve_commit("SciQLop", "SciQLop", "main") == SHA
    assert github[0].full_url == "https://github.com/SciQLop/SciQLop.git/info/refs?service=git-upload-pack"


@pytest.mark.parametrize("ref, sha", [("dev", "2" * 40), ("HEAD", SHA), ("v1.0", TAGGED_COMMIT)])
def test_head_branches_and_annotated_tags_resolve_to_commits(github, ref, sha):
    assert ga.resolve_commit("SciQLop", "SciQLop", ref) == sha


def test_a_full_sha_needs_no_lookup(github):
    assert ga.resolve_commit("SciQLop", "SciQLop", TAGGED_COMMIT) == TAGGED_COMMIT
    assert github == []


def test_an_unknown_ref_says_so(github):
    with pytest.raises(ga.GitHubLookupFailed, match="no branch or tag.*nope") as raised:
        ga.resolve_commit("SciQLop", "SciQLop", "nope")
    assert not isinstance(raised.value, ga.GitHubUnreachable)


def test_the_requirement_names_an_immutable_archive_not_git(github):
    assert ga.archive_requirement("sciqlop[all]", "SciQLop", "SciQLop", "main") == (
        f"sciqlop[all] @ https://github.com/SciQLop/SciQLop/archive/{SHA}.zip")


def test_an_unreachable_github_is_a_clear_error(offline):
    with pytest.raises(ga.GitHubUnreachable, match="SciQLop/SciQLop.*main"):
        ga.resolve_commit("SciQLop", "SciQLop", "main")


def test_an_unknown_repository_is_not_reported_as_offline(monkeypatch):
    monkeypatch.setattr(ga.urllib.request, "urlopen", _http_error(401, "Unauthorized"))
    with pytest.raises(ga.GitHubLookupFailed, match="no-such/repo.*private or does not exist") as raised:
        ga.resolve_commit("no-such", "repo", "main")
    assert not isinstance(raised.value, ga.GitHubUnreachable)


@pytest.mark.parametrize("code", [403, 429])
def test_a_refused_lookup_is_not_reported_as_offline(monkeypatch, code):
    monkeypatch.setattr(ga.urllib.request, "urlopen", _http_error(code, "Too Many Requests"))
    with pytest.raises(ga.GitHubLookupFailed, match=f"refused.*{code}.*later") as raised:
        ga.resolve_commit("SciQLop", "SciQLop", "main")
    assert not isinstance(raised.value, ga.GitHubUnreachable)


def test_an_answer_that_is_not_a_ref_advertisement_is_refused(monkeypatch):
    monkeypatch.setattr(ga.urllib.request, "urlopen", lambda request, timeout: _Answer(b"<html>captive portal</html>"))
    with pytest.raises(ga.GitHubLookupFailed):
        ga.resolve_commit("SciQLop", "SciQLop", "main")
