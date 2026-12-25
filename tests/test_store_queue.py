"""Several changes asked for in the Store run one after another: a second one waits, it does not fail."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from SciQLop.components.appstore.backend import AppStoreBackend

STORE = "SciQLop.components.appstore.backend."


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    live = tmp_path / ".venv"
    live.mkdir()
    monkeypatch.setenv("SCIQLOP_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setattr(STORE + "sys.prefix", str(live))
    return tmp_path


@pytest.fixture
def store(qtbot, workspace, monkeypatch):
    """A store whose updates take a while, under the real workspace lock."""
    from SciQLop.components.workspaces.backend import workspace_setup

    saved, built = {}, []

    def build(_workspace, _manifest=None):
        built.append(dict(saved))
        time.sleep(0.1)
        return "slot", None

    monkeypatch.setattr(workspace_setup, "_build_inactive_slot", build)
    monkeypatch.setattr(workspace_setup.venv_slots, "mark_pending", lambda *_: None)
    monkeypatch.setattr(STORE + "_running_version", lambda dist: None if dist.startswith("new") else "1.0")
    monkeypatch.setattr(STORE + "_save_installed_package", lambda pip, dist: saved.__setitem__(dist, pip))
    monkeypatch.setattr(STORE + "_installed_spec", saved.get)
    monkeypatch.setattr(STORE + "_remove_installed_package", lambda dist: saved.pop(dist, None))
    backend = AppStoreBackend(packages=[
        {"name": name, "versions": [{"version": "2.0", "pip": f"{name.lower()}==2.0"}]}
        for name in ("A", "B", "C", "New")])
    told = []
    backend.change_started.connect(lambda name: told.append(("started", name)))
    for signal in (backend.install_finished, backend.uninstall_finished):
        signal.connect(lambda payload: told.append(("ok" if json.loads(payload)["ok"] else payload,
                                                    json.loads(payload)["name"])))
    return SimpleNamespace(backend=backend, told=told, built=built, saved=saved)


def test_an_update_asked_for_during_another_waits_for_it(store, qtbot):
    store.backend.install_package("A")
    store.backend.install_package("B")
    qtbot.waitUntil(lambda: len(store.told) == 4, timeout=5000)
    assert store.told == [("started", "A"), ("ok", "A"), ("started", "B"), ("ok", "B")]
    assert store.built[-1] == {"a": "a==2.0", "b": "b==2.0"}, "the last build has both"


def test_changes_are_made_in_the_order_they_were_asked_for(store, qtbot):
    store.backend.update_packages(json.dumps(["A", "B"]))
    store.backend.uninstall_package("A")
    store.backend.install_package("C")
    qtbot.waitUntil(lambda: len(store.told) == 8, timeout=5000)
    assert [name for what, name in store.told if what == "started"] == ["A", "B", "A", "C"]
    assert [what for what, _ in store.told if what != "started"] == ["ok"] * 4
    assert store.saved == {"b": "b==2.0", "c": "c==2.0"}


def test_two_stores_share_the_queue(store, qtbot):
    """The offer to install a missing plugin, in an empty panel, has a store of its own."""
    other = AppStoreBackend(packages=store.backend._packages)
    done = []
    other.install_finished.connect(lambda payload: done.append(json.loads(payload)["ok"]))
    store.backend.install_package("A")
    other.install_package("B")
    qtbot.waitUntil(lambda: done == [True], timeout=5000)


def test_the_next_change_waits_until_a_new_plugin_is_loaded(store, qtbot, monkeypatch):
    """Loading it writes the same settings file as the next change."""
    steps = []
    monkeypatch.setattr(STORE + "guarded_install", lambda specs: SimpleNamespace(returncode=0))
    monkeypatch.setattr(STORE + "_try_load_plugin", lambda dist: steps.append("loaded"))
    store.backend.change_started.connect(lambda name: steps.append(name))
    store.backend.install_package("New")
    store.backend.install_package("A")
    qtbot.waitUntil(lambda: ("ok", "A") in store.told, timeout=5000)
    assert steps == ["New", "loaded", "A"]


def test_a_failing_change_does_not_stop_the_queue(qtbot):
    from SciQLop.components.workspaces.backend.environment_queue import run_in_turn
    done = threading.Event()

    def broken():
        raise RuntimeError("broken")
    run_in_turn(broken)
    run_in_turn(done.set)
    assert done.wait(3)


def test_updating_sciqlop_waits_for_a_plugin(store, workspace, qtbot, monkeypatch):
    from SciQLop.components.welcome.backend import WelcomeBackend
    from SciQLop.components.workspaces.backend import launcher_compat, workspace_project, workspace_setup

    monkeypatch.setattr(workspace_project, "fetch_available_versions", lambda: ["9.9.9"])
    monkeypatch.setattr(workspace_project, "validate_core_version", lambda version, available: True)
    monkeypatch.setattr(launcher_compat, "runs_here", lambda version: True)
    (workspace / workspace_setup.MANIFEST_FILENAME).write_text('[workspace]\nname = "w"\n')
    welcome, done = WelcomeBackend(), []
    welcome.core_update_finished.connect(lambda payload: done.append(json.loads(payload)))
    store.backend.install_package("A")
    welcome.apply_core_version(str(workspace), "9.9.9")
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    assert done[0]["ok"], done[0]


def test_a_change_is_let_go_of_once_made():
    """Kept until the next one, it held the last reference to a page's backend, then destroyed on the
    worker thread: Qt spun for ever on what was left of its file watcher."""
    import weakref
    from SciQLop.components.workspaces.backend.environment_queue import run_in_turn

    class Change:
        def __call__(self):
            pass
    change = Change()
    seen = weakref.ref(change)
    run_in_turn(change)
    del change
    end = time.monotonic() + 3
    while seen() is not None and time.monotonic() < end:
        time.sleep(0.01)
    assert seen() is None
