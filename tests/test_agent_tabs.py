"""One tab per open conversation, whichever agent it is with."""
import asyncio

import pytest
from PySide6.QtWidgets import QMessageBox

from SciQLop.components.agents import chat_dock
from SciQLop.components.agents.settings import AgentWriteMode

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _AGENT, _OTHER, _SESSIONLESS, _GatedBackend, _open, _run, _send, _shown, _start_turn_in_a, _texts, dock, loop)


def _tabs(dock):
    return [(t.title, t.agent, t.state.value) for t in dock._tabs.tabs]


def _pick(dock, loop, title):
    dock._tabs.setCurrentIndex([t.title for t in dock._tabs.tabs].index(title))
    _run(loop)


def _close(dock, loop, title):
    dock._tabs.close_requested.emit([t.title for t in dock._tabs.tabs].index(title))
    _run(loop)


def _asked(monkeypatch, answer):
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or getattr(
        QMessageBox.StandardButton, answer))
    return asked


@pytest.fixture
def two(dock, loop):
    """A conversation with each of two agents, both answering; the second one is on screen."""
    _send(dock, loop, "first question")
    first = _shown(dock)
    first.backend.live_id = "one"
    dock._new_conversation(_OTHER)
    _run(loop)
    _send(dock, loop, "second question")
    second = _shown(dock)
    second.backend.live_id = "two"
    return first, second


def test_conversations_with_two_agents_stand_side_by_side(dock, loop, two):
    assert _tabs(dock) == [("first question", _AGENT, "working"), ("second question", _OTHER, "working")]
    assert dock._tabs.currentIndex() == 1 and dock._tabs.isVisibleTo(dock)
    _pick(dock, loop, "first question")
    assert _shown(dock) is two[0] and dock._agents.value == _AGENT
    _pick(dock, loop, "second question")
    assert _shown(dock) is two[1] and dock._agents.value == _OTHER


def test_an_answer_that_lands_off_screen_stays_and_says_so(dock, loop, two):
    first, _second = two
    first.backend.gate.set()
    _run(loop)
    assert _tabs(dock)[0] == ("first question", _AGENT, "new answer")
    assert not first.backend.closed
    _pick(dock, loop, "first question")
    assert _tabs(dock)[0] == ("first question", _AGENT, "idle")
    assert "answer to first question" in _texts(_shown(dock))


def test_a_conversation_that_asks_needs_the_user(dock, loop, two):
    first, _second = two
    asyncio.ensure_future(first.backend.ctx.confirm_cb("plot", {}))
    _run(loop)
    assert _tabs(dock)[0][2] == "needs you"
    dock._requests.dismiss(first)
    assert _tabs(dock)[0][2] == "working"


def test_a_failure_off_screen_needs_the_user(dock, loop, monkeypatch, two):
    async def broken(self, prompt, image_paths=None):
        raise RuntimeError("no network")
        yield

    first, _second = two
    first.conversation.queue.append(chat_dock.Message("next"))
    monkeypatch.setattr(_GatedBackend, "ask", broken)
    first.backend.gate.set()
    _run(loop)
    assert _tabs(dock)[0][2] == "needs you"


def test_a_conversation_nobody_used_has_no_tab_of_its_own(dock, loop):
    assert len(dock._tabs.tabs) == 1 and not dock._tabs.isVisibleTo(dock)
    unused = _shown(dock)
    dock._agents.select(_OTHER)
    _run(loop)
    assert [t.agent for t in dock._tabs.tabs] == [_OTHER]
    dock._new_conversation(_AGENT)
    _run(loop)
    assert _shown(dock) is unused, "an unused one is taken again"


def test_a_message_left_unsent_keeps_the_tab(dock, loop):
    dock._input.setPlainText("not sent yet")
    dock._agents.select(_OTHER)
    _run(loop)
    assert [t.agent for t in dock._tabs.tabs] == [_AGENT, _OTHER]


def test_two_new_conversations_with_an_agent_without_a_list(dock, loop, monkeypatch):
    """Albert and Copilot can't reopen a conversation: its tab is what keeps it."""
    asked = _asked(monkeypatch, "Yes")
    dock._new_conversation(_SESSIONLESS)
    _run(loop)
    _send(dock, loop, "one")
    first = _shown(dock)
    dock._new_conversation(_SESSIONLESS)
    _run(loop)
    assert _shown(dock) is not first and not first.backend.cancelled and asked == []
    first.backend.gate.set()
    _run(loop)
    _pick(dock, loop, "one")
    assert _texts(_shown(dock)) == ["one", "answer to one"]


def test_closing_a_tab_shows_its_neighbour_and_frees_the_agent(dock, loop, monkeypatch, two):
    asked = _asked(monkeypatch, "Yes")
    first, second = two
    second.backend.gate.set()
    _run(loop)
    _close(dock, loop, "second question")
    assert second.backend.closed and asked == []
    assert _shown(dock) is first and _tabs(dock) == [("first question", _AGENT, "working")]


def test_closing_the_last_tab_leaves_a_new_conversation(dock, loop):
    _send(dock, loop, "question")
    left = _shown(dock)
    left.backend.live_id = "one"
    left.backend.gate.set()
    _run(loop)
    _close(dock, loop, "question")
    assert left.backend.closed
    assert _tabs(dock) == [("New conversation", _AGENT, "idle")]


def test_closing_a_tab_off_screen_keeps_the_one_on_screen(dock, loop, monkeypatch, two):
    _asked(monkeypatch, "Yes")
    _close(dock, loop, "first question")
    assert _shown(dock) is two[1] and two[0].backend.closed


@pytest.mark.parametrize("answer, stopped", [("Yes", True), ("No", False)])
def test_closing_a_tab_that_works_asks_first(dock, loop, monkeypatch, two, answer, stopped):
    asked = _asked(monkeypatch, answer)
    first, _second = two
    _close(dock, loop, "first question")
    assert len(asked) == 1 and "still answering" in asked[0]
    assert first.backend.cancelled is stopped and first.running is not stopped
    assert (first in dock._open) is not stopped


@pytest.mark.parametrize("answer, gone", [("Yes", True), ("No", False)])
def test_closing_what_cannot_be_opened_again_asks_first(dock, loop, monkeypatch, answer, gone):
    asked = _asked(monkeypatch, answer)
    dock._new_conversation(_SESSIONLESS)
    _run(loop)
    _send(dock, loop, "one")
    session = _shown(dock)
    session.backend.gate.set()
    _run(loop)
    _close(dock, loop, "one")
    assert len(asked) == 1 and "can't be opened again" in asked[0]
    assert (session not in dock._open) is gone


def test_opening_a_conversation_that_is_open_shows_its_tab(dock, loop):
    first = _start_turn_in_a(dock, loop)
    _open(dock, loop, "b")
    _open(dock, loop, "a")
    assert _shown(dock) is first and len(dock._tabs.tabs) == 2


def test_a_conversation_that_cannot_be_opened_leaves_no_tab(dock, loop, monkeypatch):
    def broken(self, session_id, image_tempdir):
        raise RuntimeError("file is gone")

    first = _start_turn_in_a(dock, loop)
    monkeypatch.setattr(_GatedBackend, "load_session", broken)
    _open(dock, loop, "b")
    assert _shown(dock) is first and len(dock._tabs.tabs) == 1
    assert "file is gone" in dock._status_label.text()


# ------------------------------------------------- programs of idle conversations

def test_a_conversation_only_read_keeps_no_program_running(dock, loop):
    _open(dock, loop, "a")
    read = _shown(dock)
    program = read.backend
    _open(dock, loop, "b")
    assert program.closed and read in dock._open

    _open(dock, loop, "a")
    assert _shown(dock) is read and read.backend is not program
    assert read.backend.resumed == ["a"] and _texts(read) == ["history of a"]
    _shown(dock).backend.gate.set()
    _send(dock, loop, "go on")
    assert _texts(read)[-1] == "answer to go on"


@pytest.fixture
def idle_soon(monkeypatch):
    def after(seconds):
        monkeypatch.setattr(chat_dock, "_SLEEP_AFTER_S", seconds)
    return after


def test_an_idle_conversation_stops_its_program_after_a_while(dock, loop, two, idle_soon):
    first, second = two
    program = first.backend
    program.gate.set()
    _run(loop)
    dock._put_idle_to_sleep()
    _run(loop)
    assert not program.closed, "not at once: the user may come back"

    idle_soon(0)
    dock._put_idle_to_sleep()
    _run(loop)
    assert program.closed and not second.backend.closed
    assert _tabs(dock)[0] == ("first question", _AGENT, "new answer")

    _pick(dock, loop, "first question")
    assert first.backend is not program and first.backend.resumed == ["one"]
    first.backend.gate.set()
    _send(dock, loop, "go on")
    assert _texts(first) == ["first question", "answer to first question", "go on", "answer to go on"]


def test_a_program_that_works_is_never_stopped(dock, loop, two, idle_soon):
    idle_soon(0)
    dock._put_idle_to_sleep()
    _run(loop)
    assert not two[0].backend.closed


def test_a_conversation_that_cannot_be_taken_up_again_keeps_its_program(dock, loop, idle_soon):
    idle_soon(0)
    dock._new_conversation(_SESSIONLESS)
    _run(loop)
    _send(dock, loop, "one")
    session = _shown(dock)
    session.backend.gate.set()
    _run(loop)
    dock._new_conversation(_OTHER)
    _run(loop)
    dock._put_idle_to_sleep()
    _run(loop)
    assert not session.backend.closed


def test_an_agent_that_does_not_come_back_says_so_and_can_be_tried_again(dock, loop, monkeypatch):
    _open(dock, loop, "a")
    _open(dock, loop, "b")

    class _Gone(_GatedBackend):
        def __init__(self, ctx=None):
            raise RuntimeError("the program was removed")

    with monkeypatch.context() as broken:
        broken.setattr(chat_dock, "create_backend", lambda name, ctx: _Gone(ctx))
        _open(dock, loop, "a")
        assert _texts(_shown(dock)) == ["history of a"]
        assert "the program was removed" in dock._notice_label.text()
    dock._notice_button.click()
    _run(loop)
    assert not dock._notice.isVisibleTo(dock) and _shown(dock).backend.resumed == ["a"]


def test_the_choice_of_a_model_lasts_while_the_program_is_stopped(dock, loop, two, idle_soon):
    first, _second = two
    _pick(dock, loop, "first question")
    dock._models.select("smart")
    first.backend.gate.set()
    _run(loop)
    _pick(dock, loop, "second question")
    idle_soon(0)
    dock._put_idle_to_sleep()
    _pick(dock, loop, "first question")
    assert first.backend.model == "smart" and dock._models.label == "Smart"


def _allowed(loop, backend):
    """What the program is told when it asks to use a tool the user already allowed here."""
    return loop.run_until_complete(asyncio.wait_for(
        backend.ctx.confirm_cb("sciqlop_run", {}, sciqlop_tool=True), 1))


def test_a_closed_conversation_allows_nothing_any_more(dock, loop, two, monkeypatch):
    first, _second = two
    first.conversation.allowed.add("sciqlop_run")
    assert _allowed(loop, first.backend)
    _asked(monkeypatch, "Yes")
    _close(dock, loop, "first question")
    first.stopping = False
    assert not _allowed(loop, first.backend)


def test_a_replaced_program_allows_nothing_any_more(dock, loop):
    _send(dock, loop, "a question")
    session = _shown(dock)
    session.conversation.allowed.add("sciqlop_run")
    old = session.backend
    dock._renew_program(session)
    _run(loop)
    assert not _allowed(loop, old) and _allowed(loop, session.backend)
    old.gate.set()


def test_a_program_that_is_let_go_may_not_write_any_more(dock, loop, two, monkeypatch):
    first, _second = two
    modes = []
    first.backend.set_write_mode = modes.append
    _asked(monkeypatch, "Yes")
    _close(dock, loop, "first question")
    assert modes == [AgentWriteMode.NONE]


def test_the_program_of_a_conversation_just_closed_ends_before_sciqlop(dock, loop, two, monkeypatch):
    first, _second = two

    async def deaf():
        pass

    first.backend.cancel = deaf
    monkeypatch.setattr(chat_dock, "_STOP_GRACE_S", 0.3)
    _asked(monkeypatch, "Yes")
    _close(dock, loop, "first question")
    assert not first.backend.closed
    loop.run_until_complete(dock.close_backends())
    assert first.backend.closed


def test_the_title_of_a_conversation_is_text_in_its_tooltip(qtbot):
    from PySide6.QtCore import Qt
    from SciQLop.components.agents.chat.session_tabs import SessionState, SessionTab, SessionTabs
    tabs = SessionTabs()
    qtbot.addWidget(tabs)
    tabs.set_tabs([SessionTab('<img src="file:///x">', "A", SessionState.IDLE)], 0)
    assert "<img" not in tabs.tabToolTip(0) and "&lt;img" in tabs.tabToolTip(0)
    assert Qt.mightBeRichText(tabs.tabToolTip(0))
