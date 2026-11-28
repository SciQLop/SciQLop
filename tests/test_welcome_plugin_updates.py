"""The welcome page tells the user when installed store plugins have updates,
and its button opens the store's Updates page."""
import json

import pytest

from .fixtures import *  # noqa: F401, F403


def _pkg(name, *versions):
    return {"name": name, "versions": [{"version": v, "pip": f"{name.lower()}=={v}"} for v in versions]}


def _installed(monkeypatch, versions: dict):
    monkeypatch.setattr("SciQLop.components.appstore.backend._installed_version", versions.get)


def test_only_installed_packages_with_a_newer_version_are_listed(monkeypatch):
    from SciQLop.components.appstore.backend import available_updates
    _installed(monkeypatch, {"alpha": "1.0", "beta": "2.0", "gamma": "1.10"})
    packages = [_pkg("Alpha", "1.0", "1.2"), _pkg("Beta", "2.0"), _pkg("Gamma", "1.9"), _pkg("Delta", "3.0")]

    assert available_updates(packages) == [{"name": "Alpha", "installed": "1.0", "latest": "1.2"}]


def test_an_unparsable_version_is_skipped_rather_than_breaking_the_list(monkeypatch):
    from SciQLop.components.appstore.backend import available_updates
    _installed(monkeypatch, {"alpha": "not-a-version", "beta": "1.0"})
    packages = [_pkg("Alpha", "2.0"), _pkg("Beta", "1.1")]

    assert [u["name"] for u in available_updates(packages)] == ["Beta"]


def test_the_welcome_backend_reports_updates_from_the_store_index(qtbot, monkeypatch):
    from SciQLop.components.welcome.backend import WelcomeBackend
    monkeypatch.setattr("SciQLop.components.welcome.backend.fetch_index",
                        lambda url: [_pkg("Alpha", "1.0", "1.2")])
    monkeypatch.setattr("SciQLop.components.welcome.backend.filter_packages", lambda p: p)
    _installed(monkeypatch, {"alpha": "1.0"})
    backend = WelcomeBackend()

    with qtbot.waitSignal(backend.plugin_updates_ready, timeout=3000) as blocker:
        backend.fetch_plugin_updates()

    assert json.loads(blocker.args[0]) == [{"name": "Alpha", "installed": "1.0", "latest": "1.2"}]


def test_the_welcome_backend_reports_nothing_when_offline(qtbot, monkeypatch):
    from SciQLop.components.welcome.backend import WelcomeBackend

    def offline(url):
        raise OSError("network unreachable")

    monkeypatch.setattr("SciQLop.components.welcome.backend.fetch_index", offline)
    backend = WelcomeBackend()

    with qtbot.waitSignal(backend.plugin_updates_ready, timeout=3000) as blocker:
        backend.fetch_plugin_updates()

    assert json.loads(blocker.args[0]) == []


def test_review_updates_opens_the_store_on_its_updates_page(main_window, monkeypatch):
    shown = []
    main_window.welcome.backend.open_appstore_updates()
    store = main_window._appstore
    assert store is not None
    monkeypatch.setattr(store, "show_page", shown.append)
    main_window.welcome.backend.open_appstore_updates()
    assert shown == ["updates"]



def _fake_dist(venv, name, version):
    site = venv / "lib" / "python3.13" / "site-packages"
    dist_info = site / f"{name.replace('-', '_')}-{version}.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")
    return site


@pytest.fixture
def staged_update(tmp_path, monkeypatch):
    """A launcher workspace running from slot A, with a Store update of
    a-plugin 1.0 -> 2.0 built into slot B, live at the next start."""
    from SciQLop.components.workspaces.backend import venv_slots
    live, staged = tmp_path / ".venv", tmp_path / ".venv-b"
    monkeypatch.syspath_prepend(str(_fake_dist(live, "a-plugin", "1.0")))
    _fake_dist(staged, "a-plugin", "2.0")
    venv_slots.mark_pending(tmp_path, ".venv-b")
    monkeypatch.setenv("SCIQLOP_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setattr("SciQLop.components.appstore.backend.sys.prefix", str(live))
    return tmp_path


def test_the_running_slot_still_has_the_old_version(staged_update):
    from importlib.metadata import version
    assert version("a-plugin") == "1.0"


def test_a_staged_update_is_no_longer_listed_as_available(staged_update):
    from SciQLop.components.appstore.backend import available_updates
    assert available_updates([_pkg("A-plugin", "1.0", "2.0")]) == []


def test_the_store_shows_the_staged_version_as_installed(staged_update):
    from SciQLop.components.appstore.backend import AppStoreBackend
    backend = AppStoreBackend(packages=[_pkg("A-plugin", "1.0", "2.0")])
    assert json.loads(backend.get_installed_versions()) == {"A-plugin": "2.0"}


def test_a_staged_uninstall_shows_the_plugin_as_gone(staged_update):
    import shutil
    from SciQLop.components.appstore.backend import AppStoreBackend
    shutil.rmtree(staged_update / ".venv-b" / "lib")
    (staged_update / ".venv-b").mkdir(exist_ok=True)
    backend = AppStoreBackend(packages=[_pkg("A-plugin", "1.0", "2.0")])
    assert json.loads(backend.get_installed_versions()) == {}
