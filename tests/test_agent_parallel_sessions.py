"""Several conversations answer at once: another session, or another agent, can be opened while one works."""
import asyncio

import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_chat_dock_wiring import _FakeBackend
from .test_agent_session_archive_dock import _Entry, loop  # noqa: F401 — fixture

_AGENT = "ParallelAgent"
_OTHER = "OtherParallelAgent"
_SESSIONLESS = "SessionlessParallelAgent"
_BARE = "BareParallelAgent"
_DEAF = "DeafParallelAgent"


class _GatedBackend(_FakeBackend):
    """Answers only once its gate opens; remembers what the dock asked of it."""
    display_name = _AGENT
    supports_sessions = True

    def __init__(self, ctx=None):
        super().__init__(ctx)
        self.ctx = ctx
        self.gate = asyncio.Event()
        self.live_id = None
        self.resumed = []
        self.cancelled = False
        self.closed = False

    def list_sessions(self):
        return [_Entry("a", "Session A", 2.0), _Entry("b", "Session B", 1.0)]

    def current_session_id(self):
        return self.live_id

    def load_session(self, session_id, image_tempdir):
        from SciQLop.components.agents.chat import ChatMessage, TextBlock
        return [ChatMessage(role="user", blocks=[TextBlock(text=f"history of {session_id}")], done=True)]

    async def resume(self, session_id):
        self.resumed.append(session_id)
        self.live_id = session_id

    async def cancel(self):
        self.cancelled = True
        self.gate.set()

    async def aclose(self):
        self.closed = True

    async def ask(self, prompt, image_paths=None):
        from SciQLop.components.agents.chat import TextBlock
        await self.gate.wait()
        yield TextBlock(text=f"answer to {prompt}")


class _BareBackend(_GatedBackend):
    """What Albert and Copilot are today: no `current_session_id`, which is optional."""
    display_name = _BARE
    supports_sessions = False
    current_session_id = property()  # hasattr() is False, as if it were not there


class _DeafBackend(_GatedBackend):
    """An agent that ignores Stop."""
    display_name = _DEAF

    async def cancel(self):
        self.cancelled = True


class _OtherBackend(_GatedBackend):
    display_name = _OTHER


class _SessionlessBackend(_GatedBackend):
    """Like Albert or Copilot: no session list, so an answer moved off screen could never be shown again."""
    display_name = _SESSIONLESS
    supports_sessions = False


@pytest.fixture
def dock(qtbot, sciqlop_resources, monkeypatch, loop):
    from SciQLop.components.agents import model_capabilities
    from SciQLop.components.agents.chat_dock import AgentChatDock
    from SciQLop.components.agents.registry import register_agent_backend, unregister_agent_backend
    from SciQLop.components.agents.settings import AgentChatSettings

    async def _no_network():
        return None

    monkeypatch.setattr(model_capabilities, "ensure_registry_fresh", _no_network)
    saved = AgentChatSettings()
    restore = (dict(saved.effort), saved.tool_verbosity, saved.last_backend)
    register_agent_backend(_GatedBackend)
    register_agent_backend(_OtherBackend)
    register_agent_backend(_SessionlessBackend)
    register_agent_backend(_BareBackend)
    register_agent_backend(_DeafBackend)
    try:
        widget = AgentChatDock(main_window=None)
        qtbot.addWidget(widget)
        widget._backend_combo.setCurrentText(_AGENT)
        _run(loop)
        yield widget
    finally:
        unregister_agent_backend(_AGENT)
        unregister_agent_backend(_OTHER)
        unregister_agent_backend(_SESSIONLESS)
        unregister_agent_backend(_BARE)
        unregister_agent_backend(_DEAF)
        with AgentChatSettings() as cfg:
            cfg.effort, cfg.tool_verbosity, cfg.last_backend = restore


def _run(loop):
    loop.run_until_complete(asyncio.sleep(0.05))


def _shown(dock):
    return dock._sessions[dock._current]


def _send(dock, loop, text):
    dock._input.setPlainText(text)
    dock._on_send()
    _run(loop)


def _texts(session):
    return [b.text for m in session.messages for b in m.blocks if hasattr(b, "text")]


def _start_turn_in_a(dock, loop):
    dock._on_session_selected("a")
    _run(loop)
    first = _shown(dock)
    _send(dock, loop, "question for A")
    return first


def test_opening_another_session_lets_the_running_turn_finish_where_it_started(dock, loop):
    first = _start_turn_in_a(dock, loop)

    dock._on_session_selected("b")
    _run(loop)

    second = _shown(dock)
    assert second is not first
    assert second.backend is not first.backend
    assert second.backend.resumed == ["b"]
    assert first.backend.resumed == ["a"]
    assert "history of b" in _texts(second)

    first.backend.gate.set()
    _run(loop)
    assert "answer to question for A" in _texts(first)
    assert "answer to question for A" not in _texts(second)


def test_a_background_session_is_closed_once_its_answer_lands(dock, loop):
    first = _start_turn_in_a(dock, loop)
    dock._on_session_selected("b")
    _run(loop)
    assert not first.backend.closed

    first.backend.gate.set()
    _run(loop)
    assert first.backend.closed
    assert not _shown(dock).backend.closed


def test_send_and_stop_follow_the_session_on_screen(dock, loop):
    first = _start_turn_in_a(dock, loop)
    assert dock._stop_btn.isVisibleTo(dock)

    dock._on_session_selected("b")
    _run(loop)
    assert dock._send_btn.isVisibleTo(dock)
    assert not dock._stop_btn.isVisibleTo(dock)

    dock._on_stop()
    _run(loop)
    assert not first.backend.cancelled


def test_reopening_a_running_session_shows_it_again(dock, loop):
    first = _start_turn_in_a(dock, loop)
    dock._on_session_selected("b")
    _run(loop)

    dock._on_session_selected("a")
    _run(loop)
    assert _shown(dock) is first
    assert dock._stop_btn.isVisibleTo(dock)


def test_a_running_session_is_marked_in_the_list(dock, loop):
    from PySide6.QtCore import Qt

    _start_turn_in_a(dock, loop)
    dock._on_session_selected("b")
    _run(loop)

    tree = dock._session_panel._tree
    labels = {tree.topLevelItem(g).child(c).data(0, Qt.ItemDataRole.UserRole):
              tree.topLevelItem(g).child(c).text(0)
              for g in range(tree.topLevelItemCount())
              for c in range(tree.topLevelItem(g).childCount())}
    assert labels["a"].startswith("⏳")
    assert not labels["b"].startswith("⏳")


def test_new_session_while_answering_does_not_cancel_the_answer(dock, loop):
    first = _start_turn_in_a(dock, loop)

    dock._on_reset()
    _run(loop)
    assert _shown(dock) is not first
    assert _shown(dock).messages == []

    first.backend.gate.set()
    _run(loop)
    assert not first.backend.cancelled
    assert "answer to question for A" in _texts(first)


def test_another_agent_can_be_used_while_one_answers(dock, loop):
    first = _start_turn_in_a(dock, loop)

    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)
    assert dock._send_btn.isVisibleTo(dock)
    _send(dock, loop, "question for other")
    other = _shown(dock)
    assert other.backend is not first.backend

    dock._on_stop()
    _run(loop)
    assert other.backend.cancelled
    assert not first.backend.cancelled

    first.backend.gate.set()
    _run(loop)
    assert "answer to question for A" in _texts(first)


def test_a_tool_approval_names_the_agent_that_asks(dock, loop, qtbot):
    from PySide6.QtWidgets import QMessageBox

    first = _start_turn_in_a(dock, loop)
    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)

    asking = asyncio.ensure_future(first.backend.ctx.confirm_cb("plot", {}))
    _run(loop)
    boxes = [b for b in dock.findChildren(QMessageBox) if b.isVisible()]
    assert len(boxes) == 1
    assert boxes[0].windowTitle().startswith(_AGENT)
    boxes[0].button(QMessageBox.StandardButton.No).click()
    _run(loop)
    assert asking.result() is False


def test_a_permission_change_reaches_background_answers(dock, loop):
    from SciQLop.components.agents.settings import AgentWriteMode

    first = _start_turn_in_a(dock, loop)
    dock._on_session_selected("b")
    _run(loop)

    previous = dock._writes_combo.currentData()
    try:
        dock._set_writes_combo(AgentWriteMode.NONE)
        assert first.backend.write_mode == AgentWriteMode.NONE
    finally:
        dock._set_writes_combo(previous)


@pytest.mark.parametrize("answer, stopped", [("Yes", True), ("No", False)])
def test_new_session_mid_answer_asks_first_when_the_answer_could_not_be_reopened(
        dock, loop, monkeypatch, answer, stopped):
    from PySide6.QtWidgets import QMessageBox

    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: asked.append(a) or getattr(QMessageBox.StandardButton, answer))
    dock._backend_combo.setCurrentText(_SESSIONLESS)
    _run(loop)
    _send(dock, loop, "question")
    first = _shown(dock)

    dock._on_reset()
    _run(loop)

    assert len(asked) == 1
    assert first.backend.cancelled is stopped
    assert (_shown(dock) is not first) is stopped


def test_an_agent_without_session_ids_answers_without_an_error(dock, loop):
    dock._backend_combo.setCurrentText(_BARE)
    _run(loop)
    _send(dock, loop, "question")
    session = _shown(dock)
    session.backend.gate.set()
    _run(loop)
    assert [m.role for m in session.messages] == ["user", "assistant"]


def test_stop_ends_an_answer_whose_agent_ignores_it(dock, loop, monkeypatch):
    from SciQLop.components.agents import chat_dock

    monkeypatch.setattr(chat_dock, "_STOP_GRACE_S", 0.02)
    dock._backend_combo.setCurrentText(_DEAF)
    _run(loop)
    dock._on_session_selected("a")
    _run(loop)
    _send(dock, loop, "question")
    deaf = _shown(dock).backend

    dock._on_stop()
    _run(loop)
    _run(loop)
    session = _shown(dock)
    assert deaf.cancelled and not session.running
    assert dock._send_btn.isVisibleTo(dock)
    assert _texts(session)[-1] == "(cancelled)"

    # What the deaf agent still says must not land in the next answer: another one takes over the conversation.
    assert session.backend is not deaf and deaf.closed
    assert session.backend.resumed == ["a"]
    _send(dock, loop, "again")
    session.backend.gate.set()
    _run(loop)
    assert _texts(session)[-1] == "answer to again"


def test_a_stopped_answer_says_so(dock, loop):
    _start_turn_in_a(dock, loop)
    dock._on_stop()
    _run(loop)
    assert dock._status_label.text() == "Stopped."


def test_stop_closes_the_permission_question(dock, loop):
    from PySide6.QtWidgets import QMessageBox

    session = _start_turn_in_a(dock, loop)
    asking = asyncio.ensure_future(session.backend.ctx.confirm_cb("plot", {}))
    _run(loop)
    dock._on_stop()
    _run(loop)
    assert asking.done() and asking.result() is False
    assert [b for b in dock.findChildren(QMessageBox) if b.isVisible()] == []


def test_stop_closes_the_agents_question(dock, loop):
    from SciQLop.components.agents.chat.question_card import QuestionCard

    session = _start_turn_in_a(dock, loop)
    questions = [{"question": "Which?", "header": "", "options": [{"label": "A"}, {"label": "B"}]}]
    asking = asyncio.ensure_future(session.backend.ctx.ask_question_cb(questions))
    _run(loop)
    assert dock.findChildren(QuestionCard)
    dock._on_stop()
    _run(loop)
    assert asking.done() and asking.result() == {}


def _attach(dock, tmp_path):
    from PySide6.QtGui import QImage

    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.fill(0)
    dock._input._attach_image(image)


def _open(dock, loop, session_id):
    dock._on_session_selected(session_id)
    _run(loop)


def test_an_unsent_message_stays_with_its_conversation(dock, loop, tmp_path):
    _open(dock, loop, "a")
    dock._input.setPlainText("for A ")
    dock._input.moveCursor(dock._input.textCursor().MoveOperation.End)
    _attach(dock, tmp_path)
    typed = dock._input.payload()
    assert typed.text == "for A" and len(typed.images) == 1

    _open(dock, loop, "b")
    assert not dock._input.payload()
    dock._input.setPlainText("for B")

    _open(dock, loop, "a")
    assert dock._input.payload() == typed
    _open(dock, loop, "b")
    assert dock._input.payload().text == "for B"


def test_an_unsent_message_stays_with_its_agent(dock, loop):
    dock._input.setPlainText("not sent yet")
    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)
    assert not dock._input.payload()
    dock._backend_combo.setCurrentText(_AGENT)
    _run(loop)
    assert dock._input.payload().text == "not sent yet"


def test_a_new_conversation_opened_during_an_answer_starts_empty(dock, loop):
    _send(dock, loop, "question")
    dock._input.setPlainText("next idea")
    dock._on_reset()
    _run(loop)
    assert not dock._input.payload()


def test_a_draft_survives_the_first_answer_that_names_its_conversation(dock, loop):
    _send(dock, loop, "question")
    first = _shown(dock)
    dock._input.setPlainText("follow-up")
    first.backend.live_id = "a"
    first.backend.gate.set()
    _run(loop)
    _open(dock, loop, "b")
    _open(dock, loop, "a")
    assert dock._input.payload().text == "follow-up"


def test_an_image_whose_mark_was_deleted_is_not_sent(dock, loop, tmp_path):
    _attach(dock, tmp_path)
    dock._input.setPlainText("no image after all")
    assert dock._input.payload().images == ()
    assert dock._input.take_payload() == ("no image after all", [])


def test_unsent_text_is_in_the_history_after_a_restart(dock, loop):
    from SciQLop.components.agents.chat.history import PromptHistory

    _open(dock, loop, "a")
    dock._input.setPlainText("left in A")
    _open(dock, loop, "b")
    dock._input.setPlainText("left in B")
    loop.run_until_complete(dock.close_backends())
    assert set(PromptHistory().entries()[:2]) == {"left in A", "left in B"}


def test_a_prepared_conversation_does_not_drop_what_was_typed(dock, loop):
    dock._input.setPlainText("my own words")
    dock.draft_conversation("Report this crash")
    _run(loop)
    assert dock._input.toPlainText() == "Report this crash"
    assert dock._input._history.entries()[0] == "my own words"


def test_a_dock_closed_while_the_models_are_fetched_is_left_alone(dock, loop, monkeypatch):
    import shiboken6
    from SciQLop.components.agents import model_capabilities
    from SciQLop.components.agents.chat_dock import AgentChatDock

    fetched = asyncio.Event()
    monkeypatch.setattr(model_capabilities, "ensure_registry_fresh", fetched.wait)
    closed = AgentChatDock(main_window=None)
    preparing = asyncio.ensure_future(closed._prepare_session(closed._current_backend()), loop=loop)
    _run(loop)
    shiboken6.delete(closed)
    fetched.set()
    _run(loop)
    assert preparing.done() and preparing.exception() is None


@pytest.fixture
def deaf(dock, loop, monkeypatch):
    """An agent that ignores Stop, asked its first question: it has not named the conversation yet."""
    from SciQLop.components.agents import chat_dock

    monkeypatch.setattr(chat_dock, "_STOP_GRACE_S", 0.02)
    dock._backend_combo.setCurrentText(_DEAF)
    _run(loop)
    dock._model_combo.setCurrentText("Smart")
    _send(dock, loop, "question")
    return _shown(dock).backend


def test_an_agent_that_ignores_stop_is_replaced_during_its_first_answer(dock, loop, deaf):
    dock._on_stop()
    _run(loop)
    _run(loop)
    fresh = _shown(dock).backend
    assert deaf.closed and fresh is not deaf
    assert _texts(_shown(dock))[0] == "question"


def test_the_agent_that_takes_over_uses_the_same_model(dock, loop, deaf):
    dock._on_stop()
    _run(loop)
    _run(loop)
    assert _shown(dock).backend.model == "smart"
    assert dock._model_combo.currentText() == "Smart"


def test_an_agent_that_ignores_stop_is_replaced_off_screen_too(dock, loop, deaf):
    dock._on_stop()
    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)
    _run(loop)
    assert dock._current == _OTHER
    dock._backend_combo.setCurrentText(_DEAF)
    _run(loop)
    assert deaf.closed and _shown(dock).backend is not deaf


def test_stop_leaves_no_question_open_when_the_agent_asks_twice(dock, loop, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    async def two_tools(self, prompt, image_paths=None):
        await self.ctx.confirm_cb("plot", {})
        await self.ctx.confirm_cb("remove", {})
        yield None

    async def cancels_its_task(self):
        await asyncio.sleep(0.01)
        _shown(dock).turn.cancel()

    monkeypatch.setattr(_GatedBackend, "ask", two_tools)
    monkeypatch.setattr(_GatedBackend, "cancel", cancels_its_task)
    session = _start_turn_in_a(dock, loop)
    dock._on_stop()
    _run(loop)
    assert not session.running
    assert [b for b in dock.findChildren(QMessageBox) if b.isVisible()] == []
