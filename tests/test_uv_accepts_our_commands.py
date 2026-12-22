"""Every uv command SciQLop builds, given to the real uv. uv 0.14 removed an option SciQLop passed everywhere, and the
tests comparing argument strings stayed green: only uv can say what it accepts."""
import subprocess
import sys

import pytest

from SciQLop.components.appstore.backend import _uv_uninstall_cmd
from SciQLop.components.plugins.backend.loader.plugin_desc import ToolSpec
from SciQLop.components.workspaces.backend import lab_assets, tools, uv, workspace_venv
from SciQLop.components.workspaces.backend.live_install import install_cmd
from SciQLop.components.workspaces.backend.workspace_venv import WorkspaceVenv

pytestmark = pytest.mark.skipif(uv.find_uv() is None, reason="uv binary not available")

MISSING = "sciqlop-no-such-package"  # and offline: nothing is ever installed
SYSTEM_CERTS_OPTIONS = {"--system-certs", "--native-tls"}


def assert_accepted(cmd, **kwargs):
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=60, **kwargs)
    assert "unexpected argument" not in done.stderr and "Usage:" not in done.stderr, done.stderr
    assert "deprecated" not in done.stderr, done.stderr
    assert SYSTEM_CERTS_OPTIONS & set(cmd), "a company proxy's certificate would be refused"
    return done


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("UV_OFFLINE", "1")


def test_install(tmp_path):
    overrides = tmp_path / "overrides.txt"
    overrides.write_text("")
    assert_accepted(install_cmd([MISSING], str(overrides), str(overrides)))


def test_uninstall():
    assert_accepted(_uv_uninstall_cmd(MISSING))


def test_tool_install_and_uninstall(tmp_path, monkeypatch):
    argv, env = tools.install_command(ToolSpec(package=MISSING, version=">=1"), tmp_path)
    assert_accepted(argv, env=env)
    assert_accepted(uv.uv_command("tool", "uninstall", MISSING), env=env)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A workspace whose uv commands really run, each checked."""
    ran = []

    def run(cmd, on_output=None, **kwargs):
        ran.append(assert_accepted(cmd, **kwargs))

    monkeypatch.setattr(workspace_venv, "_run_uv", run)
    monkeypatch.setattr(lab_assets, "_run_uv", run)
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "x"\nversion = "0"\nrequires-python = ">={sys.version_info[0]}.{sys.version_info[1]}"\n')
    return tmp_path, ran


def test_create_and_sync_a_workspace(workspace):
    path, ran = workspace
    venv = WorkspaceVenv(path)
    venv.create()
    venv.sync()
    venv.sync(locked=True)
    assert [done.returncode for done in ran] == [0, 0, 0], [done.stderr for done in ran]


def test_jupyterlab_repair(workspace):
    path, ran = workspace
    WorkspaceVenv(path).create()
    lab_assets._reinstall_jupyterlab_js(path / ".venv", "0.0.0", None)
    assert len(ran) == 2


def test_dry_run_check_of_the_welcome_page():
    assert_accepted(uv.uv_command("pip", "install", "--dry-run", "--", MISSING))
