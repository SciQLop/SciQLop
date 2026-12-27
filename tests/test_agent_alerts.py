"""What tells the user about a conversation they are not looking at: the marker on the pane's icon, a notice in
SciQLop's window, one from the desktop."""
import pytest
from PySide6.QtCore import QObject, QPoint, QRect, Qt
from PySide6.QtWidgets import QMainWindow, QPushButton

from SciQLop.components.agents import chat_dock
from SciQLop.components.agents.settings import AgentChatSettings

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _AGENT, _OTHER, _GatedBackend, _run, _send, _shown, dock, loop)


class _Desktop(QObject):
    """Stands for the desktop's own notifications: tests must not raise real ones."""

    def __init__(self):
        super().__init__()
        self.told, self.open = [], None

    def tell(self, title, text, on_open):
        self.told.append((title, text))
        self.open = on_open

    def clear(self):
        self.told.clear()


class _Panes:
    def __init__(self, tab):
        self.tab = tab

    def findDockWidget(self, _title):
        return self

    def sideTabWidget(self):
        return self.tab

    def focusedDockWidget(self):
        return None

    def dockWidgetsMap(self):
        return {}


@pytest.fixture
def window(dock, qtbot, monkeypatch):
    main = QMainWindow()
    qtbot.addWidget(main)
    main.resize(900, 600)
    main.statusBar()
    main.show()
    tab = QPushButton(main)
    tab.setGeometry(0, 0, 40, 40)
    tab.show()
    main.dock_manager = _Panes(tab)
    dock._main_window = main
    main.active = True
    monkeypatch.setattr(chat_dock, "_sciqlop_is_active", lambda: main.active)
    monkeypatch.setattr(chat_dock, "_reveal_panel", lambda _window: dock.show())
    dock._desktop = main.desktop = _Desktop()
    dock.show()
    yield main
    dock.hide()
    dock.setParent(None)
    dock._main_window = None  # leftover docks still hear of agents that come and go


@pytest.fixture
def setting():
    def choose(value):
        with AgentChatSettings() as cfg:
            cfg.notifications = value
    yield choose
    choose("Every answer")


def _card(dock):
    card = dock._alert_card
    return None if card is None or card.isHidden() else (card.title, card.text)


def _marker(dock):
    marker = dock._pane_marker
    return None if marker is None or marker.isHidden() else (marker.state.value, marker.count)


def _answered(dock, loop, session):
    session.backend.gate.set()
    _run(loop)


def _asks(loop, session):
    import asyncio
    asking = asyncio.ensure_future(session.backend.ctx.confirm_cb("run", {}), loop=loop)
    _run(loop)
    return asking


# ------------------------------------------------------- the marker on the icon

def test_the_icon_says_that_an_agent_works_then_has_answered(window, dock, loop):
    assert _marker(dock) is None
    _send(dock, loop, "a question")
    assert _marker(dock) == ("working", 1)
    dock.hide()
    _answered(dock, loop, _shown(dock))
    assert _marker(dock) == ("new answer", 1)
    dock.show()
    assert _marker(dock) is None and dock._tabs.tabs[0].state.value == "idle"


def test_the_icon_counts_the_conversations_that_wait_for_the_user(window, dock, loop):
    _send(dock, loop, "first")
    first = _shown(dock)
    dock._new_conversation(_OTHER)
    _run(loop)
    _send(dock, loop, "second")
    second = _shown(dock)
    _answered(dock, loop, first)
    asking = _asks(loop, second)
    assert _marker(dock) == ("needs you", 1), "who waits comes before a new answer"
    assert "1 conversation" in window.dock_manager.tab.accessibleDescription()
    dock._requests.dismiss(second)
    _run(loop)
    assert _marker(dock) == ("new answer", 1) and not asking.result()


def test_the_marker_lets_the_click_through_and_stays_in_the_corner(window, dock, loop):
    _send(dock, loop, "a question")
    marker, tab = dock._pane_marker, window.dock_manager.tab
    assert marker.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    for side in (40, 60):
        tab.resize(side, side)
        corner = QRect(marker.mapTo(tab, QPoint(0, 0)), marker.size())
        assert tab.rect().contains(corner) and corner.right() == side - 1 and corner.top() == 0


def test_the_marker_follows_the_pane_to_a_new_icon(window, dock, loop):
    """Pinning a side pane and folding it again makes another tab."""
    import shiboken6
    _send(dock, loop, "a question")
    old = window.dock_manager.tab
    window.dock_manager.tab = QPushButton(window)
    window.dock_manager.tab.show()
    shiboken6.delete(old)
    dock._refresh_tabs()
    assert _marker(dock) == ("working", 1) and dock._pane_marker.parent() is window.dock_manager.tab


# --------------------------------------------------- the notice in SciQLop's window

def test_an_answer_that_lands_while_the_chat_is_folded_is_told(window, dock, loop):
    _send(dock, loop, "Find the bow shock")
    dock.hide()
    assert _card(dock) is None
    _answered(dock, loop, _shown(dock))
    assert _card(dock) == (f"{_AGENT} has answered", "Find the bow shock")
    assert window.desktop.told == []
    card = dock._alert_card
    assert window.rect().contains(card.geometry())
    card.open_button.click()
    _run(loop)
    assert dock.isVisible() and _card(dock) is None


def test_the_notice_opens_the_conversation_it_is_about(window, dock, loop):
    _send(dock, loop, "first")
    first = _shown(dock)
    dock._new_conversation(_OTHER)
    _run(loop)
    _answered(dock, loop, first)
    assert _card(dock) == (f"{_AGENT} has answered", "first")
    dock._alert_card.open_button.click()
    _run(loop)
    assert _shown(dock) is first


def test_an_answer_on_screen_is_not_told(window, dock, loop):
    _send(dock, loop, "a question")
    _answered(dock, loop, _shown(dock))
    assert _card(dock) is None and window.desktop.told == []


def test_a_failure_and_a_question_are_told(window, dock, loop, monkeypatch):
    _send(dock, loop, "a question")
    dock.hide()
    _asks(loop, _shown(dock))
    assert _card(dock) == (f"{_AGENT} needs you", "a question")
    dock.show()
    assert _card(dock) is None

    async def fails(self, prompt, image_paths=None):
        raise RuntimeError("no network")
        yield

    monkeypatch.setattr(_GatedBackend, "ask", fails)
    dock._new_conversation(_OTHER)
    _run(loop)
    dock.hide()
    _send(dock, loop, "another")
    assert _card(dock) == (f"{_OTHER} could not answer", "another")


def test_an_open_chat_tells_of_a_question_itself(window, dock, loop):
    _send(dock, loop, "first")
    first = _shown(dock)
    dock._new_conversation(_OTHER)
    _run(loop)
    _asks(loop, first)
    assert _card(dock) is None and dock._request_area.isVisible()


def test_a_stopped_answer_is_not_told(window, dock, loop):
    _send(dock, loop, "a question")
    dock.hide()
    dock._on_stop()
    _run(loop)
    assert _card(dock) is None and _marker(dock) is None


def test_an_answer_followed_by_the_next_message_is_not_told_yet(window, dock, loop):
    _send(dock, loop, "first")
    _send(dock, loop, "second")
    session = _shown(dock)
    dock.hide()

    async def ask(prompt, image_paths=None):
        from SciQLop.components.agents.chat import TextBlock
        await loop.create_future()
        yield TextBlock(text="never")

    gate, session.backend.ask = session.backend.gate, ask
    gate.set()
    _run(loop)
    assert session.running and _card(dock) is None
    dock._on_stop()
    session.turn.cancel()
    _run(loop)


# ------------------------------------------------------------ the desktop's notice

def test_the_desktop_tells_when_sciqlop_is_in_the_background(window, dock, loop):
    _send(dock, loop, "a question")
    window.active = False
    _answered(dock, loop, _shown(dock))
    assert window.desktop.told == [(f"{_AGENT} has answered", "a question")] and _card(dock) is None
    dock.hide()
    window.desktop.open()
    _run(loop)
    assert dock.isVisible()


@pytest.mark.parametrize("choice, told", [
    ("Every answer", ["has answered", "needs you"]), ("Only when an agent needs me", ["needs you"]), ("Never", [])])
def test_the_user_chooses_what_is_told(window, dock, loop, setting, choice, told):
    setting(choice)
    _send(dock, loop, "first")
    window.active = False
    _answered(dock, loop, _shown(dock))
    dock._new_conversation(_OTHER)
    _run(loop)
    _send(dock, loop, "second")
    _asks(loop, _shown(dock))
    assert [title.split(" ", 1)[1] for title, _ in window.desktop.told] == told


def test_a_tool_allowed_for_the_conversation_asks_nothing(window, dock, loop):
    _send(dock, loop, "a question")
    session = _shown(dock)
    session.conversation.allowed.add("run")
    dock.hide()
    assert loop.run_until_complete(session.backend.ctx.confirm_cb("run", {}, sciqlop_tool=True))
    assert _card(dock) is None


# ----------------------------------------------------- how the desktop is reached

def test_a_title_is_text_for_the_desktop_too():
    """Most Linux desktops read the second line as markup."""
    from SciQLop.components.agents.chat.desktop_notice import _body
    assert _body("<b>a & b</b>", ["body", "body-markup"]) == "&lt;b&gt;a &amp; b&lt;/b&gt;"
    assert _body("<b>a & b</b>", ["body"]) == "<b>a & b</b>"


def test_a_desktop_without_notifications_is_no_error(qtbot, monkeypatch):
    from SciQLop.components.agents.chat import desktop_notice

    def none(*_args):
        raise ConnectionError("no session bus")

    monkeypatch.setattr(desktop_notice, "_notify_over_dbus", none)
    desktop_notice._LinuxNotices().tell("title", "text", lambda: None)
    qtbot.wait(50)


def test_a_click_on_the_desktops_notice_opens_the_right_one(qtbot, monkeypatch):
    from SciQLop.components.agents.chat import desktop_notice
    monkeypatch.setattr(desktop_notice, "_notify_over_dbus", lambda title, text, opened: opened(""))
    notices, clicked = desktop_notice._LinuxNotices(), []
    notices.tell("a", "a", lambda: clicked.append("a"))
    notices.tell("b", "b", lambda: clicked.append("b"))
    qtbot.waitUntil(lambda: sorted(clicked) == ["a", "b"])
