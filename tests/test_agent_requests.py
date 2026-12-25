"""What an agent asks the user: permissions and questions, one card at a time."""
import asyncio

import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (_AGENT, _OTHER, _run, _shown, _start_turn_in_a, dock,  # noqa: F401
                                           loop)

_CODE = {"code": "print(1)\nprint(2)"}


# ---------------------------------------------------------------- the words

def test_the_words_say_what_a_tool_does():
    from SciQLop.components.agents.chat.tool_words import wants
    assert wants("sciqlop_exec_python") == "run code in your session"
    assert wants("bash") == wants("Bash") == wants("shell") == "run a shell command"
    assert wants("some_unknown_tool") is None


def test_every_tool_that_changes_something_has_words():
    from SciQLop.components.agents.chat.tool_words import wants
    from SciQLop.components.agents.tools import build_sciqlop_tools
    names = [t["name"] for t in build_sciqlop_tools(None) if t["name"].startswith("sciqlop_")]
    assert [n for n in names if wants(n) is None] == []


def test_arguments_read_as_text():
    from SciQLop.components.agents.chat.tool_words import arguments_text
    assert arguments_text(_CODE) == "print(1)\nprint(2)"
    assert arguments_text({"command": "ls -l", "timeout": 5}) == "ls -l\n\ntimeout: 5"
    assert arguments_text({"path": "a.ipynb", "source": "x\ny"}) == "path: a.ipynb\nsource:\n    x\n    y"
    assert arguments_text({"plots": [{"a": 1}]}) == 'plots: [{"a": 1}]'


def test_a_change_to_a_file_reads_as_a_difference():
    from SciQLop.components.agents.chat.tool_words import arguments_text
    text = arguments_text({"file_path": "a.py", "old_string": "x = 1\ny = 2", "new_string": "x = 1\ny = 3"})
    assert "file_path: a.py" in text
    assert "- y = 2\n+ y = 3" in text


# ------------------------------------------------------- waiting, no widgets

def _requests():
    from SciQLop.components.agents.chat.requests import Permission, Requests
    changes = []
    return Requests(lambda: changes.append(1)), Permission, changes


def _with_two(check):
    async def scenario():
        requests, Permission, _changes = _requests()
        asked = [asyncio.ensure_future(requests.ask(owner, Permission(tool, {}, True)))
                 for owner, tool in (("a", "one"), ("b", "two"), ("a", "three"))]
        await asyncio.sleep(0)
        await check(requests, asked)
    asyncio.run(scenario())


def test_requests_wait_in_order_for_their_owner():
    async def check(requests, asked):
        from SciQLop.components.agents.chat.requests import Answer
        assert [r.subject.tool for r in requests.of("a")] == ["one", "three"]
        assert [r.subject.tool for r in requests.others("a")] == ["two"]
        requests.answer(requests.of("a")[0], Answer.ONCE)
        assert await asked[0] is Answer.ONCE
        assert [r.subject.tool for r in requests.of("a")] == ["three"]
        for owner in "ab":
            requests.dismiss(owner)
        await asyncio.gather(*asked)
    _with_two(check)


def test_dismissing_answers_nothing_for_every_request_of_the_owner():
    async def check(requests, asked):
        requests.dismiss("a")
        assert await asked[0] is None and await asked[2] is None
        assert not asked[1].done()
        requests.dismiss("b")
        await asked[1]
        assert requests.waiting() == []
    _with_two(check)


def test_a_request_whose_agent_gives_up_goes_away():
    async def check(requests, asked):
        asked[0].cancel()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert [r.subject.tool for r in requests.of("a")] == ["three"]
        for owner in "ab":
            requests.dismiss(owner)
        await asyncio.gather(*asked[1:])
    _with_two(check)


def test_a_permission_for_the_conversation_covers_the_same_tool_already_waiting():
    async def scenario():
        from SciQLop.components.agents.chat.requests import Answer
        requests, Permission, _changes = _requests()
        asked = [asyncio.ensure_future(requests.ask("a", Permission(tool, {}, ours)))
                 for tool, ours in (("plot", True), ("plot", True), ("run", True), ("plot", False))]
        await asyncio.sleep(0)
        requests.answer(requests.of("a")[0], Answer.CONVERSATION)
        await asyncio.sleep(0)
        assert [r.subject.tool for r in requests.of("a")] == ["run", "plot"]
        requests.dismiss("a")
        await asyncio.gather(*asked)
    asyncio.run(scenario())


# --------------------------------------------------------- the card, the dock

def _ask(dock, loop, session, tool="sciqlop_create_panel", arguments=None, **kwargs):
    asking = asyncio.ensure_future(session.backend.ctx.confirm_cb(tool, arguments or {}, **kwargs))
    _run(loop)
    return asking


def _button(dock, text):
    from PySide6.QtWidgets import QPushButton
    return next((b for b in dock._request_area.findChildren(QPushButton)
                 if b.text() == text and b.isVisibleTo(dock)), None)


def _click(dock, loop, qtbot, text):
    button = _button(dock, text)
    assert button is not None, text
    qtbot.waitUntil(button.isEnabled, timeout=2000)
    button.click()
    _run(loop)


def _card_text(dock):
    from PySide6.QtWidgets import QLabel, QPlainTextEdit
    area = dock._request_area
    return " ".join([*(w.text() for w in area.findChildren(QLabel) if w.isVisibleTo(dock)),
                     *(w.toPlainText() for w in area.findChildren(QPlainTextEdit) if w.isVisibleTo(dock))])


@pytest.mark.parametrize("button, allowed", [("Allow once", True), ("No", False)])
def test_a_permission_is_a_card(dock, loop, qtbot, button, allowed):
    session = _start_turn_in_a(dock, loop)
    asking = _ask(dock, loop, session, "sciqlop_exec_python", _CODE, sciqlop_tool=True)
    assert "wants to run code in your session" in _card_text(dock)
    assert "print(1)\nprint(2)" in _card_text(dock)
    _click(dock, loop, qtbot, button)
    assert asking.result() is allowed
    assert not dock._request_area.isVisibleTo(dock)


def test_a_permission_for_the_conversation_stays_in_it(dock, loop, qtbot):
    session = _start_turn_in_a(dock, loop)
    first = _ask(dock, loop, session, sciqlop_tool=True)
    _click(dock, loop, qtbot, "Allow for this conversation")
    assert first.result() is True
    assert _ask(dock, loop, session, sciqlop_tool=True).result() is True
    other_tool = _ask(dock, loop, session, "sciqlop_remove_plot", sciqlop_tool=True)
    assert not other_tool.done()
    dock._on_session_selected("b")
    _run(loop)
    elsewhere = _ask(dock, loop, _shown(dock), sciqlop_tool=True)
    assert not elsewhere.done()


def test_the_lasting_button_for_python_says_any_code(dock, loop):
    session = _start_turn_in_a(dock, loop)
    _ask(dock, loop, session, "sciqlop_exec_python", _CODE, sciqlop_tool=True)
    assert _button(dock, "Allow any code for this conversation") is not None


def test_a_tool_of_the_agent_can_only_be_allowed_once(dock, loop):
    session = _start_turn_in_a(dock, loop)
    _ask(dock, loop, session, "bash", {"command": "rm x"})
    assert "run a shell command" in _card_text(dock) and "bash" in _card_text(dock)
    assert _button(dock, "Allow for this conversation") is None
    session.conversation.allowed.add("bash")
    assert not _ask(dock, loop, session, "bash", {"command": "rm y"}).done()


def test_a_card_cannot_be_answered_the_moment_it_appears(dock, loop, qtbot):
    """The second click of a double click on "Allow once" must not allow the next request."""
    session = _start_turn_in_a(dock, loop)
    _ask(dock, loop, session, sciqlop_tool=True)
    second = _ask(dock, loop, session, "sciqlop_remove_plot", sciqlop_tool=True)
    _click(dock, loop, qtbot, "Allow once")
    button = _button(dock, "Allow once")
    assert "remove" in _card_text(dock)
    button.click()
    _run(loop)
    assert not second.done()


def test_a_card_leaves_the_keyboard_to_the_input_box(dock, loop):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton
    session = _start_turn_in_a(dock, loop)
    _ask(dock, loop, session, sciqlop_tool=True)
    buttons = dock._request_area.findChildren(QPushButton)
    assert buttons and not any(b.focusPolicy() & Qt.FocusPolicy.ClickFocus for b in buttons)
    assert not any(b.isDefault() or b.autoDefault() for b in buttons)


def test_read_only_refuses_what_waits(dock, loop):
    from SciQLop.components.agents.settings import AgentWriteMode
    session = _start_turn_in_a(dock, loop)
    asking = _ask(dock, loop, session, sciqlop_tool=True)
    previous = dock._writes_combo.currentData()
    try:
        dock._set_writes_combo(AgentWriteMode.NONE)
        _run(loop)
        assert asking.result() is False
    finally:
        dock._set_writes_combo(previous)


def test_another_conversation_that_waits_says_so_and_can_be_shown(dock, loop, qtbot):
    first = _start_turn_in_a(dock, loop)
    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)
    asking = _ask(dock, loop, first, sciqlop_tool=True)
    assert f"{_AGENT} is waiting for you" in _card_text(dock)
    assert _button(dock, "Allow once") is None
    _click(dock, loop, qtbot, "Show")
    assert dock._current == _AGENT and _shown(dock) is first
    _click(dock, loop, qtbot, "Allow once")
    assert asking.result() is True


def test_a_background_conversation_that_waits_can_be_shown(dock, loop, qtbot):
    first = _start_turn_in_a(dock, loop)
    dock._on_session_selected("b")
    _run(loop)
    _ask(dock, loop, first, sciqlop_tool=True)
    _click(dock, loop, qtbot, "Show")
    assert _shown(dock) is first
    assert _button(dock, "Allow once") is not None


def test_a_conversation_that_waits_is_marked_in_the_list(dock, loop):
    first = _start_turn_in_a(dock, loop)
    first.backend.live_id = "a"
    dock._on_session_selected("b")
    _run(loop)
    _ask(dock, loop, first, sciqlop_tool=True)
    tree = dock._session_panel._tree
    names = [tree.topLevelItem(g).child(i).text(0)
             for g in range(tree.topLevelItemCount()) for i in range(tree.topLevelItem(g).childCount())]
    assert any(name.startswith("● ") and "Session A" in name for name in names), names


def test_choices_stay_while_another_conversation_asks(dock, loop):
    from PySide6.QtWidgets import QRadioButton
    first = _start_turn_in_a(dock, loop)
    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)
    shown = _shown(dock)
    questions = [{"question": "Which?", "header": "", "options": [{"label": "A"}, {"label": "B"}]}]
    asyncio.ensure_future(shown.backend.ctx.ask_question_cb(questions))
    _run(loop)
    dock._request_area.findChildren(QRadioButton)[1].setChecked(True)
    _ask(dock, loop, first, sciqlop_tool=True)
    assert dock._request_area.findChildren(QRadioButton)[1].isChecked()


def test_the_agents_text_is_shown_as_text(dock, loop):
    session = _start_turn_in_a(dock, loop)
    _ask(dock, loop, session, "</b>harmless<br><b>", {})
    assert "&lt;/b&gt;harmless&lt;br&gt;" in _card_text(dock)
    assert "gave no detail" in _card_text(dock)


# ------------------------------------------------- the notice in the status bar

@pytest.fixture
def window(dock, qtbot, monkeypatch):
    from PySide6.QtWidgets import QMainWindow
    from SciQLop.components.agents import chat_dock
    main = QMainWindow()
    qtbot.addWidget(main)
    main.statusBar()
    main.show()
    dock._main_window = main
    main._sciqlop_agent_dock = dock
    monkeypatch.setattr(chat_dock, "_reveal_panel", lambda _window: dock.show())
    yield main
    dock.hide()
    dock.setParent(None)


def _notice(window):
    from PySide6.QtWidgets import QPushButton
    return [b.text() for b in window.statusBar().findChildren(QPushButton) if b.isVisible()]


def test_the_status_bar_says_who_waits_while_the_chat_is_hidden(window, dock, loop):
    session = _start_turn_in_a(dock, loop)
    dock.hide()
    _ask(dock, loop, session, sciqlop_tool=True)
    assert _notice(window) == [f"{_AGENT} is waiting for you"]
    dock.show()
    assert _notice(window) == []
    dock.hide()
    assert _notice(window) == [f"{_AGENT} is waiting for you"]
    dock._requests.dismiss(session)
    assert _notice(window) == []


def test_the_notice_opens_the_chat_on_the_conversation_that_waits(window, dock, loop):
    from PySide6.QtWidgets import QPushButton
    first = _start_turn_in_a(dock, loop)
    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)
    dock.hide()
    _ask(dock, loop, first, sciqlop_tool=True)
    window.statusBar().findChild(QPushButton).click()
    _run(loop)
    assert dock.isVisible() and _shown(dock) is first


def test_a_question_that_fits_is_shown_whole(dock, loop, qtbot):
    from PySide6.QtWidgets import QPushButton, QScrollArea
    from SciQLop.components.theming.stylesheet import load_stylesheets
    dock.setStyleSheet(load_stylesheets(dock.palette(), "neutral"))  # it makes the card grow after it is shown
    dock.resize(600, 900)
    dock.show()
    session = _start_turn_in_a(dock, loop)
    _ask(dock, loop, session, sciqlop_tool=True)
    dock._requests.dismiss(session)
    options = [{"label": label, "description": "why it is a good choice " * 6} for label in "ABC"]
    asyncio.ensure_future(session.backend.ctx.ask_question_cb([{"question": "Which?", "options": options}]))
    _run(loop)
    area = dock._request_area.findChild(QScrollArea)
    send = next(b for b in area.findChildren(QPushButton) if b.text() == "Send answers")
    qtbot.waitUntil(lambda: send.mapTo(area, send.rect().bottomLeft()).y() < area.height(), timeout=1000)
    assert area.verticalScrollBar().maximum() == 0


@pytest.mark.parametrize("tool, label", [
    ("sciqlop_exec_python", "Allow any code for this conversation"),
    ("sciqlop_submit_job", "Allow any command for this conversation"),
    ("sciqlop_install_package", "Allow any package for this conversation"),
    ("sciqlop_run_notebook_cell", "Allow any notebook cell for this conversation"),
    ("sciqlop_create_panel", "Allow for this conversation"),
    ("a_plugin_tool", "Allow any use of a_plugin_tool for this conversation")])
def test_a_lasting_permission_says_how_much_it_covers(tool, label):
    from SciQLop.components.agents.chat.request_card import _lasting_label
    assert _lasting_label(tool) == label
