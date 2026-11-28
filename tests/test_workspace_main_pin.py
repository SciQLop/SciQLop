"""Picking "main (development)" for a workspace must install from main.

The picker sent an empty version, and an empty pin falls back to the running
launcher's version: from an installed SciQLop 0.13.0, choosing main quietly
reinstalled 0.13.0. "main" is now an explicit pin; empty keeps meaning "follow
the launcher" so workspaces created before pinning existed do not jump to main.
"""
import tempfile
from pathlib import Path

import pytest

from SciQLop.components.workspaces.backend import workspace_project as wp
from SciQLop.components.workspaces.backend.workspace_manifest import WorkspaceManifest

# conftest answers every GitHub commit lookup with this sha.
MAIN = "sciqlop[all] @ https://github.com/SciQLop/SciQLop/archive/feedfacefeedfacefeedfacefeedfacefeedface.zip"


@pytest.fixture
def released_launcher(monkeypatch):
    monkeypatch.setattr(wp, "running_sciqlop_version", lambda: "0.13.0")


def test_main_pin_installs_main_from_a_released_launcher(released_launcher):
    assert wp.sciqlop_requirement("main") == MAIN


@pytest.fixture(params=["GitHubUnreachable", "GitHubLookupFailed"])
def github_unreachable(monkeypatch, request):
    """Offline, or GitHub refusing the lookup (rate limit): both keep the commit the workspace has."""
    from SciQLop.components.workspaces.backend import github_archive

    def unreachable(owner, repo, ref, timeout=15):
        raise getattr(github_archive, request.param)("no answer")

    monkeypatch.setattr(github_archive, "resolve_commit", unreachable)


@pytest.mark.parametrize("previous", [
    "sciqlop[all] @ https://github.com/SciQLop/SciQLop/archive/0123456789abcdef0123456789abcdef01234567.zip",
    "sciqlop[all] @ git+https://github.com/SciQLop/SciQLop.git@main",
])
def test_offline_main_keeps_the_commit_the_workspace_has(github_unreachable, tmp_path, previous):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(f'[project]\nname = "w"\ndependencies = [\n    "{previous}",\n    "jupyqt",\n]\n')
    wp.generate_pyproject_toml(WorkspaceManifest(name="Dev", sciqlop_version="main"), [], pyproject)
    assert previous in pyproject.read_text()


def test_offline_main_on_a_new_workspace_says_github_is_unreachable(github_unreachable, tmp_path):
    with pytest.raises(RuntimeError, match="GitHub"):
        wp.generate_pyproject_toml(WorkspaceManifest(name="Dev", sciqlop_version="main"), [],
                                   tmp_path / "pyproject.toml")


def test_main_pin_counts_as_a_dev_build_so_uv_refreshes_it():
    assert wp.is_dev_build_version("main") is True


def test_main_is_a_valid_core_version():
    assert wp.validate_core_version("main", ["0.13.0"]) is True


def test_an_unpinned_workspace_still_follows_a_released_launcher(released_launcher):
    assert wp.sciqlop_requirement("") == "sciqlop[all]==0.13.0"


def test_main_pin_survives_a_manifest_round_trip(tmp_path):
    path = tmp_path / "workspace.sciqlop"
    WorkspaceManifest(name="Dev", sciqlop_version="main").save(path)
    assert WorkspaceManifest.load_or_repair(path).sciqlop_version == "main"
