"""Messages sent while the agent answers wait their turn."""
import pytest
from PySide6.QtWidgets import QToolButton

from SciQLop.components.agents.chat.conversation import Conversation

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _SESSIONLESS, _GatedBackend, _attach, _open, _run, _send, _shown, _start_turn_in_a, _texts, dock, loop)


def _queued(dock):
    return [m.text for m in _shown(dock).conversation.queue]


def _dialogue(session):
    return [(m.role, "".join(b.text for b in m.blocks if hasattr(b, "text"))) for m in session.messages]


def _break(monkeypatch):
    async def broken(self, prompt, image_paths=None):
        await self.gate.wait()
        raise RuntimeError("no network")
        yield

    monkeypatch.setattr(_GatedBackend, "ask", broken)


def test_messages_sent_during_an_answer_are_answered_in_order(dock, loop):
    session = _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    _send(dock, loop, "third")
    assert _queued(dock) == ["second", "third"]
    assert not dock._input.payload()
    assert dock._queue_view.isVisibleTo(dock)

    session.backend.gate.set()
    _run(loop)
    assert _dialogue(session)[-6:] == [
        ("user", "question for A"), ("assistant", "answer to question for A"),
        ("user", "second"), ("assistant", "answer to second"),
        ("user", "third"), ("assistant", "answer to third")]
    assert _queued(dock) == []
    assert not dock._queue_view.isVisibleTo(dock)
    assert not session.running


def test_an_image_waits_with_its_message(dock, loop, tmp_path):
    session = _start_turn_in_a(dock, loop)
    _attach(dock, tmp_path)
    dock._on_send()
    (waiting,) = session.conversation.queue
    assert waiting.text == "" and len(waiting.images) == 1
    session.backend.gate.set()
    _run(loop)
    assert [b.path for m in session.messages for b in m.blocks if hasattr(b, "path")] == list(waiting.images)


def _press(dock, text, row=0):
    [b for b in dock._queue_view.findChildren(QToolButton) if b.text() == text][row].click()


def test_a_waiting_message_can_be_removed(dock, loop):
    _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    _send(dock, loop, "third")
    _press(dock, "Remove", row=0)
    assert _queued(dock) == ["third"]


def test_editing_a_waiting_message_swaps_it_with_what_is_typed(dock, loop):
    _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    _send(dock, loop, "third")
    _press(dock, "Edit", row=0)
    assert dock._input.payload().text == "second"
    assert _queued(dock) == ["third"]
    _press(dock, "Edit", row=0)
    assert dock._input.payload().text == "third"
    assert _queued(dock) == ["second"]


def test_stop_keeps_the_queue_until_it_is_sent(dock, loop):
    session = _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    _send(dock, loop, "third")
    dock._on_stop()
    _run(loop)
    assert not session.running
    assert _queued(dock) == ["second", "third"]

    _press(dock, "Send now")
    _run(loop)
    assert _queued(dock) == []
    assert _dialogue(session)[-1] == ("assistant", "answer to third")


def test_a_failed_answer_keeps_the_queue(dock, loop, monkeypatch):
    _open(dock, loop, "a")
    _break(monkeypatch)
    _send(dock, loop, "question for A")
    _send(dock, loop, "second")
    _shown(dock).backend.gate.set()
    _run(loop)
    assert _texts(_shown(dock))[-1] == "no network"
    assert _queued(dock) == ["second"]


def test_a_message_sent_while_the_queue_is_on_hold_goes_last_and_starts_it(dock, loop):
    session = _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    dock._on_stop()
    _run(loop)
    _send(dock, loop, "third")
    _run(loop)
    assert [t for r, t in _dialogue(session) if r == "user"][-3:] == ["question for A", "second", "third"]
    assert _queued(dock) == []


def test_an_answer_off_screen_goes_on_with_its_queue(dock, loop):
    first = _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    _open(dock, loop, "b")
    assert not dock._queue_view.isVisibleTo(dock)
    first.backend.gate.set()
    _run(loop)
    assert _dialogue(first)[-1] == ("assistant", "answer to second")


def test_a_failure_off_screen_keeps_the_queue_for_the_next_visit(dock, loop, monkeypatch):
    from PySide6.QtCore import Qt

    _open(dock, loop, "a")
    with monkeypatch.context() as broken:
        _break(broken)
        _send(dock, loop, "question for A")
        _send(dock, loop, "second")
        first = _shown(dock)
        _open(dock, loop, "b")
        first.backend.gate.set()
        _run(loop)

    tree = dock._session_panel._tree
    labels = {tree.topLevelItem(g).child(c).data(0, Qt.ItemDataRole.UserRole): tree.topLevelItem(g).child(c).text(0)
              for g in range(tree.topLevelItemCount()) for c in range(tree.topLevelItem(g).childCount())}
    assert labels["a"].startswith("●") and not labels["b"].startswith("●")

    _open(dock, loop, "a")
    assert _queued(dock) == ["second"]
    assert dock._queue_view.isVisibleTo(dock)


@pytest.mark.parametrize("shown", [True, False])
def test_what_waits_in_a_closed_conversation_that_cannot_be_opened_again_goes_to_the_history(
        dock, loop, monkeypatch, shown):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dock._agents.select(_SESSIONLESS)
    _run(loop)
    _send(dock, loop, "question")
    _send(dock, loop, "waiting")
    typed = f"typed {shown}"  # the history outlives a test
    dock._input.setPlainText(typed)
    left = _shown(dock)
    if not shown:
        dock._new_conversation()
        _run(loop)
        assert not dock._input.payload() and _queued(dock) == []
        assert typed not in dock._input._history.entries()
    dock._on_tab_closed(dock._tabbed.index(left))
    _run(loop)
    assert not dock._input.payload() and _queued(dock) == []
    assert set(dock._input._history.entries()[:2]) == {"waiting", typed}


def test_send_is_offered_during_an_answer_only_with_something_to_send(dock, loop):
    _start_turn_in_a(dock, loop)
    assert not dock._send_btn.isVisibleTo(dock)
    dock._input.setPlainText("next")
    assert dock._send_btn.isVisibleTo(dock)
    assert dock._stop_btn.isVisibleTo(dock)


def test_stop_pressed_as_the_answer_ends_keeps_the_queue(dock, loop):
    session = _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    session.backend.gate.set()
    dock._on_stop()
    _run(loop)
    assert _queued(dock) == ["second"] and not session.running


def test_nothing_more_is_sent_while_sciqlop_quits(dock, loop, monkeypatch):
    async def ends_the_answer(self):
        self.gate.set()

    monkeypatch.setattr(_GatedBackend, "aclose", ends_the_answer)
    session = _start_turn_in_a(dock, loop)
    _send(dock, loop, "second")
    loop.run_until_complete(dock.close_backends())
    _run(loop)
    assert ("user", "second") not in _dialogue(session)


def test_what_is_typed_when_no_agent_is_left_goes_to_the_history(dock, loop):
    dock._show_conversation(Conversation())
    dock._input.setPlainText("typed")
    loop.run_until_complete(dock.close_backends())
    assert dock._input._history.entries()[0] == "typed"


def test_closing_a_tab_stops_an_answer_whose_agent_ignores_it(dock, loop, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from SciQLop.components.agents import chat_dock

    async def deaf(self):
        pass

    monkeypatch.setattr(chat_dock, "_STOP_GRACE_S", 0.02)
    monkeypatch.setattr(_GatedBackend, "cancel", deaf)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dock._agents.select(_SESSIONLESS)
    _run(loop)
    _send(dock, loop, "question")
    _send(dock, loop, "waiting")
    left = _shown(dock)
    dock._on_tab_closed(dock._tabbed.index(left))
    _run(loop)
    _run(loop)
    assert not left.running and left.backend.closed
    assert ("user", "waiting") not in _dialogue(left)
    assert "waiting" in dock._input._history.entries()
