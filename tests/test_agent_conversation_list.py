"""The list of stored conversations: every agent's, read without holding the window."""
import threading
import time

import pytest
from PySide6.QtCore import Qt

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _AGENT, _OTHER, _GatedBackend, _open, _run, _send, _shown, _texts, dock, loop)
from .test_agent_session_archive_dock import _Entry


def _rows(dock):
    tree = dock._session_panel._tree
    return [(tree.topLevelItem(g).child(c).text(0), tree.topLevelItem(g).child(c).text(1))
            for g in range(tree.topLevelItemCount()) for c in range(tree.topLevelItem(g).childCount())]


@pytest.fixture
def each_its_own(monkeypatch):
    stored = {_AGENT: [_Entry("a", "Bow shocks", 2.0)], _OTHER: [_Entry("o", "Magnetopause", 1.0)]}
    monkeypatch.setattr(_GatedBackend, "list_sessions", lambda self: list(stored.get(self.display_name, [])))
    return stored


def test_the_list_has_the_conversations_of_every_agent(each_its_own, dock, loop):
    dock._refresh_lists()
    _run(loop)
    assert _rows(dock) == [("Bow shocks", _AGENT), ("Magnetopause", _OTHER)]


def test_a_conversation_of_another_agent_opens_from_the_list(each_its_own, dock, loop):
    dock._refresh_lists()
    _run(loop)
    dock._session_panel.session_selected.emit("o", _OTHER)
    _run(loop)
    assert dock._current == _OTHER and _texts(_shown(dock)) == ["history of o"]
    assert _shown(dock).backend.resumed == ["o"]


def test_a_name_given_to_a_conversation_of_another_agent_is_kept(each_its_own, dock, loop, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from SciQLop.components.agents.settings import AgentSessionMeta

    dock._refresh_lists()
    _run(loop)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Crossings", True))
    try:
        dock._session_panel.rename_requested.emit("o", _OTHER)
        assert ("Crossings", _OTHER) in _rows(dock)
    finally:
        AgentSessionMeta().forget(_OTHER, "o")


def test_an_agent_that_lists_slowly_does_not_hold_the_window(dock, loop, monkeypatch):
    done = []

    def slow(self):
        time.sleep(0.2)
        done.append(threading.current_thread())
        return []

    monkeypatch.setattr(_GatedBackend, "list_sessions", slow)
    dock._refresh_list(_AGENT)
    dock._refresh_list(_AGENT)
    assert not done
    deadline = time.monotonic() + 20
    while dock._lists._again and time.monotonic() < deadline:
        _run(loop)
    assert threading.main_thread() not in done
    assert len(done) == 2, "once more after what was asked meanwhile, not once per request"


def test_an_agent_that_cannot_start_does_not_hide_the_others(each_its_own, dock, loop, monkeypatch):
    from SciQLop.components.agents import chat_dock

    make = chat_dock.create_backend

    def broken(name, ctx):
        if name == _OTHER:
            raise RuntimeError("not installed")
        return make(name, ctx)

    monkeypatch.setattr(chat_dock, "create_backend", broken)
    for session in [s for s in dock._open if s.agent == _OTHER]:
        dock._drop(session)
    dock._refresh_lists()
    _run(loop)
    assert _rows(dock) == [("Bow shocks", _AGENT)]
    assert dock._current == _AGENT and not dock._notice.isVisibleTo(dock)


def test_a_stored_conversation_has_its_name_before_it_is_loaded(each_its_own, dock, loop, monkeypatch):
    import asyncio

    async def never(self, session_id, replay_dir):
        await asyncio.get_event_loop().create_future()

    dock._refresh_lists()
    _run(loop)
    monkeypatch.setattr(_GatedBackend, "async_load_session", never, raising=False)
    _open(dock, loop, "a")
    assert dock._header.title == "Bow shocks"


def test_the_open_conversation_is_the_one_selected(each_its_own, dock, loop):
    dock._refresh_lists()
    _run(loop)
    _open(dock, loop, "a")
    tree = dock._session_panel._tree
    assert [i.data(0, Qt.ItemDataRole.UserRole) for i in tree.selectedItems()] == ["a"]
