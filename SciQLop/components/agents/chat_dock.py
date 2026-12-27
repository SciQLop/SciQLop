"""Generic multi-backend chat dock."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from SciQLop import __version__ as _SCIQLop_VERSION
from SciQLop.components.sciqlop_logging import getLogger
from SciQLop.components.theming import get_icon
from SciQLop.core import memory_watch

from .backend import AgentBackend, BackendContext, SignInNeeded
from .chat import (
    ChatMessage,
    ImageBlock,
    TextBlock,
)
from .chat.messages import append_block
from .chat.web_view import WebTranscriptView
from .chat.queue_view import QueueView
from .chat.references import title_of, with_note, without_note
from .chat.suggestion_menu import SuggestionMenu
from .chat.suggestions import Suggestion, Suggestions, file_suggestion, screen, screen_suggestions
from .chat.request_card import RequestArea
from .chat.requests import Answer, Permission, Questions, Requests
from .chat.conversation import Conversation, Conversations, Message, TurnEnd, unsent_texts
from .chat.choices import Choices
from .chat.composer import MODES, Composer
from .chat.drop_pane import DropPane
from .chat.header import NEW_CONVERSATION, ConversationHeader
from .chat.info_bar import ContextBreakdownPopup
from .chat.notice import Notice
from .chat.popup_placement import place_popup
from .chat.program_updates import ProgramUpdates
from .chat.session_panel import SessionListPanel
from .chat.session_lists import SessionLists
from .chat.sessions_view import DisplaySession, all_groups, all_tags, claimed_ids, display_sessions, grouped_sessions
from .chat.session_tabs import SessionState, SessionTab, SessionTabs
from .chat.pane_marker import marker_on
from .chat.alert_card import AlertCard
from .chat.desktop_notice import desktop_notices
from .chat.side_list import SideList
from .chat.starters import Starter, starters
from .chat.to_notebook import add_code, notebooks
from .chat.tool_words import bare_name
from .chat.usage_refresh import UsageRefresher
from .panel_changes import PanelChanges, recorded
from .tools.notebooks import ApprovedCells, with_cell_code
from .guidance import load_guidance, strip_legacy_alignment
from .registry import AGENT_BACKENDS, AgentBackendEntry, available_backends, create_backend
from .settings import AgentChatSettings, AgentSessionMeta, AgentWriteMode
from .skills import AGENT_SKILLS, sync_skills
from .tools import AGENT_TOOLS, build_sciqlop_tools
from .tools._builder import _kernel_manager
from .tools.notebooks import create_notebook
from .workspace import current_workspace_dir
from SciQLop.components.workspaces.backend.tools import ToolMissing
from SciQLop.components.workspaces.ui.tool_install import offer_tool_install

log = getLogger(__name__)

_NOTEBOOKS_IN_MENU = 8


def is_signed_out(backend) -> bool:
    try:
        return bool(getattr(backend, "signed_out", lambda: False)())
    except Exception as error:  # its program is not installed, and the chat must open to offer the install
        log.debug("%s can't say who is signed in: %r", backend.display_name, error)
        return False


def deletes_sessions(backend) -> bool:
    """A backend deletes sessions when it implements delete_session and, if it can tell, says it can: an ACP
    backend has the method whether or not its agent supports session/delete (opencode 2 does, opencode 1 not)."""
    if getattr(backend, "delete_session", None) is None:
        return False
    can_delete = getattr(backend, "can_delete_sessions", None)
    try:
        return can_delete is None or bool(can_delete())
    except Exception as error:  # an agent that is not installed raises here, and the dock must still load
        log.debug("asking whether sessions can be deleted failed: %r", error)
        return False


def _as_the_user_wrote_them(messages: List[ChatMessage]) -> List[ChatMessage]:
    for message in messages:
        if message.role == "user" and message.blocks and isinstance(message.blocks[0], TextBlock):
            message.blocks[0].text = without_note(strip_legacy_alignment(message.blocks[0].text))
    return messages


@dataclass
class _AgentSession:
    backend: AgentBackend
    messages: List[ChatMessage] = field(default_factory=list)
    resume_id: Optional[str] = None
    version_reminder: Optional[str] = None
    memory_heard: Optional[tuple] = None  # see memory_watch.MemoryWatch.heard
    source: Optional[AgentBackendEntry] = None
    stale: bool = False
    agent: str = ""
    turn: Optional[asyncio.Task] = None
    stopping: bool = False
    model: Optional[str] = None  # the one the user chose
    load: Optional[asyncio.Task] = None  # opening a stored conversation; messages wait for its end
    approved_cells: ApprovedCells = field(default_factory=lambda: ApprovedCells(lambda _tool: False))
    changes: Optional[PanelChanges] = None  # what the answer in progress does to the panels
    conversation: Conversation = field(default_factory=Conversation)
    notice: Optional[Notice] = None  # what the user has to do before this agent can answer
    signing_in: Optional[asyncio.Task] = None
    status: str = ""
    news: Optional[SessionState] = None  # what the last answer left for the user, until they look at it
    asked: bool = False  # its program had something to do since it started
    asleep: bool = False  # its program is stopped
    idle_since: float = 0.0

    @property
    def running(self) -> bool:
        return self.turn is not None and not self.turn.done()

    @property
    def unused(self) -> bool:
        return not self.messages and not self.running and self.load is None and self.resume_id is None


def _memory_reminder(session: _AgentSession) -> str:
    """Once per time memory runs low, the next message says so: an idle agent hears no tool result."""
    watch = memory_watch.WATCH
    if not watch.unheard(session.memory_heard):
        return ""
    session.memory_heard = watch.heard
    return (f"Note from SciQLop: memory is running low. {watch.message} Load no more data until "
            "memory is freed; propose which variables to delete or save to disk, and never delete "
            "one without asking.\n")


def _keep(**settings) -> None:
    with AgentChatSettings() as cfg:
        for name, value in settings.items():
            setattr(cfg, name, value)


def _title(session: _AgentSession) -> str:
    asked = next((block.text for message in session.messages if message.role == "user"
                  for block in message.blocks if isinstance(block, TextBlock)), "")
    return " ".join(asked.split()) or NEW_CONVERSATION


def _finish(answer: ChatMessage, stopped: bool) -> None:
    answer.done = True
    answer.note = "Stopped." if stopped else ""


def _sent_message(asked: ChatMessage) -> Message:
    return Message("\n".join(b.text for b in asked.blocks if isinstance(b, TextBlock)),
                   tuple(b.path for b in asked.blocks if isinstance(b, ImageBlock)), asked.references)


def _error_text(error: Exception) -> str:
    """What happened, without the name of the exception where the text stands on its own ("'x'" doesn't)."""
    text = str(error)
    speaks = not isinstance(error, (LookupError, TypeError, ValueError, AttributeError))
    return text if text and speaks else f"{type(error).__name__}: {text}".removesuffix(": ")


def _version_reminder(backend: AgentBackend, session_id: str) -> Optional[str]:
    started_with = AgentSessionMeta().get_sciqlop_version(backend.display_name, session_id)
    if not started_with or started_with == _SCIQLop_VERSION:
        return None
    return (f"Note: SciQLop was updated from {started_with} to {_SCIQLop_VERSION} since this session started. "
            "API capabilities may have changed; verify the current API with sciqlop_api_reference "
            "before assuming limitations.\n")


NO_ASSISTANT_NOTICE = "No AI assistant is installed yet. The Plugin Store has several."
_STOP_GRACE_S = 3.0  # what an agent gets to end its answer before the dock ends it
_SLEEP_AFTER_S = 600.0  # an agent's program holds hundreds of MB while its conversation is idle
_LOOK_FOR_IDLE_MS = 60_000


class AgentChatDock(QWidget):
    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Agents")
        self.setWindowIcon(get_icon("assistant"))
        self._main_window = main_window
        self._contributions_pending = False
        self._tempdir = Path(tempfile.mkdtemp(prefix="sciqlop_agents_"))
        self._open: List[_AgentSession] = []  # in the order of their tabs
        self._sessions: Dict[str, _AgentSession] = {}  # of the open ones, the last shown of each agent
        self._current: Optional[str] = None
        self._write_mode = AgentChatSettings().write_mode
        self._last_notebook: Optional[str] = None
        self._agents = Choices(parent=self)
        self._models = Choices(parent=self)
        self._efforts = Choices(parent=self)
        self._modes = Choices(MODES, parent=self)
        self._modes.show(self._write_mode)
        self._write_mode = self._modes.value  # the settings file may hold anything: what is shown is what counts
        self._agents.changed.connect(self._use_agent)
        self._models.changed.connect(self._on_model_changed)
        self._efforts.changed.connect(self._on_effort_changed)
        self._modes.changed.connect(self._on_write_mode_changed)
        self._session_filter = ""
        self._conversations = Conversations()
        self._lists = SessionLists(self._spawn, self._in_thread, self._on_listed)
        self._requests = Requests(self._show_requests)
        self._outside_notice: Optional[QPushButton] = None
        self._program_updates = ProgramUpdates(self._spawn, self._refresh_notice, self._on_program_updated)
        self._conversation = Conversation()  # the one the input box belongs to
        self._bg_tasks: set[asyncio.Task] = set()
        self._ending: set[asyncio.Task] = set()  # programs being stopped
        self._pane_marker = None
        self._alert_card: Optional[AlertCard] = None
        self._alerted: Optional[_AgentSession] = None  # whom the card is about
        self._desktop = None
        self._breakdown_popup: Optional[ContextBreakdownPopup] = None
        self._loop = asyncio.get_event_loop()
        self._usage_refresher = UsageRefresher(
            self._current_backend, self._apply_usage_snapshot)

        self._build_ui()
        self.refresh_backends()
        self._sleep_timer = QTimer(self, interval=_LOOK_FOR_IDLE_MS)
        self._sleep_timer.timeout.connect(self._put_idle_to_sleep)
        self._sleep_timer.start()
        AGENT_BACKENDS.signals.added.connect(self._follow_backends)
        AGENT_BACKENDS.signals.removed.connect(self._follow_backends)
        for signal in (AGENT_TOOLS.signals.added, AGENT_TOOLS.signals.removed,
                       AGENT_SKILLS.signals.added, AGENT_SKILLS.signals.removed):
            signal.connect(self._schedule_contributions_refresh)

    def _schedule_contributions_refresh(self, _item) -> None:
        """Plugins load one by one on the main thread: a zero-delay timer coalesces the burst into
        one refresh once they are all loaded."""
        if not shiboken6.isValid(self) or self._contributions_pending:
            return
        self._contributions_pending = True
        QTimer.singleShot(0, self._refresh_contributions)

    def _refresh_contributions(self) -> None:
        """simplify: a session with messages keeps its tools until New conversation; no live
        tools/list_changed notification to a running session. Add it when a backend supports it."""
        if not shiboken6.isValid(self):
            return
        self._contributions_pending = False
        sync_skills(current_workspace_dir())
        for session in self._open:
            session.stale = True
        for session in [s for s in self._open if s.unused and not self._is_current(s)]:
            self._drop(session)
        shown = self._sessions.get(self._current)
        if shown is not None and shown.unused:
            self._new_conversation()

    # --------------------------------------------------- the open conversations

    def _fresh(self, agent: str) -> _AgentSession:
        """A conversation nobody has used yet; there is at most one per agent."""
        for session in [s for s in self._open if s.agent == agent and s.unused]:
            self._open.remove(session)
            if not self._needs_new_backend(session):
                self._open.append(session)  # a new tab comes last
                return session
            self._open.append(session)
            self._drop(session)
        return self._add(agent)

    def _add(self, agent: str) -> _AgentSession:
        session = self._create_session(agent)
        self._open.append(session)
        return session

    def _bring(self, agent: str, find: Callable[[], _AgentSession]) -> None:
        """Show the conversation *find* gives, or why its agent can't start."""
        try:
            session = find()
        except ToolMissing as missing:
            # `missing` is unbound once the except block ends.
            tool, installed = missing.tool, getattr(missing, "installed", None)
            self._show_backend_failure(agent, missing)
            # Declining the offer below leaves this button as the way back to it.
            self._show_notice(f"{agent} needs {tool.package} in this workspace.", "Install…",
                              lambda: self._install_then_retry(agent, tool, installed))
            # Deferred: this also runs while the dock is first built, which must not block on a dialog.
            QTimer.singleShot(0, lambda: self._install_then_retry(agent, tool, installed))
        except Exception as error:
            self._show_backend_failure(agent, error)
        else:
            self._show(session)

    def _show(self, session: _AgentSession) -> None:
        left = self._sessions.get(self._current)
        self._current = session.agent
        self._sessions[session.agent] = session
        self._agents.show(session.agent)
        if AgentChatSettings().last_backend != session.agent:
            _keep(last_backend=session.agent)
        session.news = None
        if session.asleep:
            self._wake(session)
        self._set_enabled()
        self._bind_to_session(session)
        if left is not None and left is not session:
            self._leave(left)

    def _leave(self, session: _AgentSession) -> None:
        """What was only read has no use for a running program."""
        session.idle_since = time.monotonic()
        if not session.asked and self._can_sleep(session):
            self._put_to_sleep(session)

    def _drop(self, session: _AgentSession) -> None:
        """The conversation is not open any more, and its agent's program ends."""
        if self._is_current(session):
            self._current = None
        self._open.remove(session)
        if self._sessions.get(session.agent) is session:
            del self._sessions[session.agent]
            self._sessions.update({s.agent: s for s in self._open if s.agent == session.agent})
        if session.load is not None:
            session.load.cancel()
            session.load = None
            session.conversation.paused = bool(session.conversation.queue)
        if session.signing_in is not None:
            session.signing_in.cancel()
        if session.conversation is not self._conversation:
            self._remember_if_lost(session.conversation)
        self._program_ends(session)

    def _program_ends(self, session: _AgentSession) -> None:
        if session.running:
            turn = session.turn
            if not turn.cancelling():
                self._ask_to_stop(session)
            _forbid_writes(session.backend)
            self._ending.add(ending := self._spawn(self._closed_after(turn, session.backend)))
            ending.add_done_callback(self._ending.discard)
        elif not session.asleep:
            self._close_backend(session.backend)

    async def _closed_after(self, turn: asyncio.Task, backend) -> None:
        await self._ended_when_asked(turn)
        await self._closed(backend)

    def _remember_if_lost(self, conversation: Conversation) -> None:
        if not (self._conversations.reachable(conversation) or any(s.conversation is conversation for s in self._open)):
            self._input.remember(unsent_texts([conversation]))

    def _unsent(self, session: _AgentSession) -> Message:
        conversation = session.conversation
        return self._input.payload() if conversation is self._conversation else conversation.draft

    # -------------------------------------------------------------- the tabs

    def _state(self, session: _AgentSession) -> SessionState:
        conversation = session.conversation
        if session.unused:
            return SessionState.IDLE
        if self._requests.of(session) or session.notice is not None or (conversation.paused and conversation.queue):
            return SessionState.WAITING
        if session.running:
            return SessionState.WORKING
        return session.news or SessionState.IDLE

    def _name(self, session: _AgentSession) -> str:
        session_id = self._live_session_id(session)
        if session_id is not None:
            given = AgentSessionMeta().get(session.agent, session_id).name
            stored = self._lists.entry(session.agent, session_id)
            if given or (stored is not None and not session.messages):
                return given or title_of(stored.label)
        return _title(session)

    def _refresh_tabs(self) -> None:
        self._tabbed = [s for s in self._open if self._is_current(s) or not s.unused or self._unsent(s)]
        self._tabs.set_tabs(
            [SessionTab(self._name(s), s.agent, self._state(s)) for s in self._tabbed],
            next((i for i, s in enumerate(self._tabbed) if self._is_current(s)), -1))
        self._refresh_pane_marker()
        if self._alerted is not None and self._looked_at(self._alerted):
            self._alerted = None
            self._alert_card.hide()

    def _refresh_pane_marker(self) -> None:
        panes = getattr(self._main_window, "dock_manager", None)
        pane = panes.findDockWidget(_DOCK_TITLE) if panes is not None else None
        self._pane_marker = marker_on(pane.sideTabWidget() if pane is not None else None, self._pane_marker)
        if self._pane_marker is not None:
            self._pane_marker.show_states([self._state(s) for s in self._open])

    def _on_tab_picked(self, index: int) -> None:
        if 0 <= index < len(self._tabbed) and not self._is_current(self._tabbed[index]):
            self._show(self._tabbed[index])

    def _on_tab_closed(self, index: int) -> None:
        session = self._tabbed[index]
        if not self._lets_go_of(session):
            return
        others = [s for s in self._tabbed if s is not session]
        shown = self._is_current(session)
        self._drop(session)
        if not shown:
            self._refresh_tabs()
        elif others:
            self._show(others[min(index, len(others) - 1)])
        else:
            self._bring(session.agent, lambda: self._fresh(session.agent))

    def _lets_go_of(self, session: _AgentSession) -> bool:
        """The user is asked only when closing loses something."""
        if session.running:
            loss = f"{session.agent} is still answering. Stop it and close the conversation?"
        elif session.messages and not session.backend.supports_sessions:
            loss = f"A conversation with {session.agent} can't be opened again. Close it?"
        else:
            return True
        return QMessageBox.question(self, "Close the conversation", loss) == QMessageBox.StandardButton.Yes

    # ---------------------------------------------- programs of idle conversations

    def _can_sleep(self, session: _AgentSession) -> bool:
        """An agent that can take the conversation up again, and has nothing to do."""
        return (not session.asleep and not session.running and session.load is None and bool(session.messages)
                and session.backend.supports_sessions and self._live_session_id(session) is not None)

    def _put_idle_to_sleep(self) -> None:
        now = time.monotonic()
        for session in self._open:
            idle = not self._is_current(session) and now - session.idle_since >= _SLEEP_AFTER_S
            if idle and self._can_sleep(session):
                self._put_to_sleep(session)

    def _put_to_sleep(self, session: _AgentSession) -> None:
        session.resume_id = self._live_session_id(session)
        session.asleep = True
        self._close_backend(session.backend)

    def _wake(self, session: _AgentSession) -> None:
        try:
            self._renew_program(session)
        except Exception as error:
            log.error("%s could not start again", session.agent, exc_info=error)
            self._tell(session, Notice(f"{session.agent} could not start again: {_error_text(error)}", "Try again",
                                       lambda: self._show(session)))
            return
        session.asleep = False
        session.notice = None

    def _renew_program(self, session: _AgentSession) -> None:
        """Another program of the same agent takes the conversation over."""
        session_id = self._live_session_id(session)
        self._equip(session)
        session.asked = False
        session.resume_id = session_id
        session.load = self._spawn(self._take_over(session, session_id))

    async def _take_over(self, session: _AgentSession, session_id: Optional[str]) -> None:
        try:
            if session.model is not None:
                await session.backend.set_model(session.model)
            if session_id is not None:
                await session.backend.resume(session_id)
        except Exception as error:
            log.error("taking over conversation %s failed: %r", session_id, error)
            session.load = None
            session.conversation.paused = bool(session.conversation.queue)
            self._say(session, f"This conversation could not be taken up again: {_error_text(error)}")
            return
        session.load = None
        self._send_unless_on_hold(session)

    def _in_thread(self, function, *args):
        return self._loop.run_in_executor(None, function, *args)

    def _agent_sessions(self, agent: Optional[str]) -> List[_AgentSession]:
        return [s for s in self._open if s.agent == agent]

    def _running_ids(self) -> set:
        return {(s.agent, self._live_session_id(s)) for s in self._open if s.running}

    def _close_backend(self, backend) -> None:
        """Best effort, on the event loop: a connected backend's loop tasks keep it, and its agent process,
        alive after the dock lets go of it. `_disconnect` is the teardown of backends written before the
        optional `aclose` (sciqlop_claude)."""
        _forbid_writes(backend)
        self._ending.add(ending := self._spawn(self._closed(backend)))
        ending.add_done_callback(self._ending.discard)

    @staticmethod
    async def _closed(backend) -> None:
        closer = getattr(backend, "aclose", None) or getattr(backend, "_disconnect", None)
        if closer is None:
            return
        try:
            await closer()
        except Exception as error:
            log.warning("closing agent backend %s failed: %r", getattr(backend, "display_name", backend), error)

    async def close_backends(self) -> None:
        """At exit, awaited: an agent process must not outlive SciQLop, and a task spawned here would die
        with the event loop before it ran."""
        live = list(self._open)
        for session in live:
            session.stopping = True  # an answer that ends now must not send the next message
        self._conversation.draft = self._input.payload()
        self._input.remember(unsent_texts(
            {self._conversation, *self._conversations.all(), *(s.conversation for s in live)}))
        await asyncio.gather(*(self._closed(session.backend) for session in live if not session.asleep),
                             *self._ending, return_exceptions=True)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._tabbed: List[_AgentSession] = []  # the conversation of each tab
        self._tabs = SessionTabs(self)
        self._tabs.picked.connect(self._on_tab_picked)
        self._tabs.close_requested.connect(self._on_tab_closed)
        layout.addWidget(self._tabs)

        self._header = ConversationHeader(self)
        self._header.new_requested.connect(self._new_conversation)
        self._header.rename_requested.connect(self._on_title_rename)
        self._header.export_requested.connect(self._on_export)
        self._header.settings_requested.connect(self._open_chat_settings)
        layout.addWidget(self._header)

        self._notice = QWidget(self)
        notice_row = QHBoxLayout(self._notice)
        notice_row.setContentsMargins(0, 0, 0, 0)
        self._notice_label = QLabel(self._notice)
        self._notice_label.setTextFormat(Qt.TextFormat.PlainText)
        self._notice_label.setWordWrap(True)
        notice_row.addWidget(self._notice_label, 1)
        self._notice_button = QPushButton(self._notice)
        self._notice_button.clicked.connect(self._on_notice_button)
        notice_row.addWidget(self._notice_button)
        self._notice_action = None
        self._notice_dismiss = QPushButton("Not now", self._notice)
        self._notice_dismiss.clicked.connect(self._on_notice_dismiss)
        notice_row.addWidget(self._notice_dismiss)
        self._notice_dismissal = None
        self._notice.hide()
        layout.addWidget(self._notice)

        self._composer = Composer(
            self._tempdir / "pasted", self._agents, self._models, self._efforts, self._modes, self)
        self._name_composer_parts()
        self._composer.send_requested.connect(self._on_send)
        self._composer.stop_requested.connect(self._on_stop)
        self._input.textChanged.connect(self._offer_send)
        self._info_bar.details_requested.connect(self._show_context_breakdown)
        chat = self._make_conversation_pane()
        self._suggestions = Suggestions(self._main_window, self)
        self._menu = SuggestionMenu(self._input, self._composer, self._suggestions, self)
        self._menu.picked.connect(self._on_suggestion_picked)

        self._session_panel = SessionListPanel()
        self._session_panel.session_selected.connect(self._on_session_selected)
        self._session_panel.rename_requested.connect(self._on_session_rename)
        self._session_panel.pin_toggle_requested.connect(self._on_session_pin)
        self._session_panel.filter_changed.connect(self._on_session_filter)
        self._session_panel.move_requested.connect(self._on_session_move)
        self._session_panel.tags_edit_requested.connect(self._on_session_tags)
        self._session_panel.session_delete_requested.connect(self._on_session_delete)
        self._session_panel.session_moved.connect(self._on_session_dropped)
        self._session_panel.group_rename_requested.connect(self._on_group_rename)
        self._session_panel.group_delete_requested.connect(self._on_group_delete)
        cfg = AgentChatSettings()
        self._side_list = SideList(self._session_panel, chat, cfg.sessions_pane_visible, cfg.sessions_pane_width, self)
        self._side_list.open_changed.connect(lambda is_open: _keep(sessions_pane_visible=is_open))
        self._side_list.width_changed.connect(lambda width: _keep(sessions_pane_width=width))
        self._header.list_requested.connect(self._side_list.toggle)
        self._header.list_requested.connect(self._refresh_shown_list)
        self._session_panel.session_selected.connect(lambda *_: self._side_list.fold())
        layout.addWidget(self._side_list, 1)

    def _name_composer_parts(self) -> None:
        self._input = self._composer.input
        self._image_strip = self._composer.images
        self._send_btn = self._composer.send_button
        self._stop_btn = self._composer.stop_button
        self._attach_btn = self._composer.attach_button
        self._agent_btn = self._composer.agent_button
        self._mode_btn = self._composer.mode_button
        self._agent_menu = self._composer.agent_menu
        self._info_bar = self._composer.usage

    def _make_conversation_pane(self) -> QWidget:
        """The conversation, then what waits for the user or the agent, then the message being written."""
        pane = self._chat_pane = DropPane(self)
        pane.input = self._input
        pane.refused.connect(self._set_status)
        column = QVBoxLayout(pane)
        column.setContentsMargins(0, 0, 0, 0)
        self._transcript = WebTranscriptView(pane, kernel=_kernel_manager)
        self._transcript.notebook_requested.connect(self._offer_notebooks)
        self._transcript.starter_picked.connect(self._on_starter_picked)
        self._transcript.link_refused.connect(self._set_status)
        self._transcript.retry_requested.connect(self._on_try_again)
        self._transcript.undo_requested.connect(self._on_undo)
        column.addWidget(self._transcript, 1)
        self._request_area = RequestArea(self._input, pane)
        self._request_area.answered.connect(self._requests.answer)
        self._request_area.show_requested.connect(lambda request: self._bring_up(request.owner))
        column.addWidget(self._request_area)
        self._queue_view = QueueView(pane)
        self._queue_view.edit_requested.connect(self._on_edit_queued)
        self._queue_view.remove_requested.connect(self._on_remove_queued)
        self._queue_view.send_now_requested.connect(self._on_send_queue)
        column.addWidget(self._queue_view)
        self._status_label = QLabel("", pane)
        self._status_label.setTextFormat(Qt.TextFormat.PlainText)
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet("color: palette(placeholder-text);")
        self._status_label.hide()
        column.addWidget(self._status_label)
        column.addWidget(self._composer)
        return pane

    def refresh_backends(self) -> None:
        if self._list_agents():
            self._use_agent(self._agents.value)

    def _follow_backends(self, _entry) -> None:
        """A backend was installed or withdrawn: list it, and rebind only when
        the one in use is gone — an open conversation must survive a plugin
        being added next to it."""
        if not shiboken6.isValid(self):
            return
        self._drop_stale_sessions()
        names = self._list_agents()
        self._refresh_tabs()
        if self._current in names or not names:
            return
        self._use_agent(self._agents.value)

    def _drop_stale_sessions(self) -> None:
        """Conversations whose agent was withdrawn go with it: its code is going away. An unused one off screen
        whose agent was replaced goes too, so that the next one is built from the current factory."""
        for session in list(self._open):
            if session.agent not in AGENT_BACKENDS:
                if session.running:
                    session.turn.cancel()
                self._drop(session)
            elif session.unused and not self._is_current(session) and self._needs_new_backend(session):
                self._drop(session)
        for agent in [a for a in self._lists.agents() if a not in AGENT_BACKENDS]:
            self._lists.forget(agent)

    def _list_agents(self) -> List[str]:
        names = available_backends()
        self._agents.set_entries([(name, name) for name in names], self._preferred_backend(names) if names else None)
        self._header.set_agents(names)
        if not names:
            self._set_empty()
            self._show_notice(NO_ASSISTANT_NOTICE, "Open the Plugin Store", self._open_plugin_store)
            return names
        self._set_enabled()
        return names

    def _preferred_backend(self, names: List[str]) -> str:
        # `available_backends()` is sorted, so falling straight to names[0]
        # always reopens on whichever backend sorts first rather than the one
        # actually in use — with several installed that is "Albert", which
        # implements none of the usage protocol, leaving the strip blank.
        remembered = AgentChatSettings().last_backend
        return next((n for n in (self._current, remembered) if n in names), names[0])

    def _set_empty(self, reason: str = "") -> None:
        """Nothing to talk to: the inputs are disabled. *reason* is an error; a plain notice goes in the
        notice row instead."""
        self._transcript.render_messages(
            [ChatMessage(role="error", blocks=[TextBlock(text=reason)], done=True)] if reason else [])
        self._models.set_entries([])
        self._efforts.set_entries([])
        self._set_usable(False)

    def _set_enabled(self) -> None:
        self._notice.hide()
        self._set_usable(True)

    def _set_usable(self, usable: bool) -> None:
        self._composer.set_usable(usable)
        self._header.new_button.setEnabled(usable)
        self._header.list_button.setEnabled(usable)

    def _show_notice(self, text: str, button: str = "", action=None, dismiss=None) -> None:
        """One line above the transcript with the one thing to do about it."""
        self._notice_label.setText(text)
        self._notice_button.setText(button)
        self._notice_button.setVisible(bool(button))
        self._notice_action = action
        self._notice_dismiss.setVisible(dismiss is not None)
        self._notice_dismissal = dismiss
        self._notice.show()

    def _tell(self, session: _AgentSession, notice: Optional[Notice]) -> None:
        """A notice of one conversation: shown with it, and only then."""
        session.notice = notice
        self._refresh_tabs()
        if self._is_current(session):
            self._refresh_notice(session.agent)

    def _refresh_notice(self, agent: str) -> None:
        """What the conversation needs comes before news of its agent."""
        session = self._sessions.get(self._current)
        if session is None or session.agent != agent:
            return
        notice = session.notice or self._program_updates.notice(agent)
        if notice is None:
            self._notice.hide()
        else:
            self._show_notice(*notice)

    def _on_program_updated(self, agent: str, told: str) -> None:
        session = self._sessions.get(self._current)
        if session is not None and session.agent == agent:
            self._show_models(session)
            self._set_status(told)

    def _offer_known_sign_in(self, session: _AgentSession) -> None:
        if session.notice is None and is_signed_out(session.backend):
            self._offer_sign_in(session)
        else:
            self._tell(session, session.notice)

    def _offer_sign_in(self, session: _AgentSession) -> None:
        self._tell(session, Notice(
            f"{session.agent} needs you to sign in.", "Sign in", lambda: self._sign_in(session)))

    def _sign_in(self, session: _AgentSession) -> None:
        session.signing_in = self._spawn(self._signing_in(session))
        self._tell(session, Notice(
            f"Finish signing in to {session.agent} in your browser.", "Cancel", session.signing_in.cancel))

    async def _signing_in(self, session: _AgentSession) -> None:
        try:
            await session.backend.sign_in()
        except asyncio.CancelledError:
            if session in self._open:
                self._offer_sign_in(session)
            raise
        except Exception as error:
            log.error("signing in to %s failed", session.agent, exc_info=error)
            self._tell(session, Notice(f"Signing in to {session.agent} failed: {_error_text(error)}", "Try again",
                                       lambda: self._sign_in(session)))
            return
        finally:
            session.signing_in = None
        self._tell(session, None)
        if self._is_current(session):
            self._show_models(session)
        self._try_again(session)

    def _on_notice_button(self) -> None:
        if self._notice_action is not None:
            self._notice_action()

    def _on_notice_dismiss(self) -> None:
        if self._notice_dismissal is not None:
            self._notice_dismissal()

    def _open_plugin_store(self) -> None:
        show_store = getattr(self._main_window, "_show_appstore", None)
        if show_store is not None:
            show_store()

    def _set_status(self, text: str) -> None:
        """"Ready." is the state of every chat at rest: it isn't worth a line."""
        self._status_label.setText("" if text == "Ready." else text)
        self._status_label.setVisible(bool(self._status_label.text()))

    def _say(self, session: _AgentSession, status: str) -> None:
        session.status = status
        if self._is_current(session):
            self._set_status(status)

    def _open_chat_settings(self) -> None:
        panel = getattr(self._main_window, "settings_panel", None)
        if panel is not None:
            _reveal_dock(self._main_window, panel.windowTitle())
            panel.show_category(AgentChatSettings.category, AgentChatSettings.subcategory)

    def _on_title_rename(self) -> None:
        session_id = self._live_session_id(self._sessions.get(self._current))
        if session_id is not None:
            self._on_session_rename(session_id, self._current)

    def _refresh_title(self) -> None:
        session = self._sessions.get(self._current)
        if session is None:
            self._header.set_title("", can_rename=False)
            return
        self._header.set_title(self._name(session), can_rename=self._live_session_id(session) is not None)
        self._refresh_tabs()

    def _show_context_breakdown(self) -> None:
        if self._breakdown_popup is None:
            self._breakdown_popup = ContextBreakdownPopup(self)
        self._breakdown_popup.set_snapshot(self._info_bar.snapshot)
        place_popup(self._breakdown_popup, self._info_bar.details_button)
        self._spawn(self._usage_refresher.refresh())

    def _on_effort_changed(self, effort: Optional[str]) -> None:
        backend = self._current_backend()
        if backend is None:
            return
        with AgentChatSettings() as cfg:
            cfg.effort = {**cfg.effort, backend.display_name: effort or ""}
        self._info_bar.set_effort(effort)
        self._push_effort(backend, effort)

    def _populate_effort(self, backend) -> None:
        values = ()
        reader = getattr(backend, "effort_values", None)
        if reader is not None:
            try:
                values = reader()
            except Exception:
                values = ()
        stored = AgentChatSettings().effort.get(backend.display_name) or None
        self._efforts.set_entries([("Default", None), *((v, v) for v in values)] if values else [], stored)
        effort = self._efforts.value
        self._info_bar.set_effort(effort)
        if effort is not None:
            # the restored level is only real once the backend runs at it —
            # showing it in the strip without applying it would assert a state
            # the backend does not have.
            self._push_effort(backend, effort)

    def _push_effort(self, backend, effort: Optional[str]) -> None:
        setter = getattr(backend, "set_effort", None)
        if setter is not None:
            self._spawn(setter(effort))

    def _apply_usage_snapshot(self, snapshot) -> None:
        self._info_bar.set_snapshot(snapshot)
        if self._breakdown_popup is not None and self._breakdown_popup.isVisible():
            self._breakdown_popup.set_snapshot(snapshot)

    def _use_agent(self, name: str) -> None:
        """The conversation last shown of this agent, else a new one."""
        self._bring(name, lambda: self._sessions.get(name) or self._fresh(name))

    def _install_then_retry(self, name: str, tool, installed=None) -> None:
        """A backend whose plugin-declared tool is missing or outdated: offer to install or update it, then
        start the backend again."""
        if offer_tool_install(self, tool, installed) and self._agents.value == name:
            self._use_agent(name)

    def _show_backend_failure(self, name: str, error: Exception) -> None:
        """A plugin's backend raising in __init__ must not escape: this runs
        inside ensure_agent_dock(), so it would fail every agent plugin loaded
        after it. The dropdown stays usable to pick another backend."""
        log.error("Agent backend %s failed to start", name, exc_info=error)
        self._current = None
        self._refresh_tabs()
        message = f"{name} could not start: {error}" if str(error) else f"{name} could not start ({type(error).__name__})"
        self._set_empty(message)
        self._set_status(message)
        self._show_notice("", "Try again", lambda: self._use_agent(name))

    def _create_session(self, name: str) -> _AgentSession:
        session = _AgentSession(backend=None, agent=name, conversation=self._conversations.of(name, None))
        self._equip(session)
        return session

    def _equip(self, session: _AgentSession) -> None:
        """A backend of its own for this conversation; an agent starts its program when it needs one."""
        name = session.agent
        be_tempdir = self._tempdir / name / "tool_images"
        be_tempdir.mkdir(parents=True, exist_ok=True)

        def in_charge() -> bool:
            """A program that was replaced, or whose conversation is closed, may still be running for a while."""
            return session.backend is backend and session in self._open and not session.asleep

        approved_cells = ApprovedCells(lambda tool: in_charge() and (
            self._write_mode == AgentWriteMode.YOLO or tool in map(bare_name, session.conversation.allowed)))

        async def confirm(tool_name: str, tool_input: dict, *, sciqlop_tool: bool = False) -> bool:
            return in_charge() and await self._confirm_tool_call(
                session, tool_name, tool_input, sciqlop_tool) and in_charge()

        async def ask_question(questions: list) -> dict:
            return await self._ask_question(session, questions) if in_charge() else {}

        # Publish before the backend exists: the CLI agents read AGENTS.md when
        # they create a session, not when they answer a prompt.
        guidance = load_guidance(current_workspace_dir())
        ctx = BackendContext(
            main_window=self._main_window,
            tools=recorded(approved_cells.guarded(build_sciqlop_tools(self._main_window)),
                           lambda: session.changes),
            tempdir=be_tempdir,
            confirm_cb=confirm,
            write_mode=self._write_mode,
            ask_question_cb=ask_question,
            guidance=guidance,
        )
        session.backend = backend = create_backend(name, ctx)
        session.source = AGENT_BACKENDS.get(name) if name in AGENT_BACKENDS else None
        session.stale = False
        session.approved_cells = approved_cells

    def _clear_effort(self) -> None:
        """Drop the previous backend's effort levels from the shared popup.

        The repopulate is async (it awaits a registry refresh that can block for
        ~20s offline) and ⚙ stays reachable throughout, so leaving the old list
        up would let the user pick a level the new backend does not support.
        """
        self._efforts.set_entries([])
        self._info_bar.set_effort(None)

    def _bind_to_session(self, session: _AgentSession) -> None:
        be = session.backend
        self._show_conversation(session.conversation)
        self._show_requests()
        self._clear_effort()
        self._transcript.set_assistant_label(be.display_name)
        self._show_models(session)
        self._spawn(self._prepare_session(session))
        self._refresh_title()
        self._draw_list()
        if session.agent not in self._lists.agents():
            self._refresh_list(session.agent)
        self._transcript.render_messages(session.messages)
        self._transcript.flush_now()
        self._offer_starters()
        self._offer_send()
        self._set_status(session.status)
        self._offer_known_sign_in(session)
        self._program_updates.look(session.agent, be)
        on_activated = getattr(be, "on_activated", None)
        if on_activated is not None:
            try:
                on_activated()
            except Exception:
                pass

    def _show_conversation(self, conversation: Conversation) -> None:
        if conversation is self._conversation:
            return
        left = self._conversation
        left.draft = self._input.payload()
        self._remember_if_lost(left)
        self._conversation = conversation
        self._input.set_payload(conversation.draft)
        self._refresh_queue()

    def _refresh_queue(self) -> None:
        self._queue_view.set_queue(self._conversation.queue, self._conversation.paused)

    def _on_edit_queued(self, index: int) -> None:
        queue, typed = self._conversation.queue, self._input.payload()
        message = queue[index]
        queue[index:index + 1] = [typed] if typed else []
        self._input.set_payload(message)
        self._refresh_queue()

    def _on_remove_queued(self, index: int) -> None:
        del self._conversation.queue[index]
        self._refresh_queue()

    def _on_send_queue(self) -> None:
        session = self._sessions.get(self._current)
        if session is not None:
            self._send_waiting(session)
            self._refresh_queue()

    async def _prepare_session(self, session: _AgentSession) -> None:
        """Settle effort, then connect, then read usage — strictly in order.

        Effort can only be applied when the SDK client is created, so applying
        it drops any existing client. Run concurrently with the connect step
        that populates the strip, that teardown races the very connection the
        usage read depends on: the client comes up for the slash commands, the
        effort push tears it down, and the read finds nothing. Ordering the
        three removes the race rather than papering over it.

        First the conversation it takes up: connecting before would open another one.
        """
        if session.load is not None:
            await asyncio.wait({session.load})
        backend = session.backend
        if not shiboken6.isValid(self) or backend is not self._current_backend():
            return
        await self._refresh_capabilities_then_effort(backend)
        if not shiboken6.isValid(self) or backend is not self._current_backend():
            return
        await self._refresh_completions_then_usage()

    async def _refresh_capabilities_then_effort(self, backend) -> None:
        from .model_capabilities import ensure_registry_fresh

        await ensure_registry_fresh()
        if not shiboken6.isValid(self) or backend is not self._current_backend():
            return   # the user switched backend while the registry refreshed
        self._populate_effort(backend)

    def reload_backend_models(self) -> None:
        """Re-read `model_choices` from the current backend and repopulate the
        dropdown. Plugins call this after an event that changes the model list
        (e.g. an auth flow that unlocks more models)."""
        if self._current is None:
            return
        session = self._sessions.get(self._current)
        if session is None:
            return
        self._show_models(session)

    def _show_models(self, session: _AgentSession) -> None:
        self._populate_models(session.backend)
        self._models.show(session.model)

    def _populate_models(self, backend: AgentBackend) -> None:
        self._models.set_entries(backend.model_choices)

    # ---------------------------------------------------- the list of conversations

    def _backend_of(self, agent: str) -> Optional[AgentBackend]:
        """To ask about an agent's stored conversations, which takes no conversation with it."""
        session = next(iter(self._agent_sessions(agent)), None)
        if session is None:
            try:
                session = self._fresh(agent)
            except Exception as error:  # said when the user picks this agent
                log.debug("%s can't list its conversations: %r", agent, error)
                return None
        return session.backend

    def _refresh_shown_list(self) -> None:
        if self._session_panel.isVisible():
            self._refresh_lists()

    def _list_the_others(self) -> None:
        for agent in set(self._agents.values()) - set(self._lists.agents()):
            self._refresh_list(agent)

    def _refresh_lists(self) -> None:
        for agent in self._agents.values():
            self._refresh_list(agent)

    def _refresh_list(self, agent: str) -> None:
        backend = self._backend_of(agent)
        if backend is None:
            return
        if backend.supports_sessions:
            self._lists.refresh(agent, backend)
        else:
            self._lists.has_none(agent)

    def _on_listed(self, agent: str) -> None:
        if not shiboken6.isValid(self):
            return
        self._draw_list()
        self._refresh_title()
        session = next(iter(self._agent_sessions(agent)), None)
        archive = getattr(session.backend, "archive_sessions", None) if session is not None else None
        if archive is not None:
            self._spawn(self._archive(archive, claimed_ids(self._listed(agent))))

    async def _archive(self, archive: Callable, claimed: List[str]) -> None:
        """Ask the backend to keep the conversations the user claimed."""
        try:
            await self._in_thread(archive, claimed)
        except Exception as error:
            log.warning("archiving sessions failed: %r", error)

    def _listed(self, agent: str) -> List[DisplaySession]:
        entries = self._lists.entries(agent)
        session = next(iter(self._agent_sessions(agent)), None)
        return display_sessions(entries, AgentSessionMeta(), agent,
                                can_delete=session is not None and deletes_sessions(session.backend)) if entries else []

    def _all_listed(self) -> List[DisplaySession]:
        return [each for agent in self._lists.agents() for each in self._listed(agent)]

    def _draw_list(self) -> None:
        groups = grouped_sessions(self._all_listed(), self._session_filter, AgentChatSettings().recent_sessions)
        shown = self._live_session_id(self._sessions.get(self._current))
        self._session_panel.set_groups(groups, (self._current, shown), self._running_ids(), self._waiting_ids())

    def _on_model_changed(self, value) -> None:
        if self._current is None:
            return
        session = self._sessions[self._current]
        session.model = value
        self._spawn(self._apply_model(session.backend, value))

    async def _apply_model(self, backend, value) -> None:
        # effort levels are read back *after* the switch lands: `effort_values()`
        # answers for the model the backend currently holds, so repopulating
        # before the await would narrow the list against the previous model.
        await backend.set_model(value)
        if backend is not self._current_backend():
            return   # the user switched backend while the model switch landed
        self._populate_effort(backend)

    def _on_write_mode_changed(self, mode: AgentWriteMode) -> None:
        self._write_mode = mode
        if mode == AgentWriteMode.NONE:
            self._requests.dismiss_permissions()
        for session in self._open:
            _set_write_mode(session.backend, mode)
        with AgentChatSettings() as cfg:
            cfg.write_mode = mode

    def _new_conversation(self, agent: str = "") -> None:
        agent = agent or self._current
        if agent is not None:
            self._bring(agent, lambda: self._fresh(agent))

    def _needs_new_backend(self, session: _AgentSession) -> bool:
        """Tools or skills changed since it was built, or its backend was replaced (kept alive while in use)."""
        return session.stale or AGENT_BACKENDS.find(session.agent) != session.source

    def draft_conversation(self, prompt: str, backend: Optional[str] = None) -> None:
        """Open a fresh session with *prompt* in the input box, unsent, for
        flows SciQLop prepares on the user's behalf (the crash report): the
        user still picks the model, edits the prompt and sends it. *backend*
        switches to that agent first; None keeps the current one."""
        if backend is not None:
            self._select_backend(backend)
        if self._current is None:
            return
        self._new_conversation()
        self._input.remember([self._input.payload().text])
        self._input.set_payload(Message(prompt))
        self._input.setFocus()

    def _select_backend(self, name: str) -> None:
        self._agents.select(name)

    def _on_session_selected(self, session_id: str, agent: str = "") -> None:
        agent = agent or self._current
        backend = self._backend_of(agent) if agent is not None else None
        if backend is None or not backend.supports_sessions:
            return
        opened = self._opened(agent, session_id)
        if opened is None:
            self._bring(agent, lambda: self._opening(agent, session_id))
        elif not self._is_current(opened):
            self._show(opened)

    def _opening(self, agent: str, session_id: str) -> _AgentSession:
        """A stored conversation, in a tab of its own; it takes the place of one that nobody used."""
        unused = next((s for s in self._agent_sessions(agent) if s.unused and not self._unsent(s)), None)
        session = self._fresh(agent) if unused is not None else self._add(agent)
        session.resume_id = session_id
        session.conversation = self._conversations.of(agent, session_id)
        session.status = "Loading the conversation…"
        replay_dir = self._tempdir / agent / "session_replay" / session_id
        shutil.rmtree(replay_dir, ignore_errors=True)
        # Session replay can take seconds (it spawns an agent process), and the GUI goes on meanwhile.
        session.load = self._spawn(self._load_session(session, session_id, replay_dir))
        return session

    async def _load_session(self, session: _AgentSession, session_id: str, replay_dir: Path) -> None:
        """Replay a stored conversation off the main thread, have the agent resume it, then show it."""
        try:
            messages = await self._stored_messages(session.backend, session_id, replay_dir)
            await session.backend.resume(session_id)
        except Exception as error:
            log.error("opening session %s failed: %r", session_id, error)
            self._could_not_open(session, error)
            return
        session.load = None
        session.messages = _as_the_user_wrote_them(messages)
        session.version_reminder = _version_reminder(session.backend, session_id)
        self._say(session, "")
        if self._is_current(session):
            self._transcript.render_messages(session.messages)
            self._transcript.flush_now()
        self._refresh_title()
        self._send_unless_on_hold(session)
        if not self._is_current(session):
            self._leave(session)

    def _could_not_open(self, session: _AgentSession, error: Exception) -> None:
        session.load = None
        session.conversation.paused = bool(session.conversation.queue)
        if session not in self._open:
            return
        if session in self._tabbed:
            self._on_tab_closed(self._tabbed.index(session))
        else:
            self._drop(session)
        self._set_status(f"This conversation could not be opened: {error}")

    async def _stored_messages(self, backend: AgentBackend, session_id: str, replay_dir: Path) -> list:
        loader = getattr(backend, "async_load_session", None)
        if loader is not None:
            return await loader(session_id, replay_dir)
        return await self._loop.run_in_executor(None, backend.load_session, session_id, replay_dir)

    def _on_session_rename(self, session_id: str, agent: str) -> None:
        meta = AgentSessionMeta()
        name, ok = QInputDialog.getText(
            self, "Rename the conversation", "Name:", text=meta.get(agent, session_id).name)
        if ok:
            meta.set_name(agent, session_id, name.strip())
            self._claims_changed(agent)

    def _claims_changed(self, *agents: str) -> None:
        """A name, a pin, a group or tags: such a conversation is listed, and kept, however old it is."""
        for agent in agents:
            self._on_listed(agent)

    def _on_session_pin(self, session_id: str, agent: str) -> None:
        meta = AgentSessionMeta()
        meta.set_pinned(agent, session_id, not meta.get(agent, session_id).pinned)
        self._claims_changed(agent)

    def _current_backend(self):
        session = self._sessions.get(self._current)
        return session.backend if session else None

    def _on_session_filter(self, text: str) -> None:
        self._session_filter = text
        self._draw_list()

    def _on_session_dropped(self, session_id: str, agent: str, group: str) -> None:
        AgentSessionMeta().set_group(agent, session_id, group)
        self._claims_changed(agent)

    def _on_session_move(self, session_id: str, agent: str) -> None:
        meta = AgentSessionMeta()
        groups = all_groups(self._all_listed())
        current = meta.get(agent, session_id).group
        choices = groups + [""] if "" not in groups else groups
        idx = choices.index(current) if current in choices else 0
        name, ok = QInputDialog.getItem(
            self, "Move to group", "Group (blank = Ungrouped):", choices, idx, True)
        if ok:
            meta.set_group(agent, session_id, name.strip())
            self._claims_changed(agent)

    def _on_session_tags(self, session_id: str, agent: str) -> None:
        meta = AgentSessionMeta()
        current = meta.get(agent, session_id).tags
        text = self._prompt_tags(", ".join(current), all_tags(self._all_listed()))
        if text is None:
            return
        tags = []
        for raw in text.split(","):
            t = raw.strip()
            if t and t not in tags:
                tags.append(t)
        meta.set_tags(agent, session_id, tags)
        self._claims_changed(agent)

    def _prompt_tags(self, current: str, known: list):
        from PySide6.QtWidgets import (
            QDialog, QVBoxLayout, QLineEdit, QDialogButtonBox, QCompleter, QLabel)
        dlg = QDialog(self)
        dlg.setWindowTitle("Edit tags")
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel("Comma-separated tags:"))
        line = QLineEdit(current)
        completer = QCompleter(known, dlg)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        line.setCompleter(completer)

        def _token(text):
            completer.setCompletionPrefix(text.split(",")[-1].strip())

        def _accept(choice):
            parts = line.text().split(",")
            parts[-1] = " " + choice
            line.setText(", ".join(p.strip() for p in parts if p.strip()))

        line.textEdited.connect(_token)
        completer.activated.connect(_accept)
        v.addWidget(line)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        v.addWidget(buttons)
        return line.text() if dlg.exec() else None

    def _on_group_rename(self, old: str) -> None:
        new, ok = QInputDialog.getText(self, "Rename group", "New name:", text=old)
        if ok:
            for agent in self._lists.agents():
                AgentSessionMeta().rename_group(agent, old, new.strip())
            self._claims_changed(*self._lists.agents())

    def _on_group_delete(self, group: str) -> None:
        if QMessageBox.question(
                self, "Delete group",
                f"Ungroup all conversations of '{group}'? They are kept."
        ) == QMessageBox.StandardButton.Yes:
            for agent in self._lists.agents():
                AgentSessionMeta().delete_group(agent, group)
            self._claims_changed(*self._lists.agents())

    def _on_session_delete(self, session_id: str, agent: str = "") -> None:
        agent = agent or self._current
        backend = self._backend_of(agent) if agent is not None else None
        if backend is None:
            return
        if not deletes_sessions(backend):
            self._set_status(f"{agent} can't delete conversations")
            return
        opened = self._opened(agent, session_id)
        if opened is not None and self._is_current(opened):
            self._set_status("The conversation you are in can't be deleted")
            return
        if opened is not None and opened.running:
            self._set_status("A conversation that is still being answered can't be deleted")
            return
        name = AgentSessionMeta().get(agent, session_id).name or session_id
        if QMessageBox.question(
                self, "Delete the conversation",
                f"Delete '{name}' for good? It can't be "
                "recovered."
        ) != QMessageBox.StandardButton.Yes:
            return
        if opened is not None:
            self._drop(opened)
        AgentSessionMeta().forget(agent, session_id)
        self._conversations.forget(agent, session_id)
        self._refresh_tabs()
        self._spawn(self._deleted(agent, backend, session_id))

    async def _deleted(self, agent: str, backend, session_id: str) -> None:
        try:
            await self._in_thread(backend.delete_session, session_id)
        except Exception as error:
            log.warning("deleting session %s failed: %r", session_id, error)
        self._lists.refresh(agent, backend)

    def _live_session_id(self, session: Optional[_AgentSession]) -> Optional[str]:
        """Which session is being written to — the backend knows better than the
        dock, which only learns an id when the user resumes one explicitly."""
        if session is None:
            return None
        reported = getattr(session.backend, "current_session_id", None)
        try:
            return (reported() if reported is not None else None) or session.resume_id
        except Exception as error:
            log.warning("backend could not report its session: %r", error)
            return session.resume_id

    def _opened(self, agent: Optional[str], session_id: str) -> Optional[_AgentSession]:
        return next((s for s in self._agent_sessions(agent) if self._live_session_id(s) == session_id), None)

    def _on_suggestion_picked(self, suggestion: Suggestion) -> None:
        mark = suggestion.mark
        self._input.replace_token(self._input.add_reference(mark, suggestion.meaning) if suggestion.meaning else mark)

    def _on_starter_picked(self, starter: Starter) -> None:
        about = starter.suggestion
        self._input.add_line(starter.naming(self._input.add_reference(about.mark, about.meaning) if about else ""))

    def _offer_starters(self) -> None:
        session = self._sessions.get(self._current)
        if session is not None and not session.messages:
            newest = [file_suggestion(path)._replace(kind="notebook") for path in notebooks(self._last_notebook)[:1]]
            self._transcript.set_starters(starters(screen_suggestions(screen(self._main_window)) + newest))

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._offer_starters()  # panels may have come or gone since

    def _offer_notebooks(self, code: str) -> None:
        self._notebook_menu(code).popup(QCursor.pos())

    def _notebook_menu(self, code: str) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for path in notebooks(self._last_notebook)[:_NOTEBOOKS_IN_MENU]:
            menu.addAction(path.replace("&", "&&"), lambda path=path: self._to_notebook(path, code))
        menu.addSeparator()
        menu.addAction("New notebook…", lambda: self._to_new_notebook(code))
        return menu

    def _to_new_notebook(self, code: str) -> None:
        name, accepted = QInputDialog.getText(self, "New notebook", "Name of the notebook:")
        name = name.strip().removesuffix(".ipynb")
        if not (accepted and name):
            return
        made = create_notebook(f"{name}.ipynb")
        if made["ok"]:
            self._to_notebook(f"{name}.ipynb", code)
        else:
            self._set_status(f"Can't make the notebook {name}: {made['error']}")

    def _to_notebook(self, rel_path: str, code: str) -> None:
        def done(problem: str) -> None:
            if problem:
                self._set_status(problem)
                return
            self._last_notebook = rel_path
            if self._main_window is not None:
                self._main_window.open_in_jupyterlab(rel_path)

        add_code(_kernel_manager(), rel_path, code, done)

    def _on_send(self) -> None:
        if self._current is None:
            return
        session = self._sessions[self._current]
        message = self._input.take_payload()
        if not message:
            return
        session.conversation.queue.append(message)
        self._send_waiting(session)
        self._refresh_queue()

    def _send_waiting(self, session: _AgentSession) -> None:
        if session.running:
            return
        session.conversation.paused = False
        if session.load is None:
            self._send_next(session)

    def _send_next(self, session: _AgentSession) -> None:
        message = session.conversation.queue.pop(0)
        self._conversations.started(session.agent, session.conversation)
        user_blocks: list = []
        if message.text:
            user_blocks.append(TextBlock(text=message.text))
        for path in message.images:
            user_blocks.append(ImageBlock(path=path))
        session.messages.append(ChatMessage(
            role="user", blocks=user_blocks, done=True, references=message.references))
        self._answer(session, message)

    def _answer(self, session: _AgentSession, message: Message, changes: Optional[PanelChanges] = None) -> None:
        session.stopping = False
        session.asked = True
        session.news = None
        session.conversation.paused = False
        if self._is_current(session):
            self._transcript.render_messages(session.messages)
            self._refresh_queue()
            self._refresh_title()
        session.turn = asyncio.ensure_future(
            self._run_turn(session, with_note(message.text, message.references), list(message.images),
                           changes or PanelChanges(self._main_window)))

    async def _run_turn(
        self, session: _AgentSession, prompt: str, image_paths: list, changes: Optional[PanelChanges] = None
    ) -> None:
        end = TurnEnd.FAILED
        self._offer_send()
        self._say(session, "Thinking…")
        self._refresh_tabs()
        if session.version_reminder:
            prompt = f"{session.version_reminder}{prompt}"
            session.version_reminder = None
        prompt = f"{_memory_reminder(session)}{prompt}"
        assistant = ChatMessage(role="assistant", blocks=[], done=False, changes=changes)
        session.messages.append(assistant)
        session.changes = changes
        try:
            async for block in session.backend.ask(prompt, image_paths=image_paths):
                append_block(assistant, block)
                if self._is_current(session):
                    self._transcript.render_messages(session.messages)
            _finish(assistant, stopped=session.stopping)
            if self._is_current(session):
                self._transcript.render_messages(session.messages)
                self._transcript.flush_now()
            session_id = self._live_session_id(session)
            if session_id is not None:
                AgentSessionMeta().set_sciqlop_version(
                    session.backend.display_name, session_id, _SCIQLop_VERSION)
            end = TurnEnd.STOPPED if session.stopping else TurnEnd.DONE
            self._tell(session, None)
            self._say(session, "Stopped." if session.stopping else "Ready.")
            if self._is_current(session):
                # An ACP agent announces its slash commands once the turn has opened its session.
                self._spawn(self._refresh_completions_then_usage())
        except asyncio.CancelledError:
            end = TurnEnd.STOPPED
            _finish(assistant, stopped=True)
            if self._is_current(session):
                self._transcript.render_messages(session.messages)
            self._say(session, "Stopped.")
            raise
        except Exception as e:
            log.error("%s failed to answer", session.agent, exc_info=True)
            assistant.done = True
            session.messages.append(
                ChatMessage(role="error", blocks=[TextBlock(text=_error_text(e))], done=True, retry=True))
            if self._is_current(session):
                self._transcript.render_messages(session.messages)
            self._say(session, "")
            if isinstance(e, SignInNeeded):
                self._offer_sign_in(session)
        finally:
            session.turn = None
            session.changes = None
            session_id = self._live_session_id(session)
            if session_id is not None:
                self._conversations.identify(session.agent, session_id, session.conversation)
            self._requests.dismiss(session)
            self._turn_ended(session, end)

    def _on_try_again(self) -> None:
        session = self._sessions.get(self._current)
        if session is not None:
            self._try_again(session)

    def _try_again(self, session: _AgentSession) -> None:
        """Ask the last question again, in place of its failed answer. Messages that wait come after it."""
        if session not in self._open or session.running or session.load is not None:
            return
        messages = session.messages
        if not messages or not messages[-1].retry:
            return
        changes = None  # the new answer goes on from the panels as the failed one left them
        while messages and messages[-1].role != "user":
            changes = messages.pop().changes or changes
        self._answer(session, _sent_message(messages[-1]), changes)

    def _on_undo(self, answer: ChatMessage) -> None:
        told, doubtful = answer.changes.summary(), answer.changes.maybe_the_users()
        if doubtful and not self._removes_anyway(doubtful):
            return
        answer.not_undone = "; ".join(answer.changes.undo())
        answer.undone = told
        self._transcript.render_messages(self._sessions[self._current].messages)
        self._transcript.flush_now()

    def _removes_anyway(self, doubtful: str) -> bool:
        return QMessageBox.question(
            self, "Undo",
            f"Undo also removes {doubtful}. This came while the agent's code was running, so it may be yours. Remove it?"
        ) == QMessageBox.StandardButton.Yes

    def _turn_ended(self, session: _AgentSession, end: TurnEnd) -> None:
        conversation = session.conversation
        conversation.paused = end is not TurnEnd.DONE and bool(conversation.queue)
        session.idle_since = time.monotonic()
        self._offer_send()
        if session.agent in self._lists.agents():
            self._refresh_list(session.agent)  # a new conversation reaches the disk with its first answer
        if end is TurnEnd.DONE and conversation.queue:
            self._send_next(session)
            return
        if self._is_current(session):
            self._refresh_queue()
        if end is not TurnEnd.STOPPED and not self._looked_at(session):
            session.news = SessionState.WAITING if end is TurnEnd.FAILED else SessionState.UNREAD
        self._refresh_tabs()
        if end is TurnEnd.DONE:
            self._alert(session, "has answered", needs_user=False)
        elif end is TurnEnd.FAILED:
            self._alert(session, "needs you" if session.notice is not None else "could not answer", needs_user=True)

    def _looked_at(self, session: _AgentSession) -> bool:
        return self._is_current(session) and self.isVisible()

    # --------------------------------------- telling the user who looks elsewhere

    def _alert(self, session: _AgentSession, what: str, needs_user: bool, chat_says_it: bool = False) -> None:
        """*chat_says_it*: an open chat has a line about it, whichever conversation it shows."""
        choice = AgentChatSettings().notifications
        if session not in self._open or choice == "Never" or not (needs_user or choice == "Every answer"):
            return
        said = f"{session.agent} {what}", self._name(session)
        if not _sciqlop_is_active():
            if self._desktop is None:
                self._desktop = desktop_notices(self)
            self._desktop.tell(*said, lambda: self._come_to(session))
        elif (not self._looked_at(session) and not (chat_says_it and self.isVisible())
              and isinstance(self._main_window, QMainWindow)):
            if self._alert_card is None:
                self._alert_card = AlertCard(self._main_window)
                self._alert_card.open_requested.connect(lambda: self._come_to(self._alerted))
            self._alerted = session
            self._alert_card.tell(*said)

    def _come_to(self, session: Optional[_AgentSession]) -> None:
        if not shiboken6.isValid(self):
            return
        window = self.window() if self._main_window is None else self._main_window
        if window.isMinimized():
            window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.raise_()
        window.activateWindow()
        _reveal_panel(self._main_window)
        if session is not None:
            self._bring_up(session)

    def _is_current(self, session: _AgentSession) -> bool:
        return (
            self._current is not None
            and self._sessions.get(self._current) is session
        )

    def _on_stop(self) -> None:
        session = self._sessions.get(self._current)
        if session is not None and session.running:
            self._stop(session)

    def _stop(self, session: _AgentSession) -> None:
        turn = session.turn
        self._ask_to_stop(session)
        self._spawn(self._replaced_if_deaf(session, turn))

    def _ask_to_stop(self, session: _AgentSession) -> None:
        session.stopping = True
        self._requests.dismiss(session)
        self._spawn(session.backend.cancel())

    @staticmethod
    async def _ended_when_asked(turn: asyncio.Task) -> bool:
        """False for an agent that had to be cut short."""
        await asyncio.wait({turn}, timeout=_STOP_GRACE_S)
        if turn.done():
            return True
        turn.cancel()
        await asyncio.wait({turn})
        return False

    async def _replaced_if_deaf(self, session: _AgentSession, turn: asyncio.Task) -> None:
        """What a deaf agent still says would land in the next answer."""
        if await self._ended_when_asked(turn) or session not in self._open or not session.backend.supports_sessions:
            return
        deaf = session.backend
        self._renew_program(session)
        self._close_backend(deaf)
        if self._is_current(session):
            self._bind_to_session(session)

    def _send_unless_on_hold(self, session: _AgentSession) -> None:
        if session.conversation.queue and not session.conversation.paused:
            self._send_next(session)

    def _offer_send(self) -> None:
        session = self._sessions.get(self._current)
        answering = session is not None and session.running
        self._composer.show_answering(answering)

    async def _confirm_tool_call(
            self, session: _AgentSession, tool_name: str, tool_input: dict, sciqlop_tool: bool) -> bool:
        allowed = session.conversation.allowed
        if session.stopping:
            return False
        if sciqlop_tool and tool_name in allowed:
            return True
        shown = with_cell_code(tool_name, tool_input or {})
        self._alert(session, "needs you", needs_user=True, chat_says_it=True)
        answer = await self._requests.ask(session, Permission(tool_name, shown, sciqlop_tool))
        if answer is Answer.ONCE:
            session.approved_cells.add(tool_name, tool_input or {}, shown)
        if answer is Answer.CONVERSATION:
            allowed.add(tool_name)
        return answer in (Answer.ONCE, Answer.CONVERSATION)

    async def _ask_question(self, session: _AgentSession, questions: list) -> dict:
        self._alert(session, "needs you", needs_user=True, chat_says_it=True)
        return await self._requests.ask(session, Questions(questions)) or {}

    def _show_requests(self) -> None:
        if not shiboken6.isValid(self):
            return
        shown = self._sessions.get(self._current)
        elsewhere = self._requests.others(shown)
        self._request_area.set_requests(
            self._requests.of(shown), elsewhere, _title(elsewhere[0].owner) if elsewhere else "")
        self._session_panel.set_marks(self._running_ids(), self._waiting_ids())
        self._refresh_tabs()
        self._notify_outside()

    def _notify_outside(self) -> None:
        """While the chat is folded away, SciQLop's status bar says who waits."""
        waiting = self._requests.waiting()
        if self._main_window is None or not hasattr(self._main_window, "statusBar"):
            return
        if self._outside_notice is None:
            if not waiting:
                return
            self._outside_notice = QPushButton(self._main_window)
            self._outside_notice.setToolTip("Open the chat")
            self._outside_notice.clicked.connect(self._on_outside_notice)
            self._main_window.statusBar().addPermanentWidget(self._outside_notice)
        if waiting:
            self._outside_notice.setText(f"{waiting[0].owner.agent} is waiting for you")
        self._outside_notice.setVisible(bool(waiting) and not self.isVisible())

    def _on_outside_notice(self) -> None:
        waiting = self._requests.waiting()
        _reveal_panel(self._main_window)
        if waiting:
            self._bring_up(waiting[0].owner)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self, self._list_the_others)  # the panel is drawn first
        if self._current in self._sessions:
            self._sessions[self._current].news = None
        self._refresh_tabs()
        self._notify_outside()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._notify_outside()

    def _waiting_ids(self) -> set:
        asking = {(r.owner.agent, self._live_session_id(r.owner)) for r in self._requests.waiting()}
        return asking | {(agent, each) for agent in self._agents.values() for each in self._conversations.on_hold(agent)}

    def _bring_up(self, session: _AgentSession) -> None:
        if session in self._open and not self._is_current(session):
            self._show(session)

    def _on_export(self) -> None:
        if self._current is None:
            return
        messages = self._sessions[self._current].messages
        if not messages:
            QMessageBox.information(self, "Export the conversation", "Nothing to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export the conversation", f"{self._current}.md", "Markdown (*.md)")
        if not path:
            return
        from .chat.export_md import transcript_to_markdown
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(transcript_to_markdown(messages, title=self._current, assistant=self._current))
        except OSError as e:
            from SciQLop.core.ui.failure_dialog import show_failure
            show_failure(self, "Export failed", f"Could not save the transcript to {path}.", e)

    async def _refresh_completions_then_usage(self) -> None:
        """Ask for usage only after the backend has had a reason to connect.

        `list_slash_commands` is what first brings the SDK client up, and a
        backend can only report context once connected. Spawning both at bind
        let the usage refresh win the race and report nothing, leaving the strip
        blank until the first turn finished.
        """
        await self._refresh_completions()
        await self._usage_refresher.refresh()

    async def _refresh_completions(self) -> None:
        if self._current is None:
            return
        backend = self._sessions[self._current].backend
        try:
            cmds = await backend.list_slash_commands()
        except Exception:
            cmds = []
        self._suggestions.set_commands(cmds)

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.ensure_future(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._retire_task)
        return task

    def _retire_task(self, task: asyncio.Task) -> None:
        """Drop the strong reference and consume the task's exception.

        Background tasks are fire-and-forget (effort/model pushes, usage
        refreshes); an unretrieved exception would only surface as a bare
        "Task exception was never retrieved" at GC time.
        """
        self._bg_tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            log.error("agent chat background task failed: %r", error)

    def closeEvent(self, event):
        # Continuations touch widgets (settings popup, info strip, breakdown
        # popup); once the dock is gone those are deleted C++ objects and any
        # late write raises RuntimeError from Shiboken.
        for task in list(self._bg_tasks):
            task.cancel()
        shutil.rmtree(self._tempdir, ignore_errors=True)
        super().closeEvent(event)


_DOCK_ATTR = "_sciqlop_agent_dock"
_UI_READY_ATTR = "_sciqlop_agent_ui_ready"
_DOCK_TITLE = "Agents"


async def close_agent_backends(main_window) -> None:
    dock = getattr(main_window, _DOCK_ATTR, None)
    if dock is not None:
        await dock.close_backends()


def ensure_agent_dock(main_window) -> AgentChatDock:
    """Return the single shared agent chat dock, creating it and registering
    its whole UI (docked panel, toolbar button, Tools-menu entry) on first
    call.

    Backend plugins (sciqlop_claude, sciqlop_albert, sciqlop_copilot,
    sciqlop_opencode, …) must only ``register_agent_backend(...)`` and call
    this — they must NOT register any UI themselves. The chat UI is central
    and owned by core, so it appears exactly once no matter how many backends
    are installed.
    """
    dock = getattr(main_window, _DOCK_ATTR, None)
    if dock is None:
        dock = AgentChatDock(main_window=main_window)
        setattr(main_window, _DOCK_ATTR, dock)
    else:
        dock.refresh_backends()
    _register_agent_ui(main_window, dock)
    return dock


def current_agent_backend(main_window) -> Optional[str]:
    """The agent the chat panel has selected, or None without a panel."""
    dock = getattr(main_window, _DOCK_ATTR, None)
    return dock._current if dock is not None else None


def draft_agent_conversation(main_window, prompt: str, backend: Optional[str] = None) -> bool:
    """Reveal the agent panel with *prompt* ready to send in a fresh session,
    on *backend* if given. False when no backend plugin ever created the dock."""
    dock = getattr(main_window, _DOCK_ATTR, None)
    if dock is None:
        return False
    _reveal_panel(main_window)
    dock.draft_conversation(prompt, backend)
    return True


def name_in_chat(main_window, things: List[Suggestion]) -> bool:
    """Reveal the agent panel with *things* named in the input box. False when there is no agent to ask."""
    if current_agent_backend(main_window) is None:
        return False
    _reveal_panel(main_window)
    getattr(main_window, _DOCK_ATTR)._input.add_names(things)
    return True


def _reveal_panel(main_window) -> None:
    _reveal_dock(main_window, _DOCK_TITLE)


def _sciqlop_is_active() -> bool:
    return QApplication.applicationState() == Qt.ApplicationState.ApplicationActive


def _set_write_mode(backend, mode: AgentWriteMode) -> None:
    if hasattr(backend, "set_write_mode"):
        backend.set_write_mode(mode)
    elif hasattr(backend, "set_allow_writes"):  # older plugins
        backend.set_allow_writes(mode != AgentWriteMode.NONE)


def _forbid_writes(backend) -> None:
    """For a program that is let go: it no longer follows the mode the user picks."""
    try:
        _set_write_mode(backend, AgentWriteMode.NONE)
    except Exception as error:
        log.warning("%s could not be told to stop writing: %r", backend, error)


def _reveal_dock(main_window, title: str) -> None:
    dock_manager = getattr(main_window, "dock_manager", None)
    dock_widget = dock_manager.findDockWidget(title) if dock_manager else None
    if dock_widget is not None:
        dock_widget.toggleView(True)


def _register_agent_ui(main_window, dock) -> None:
    """Register the shared chat UI exactly once, idempotently across repeated
    ``ensure_agent_dock`` calls from every installed backend plugin."""
    if getattr(main_window, _UI_READY_ATTR, False):
        return
    if _dock_agent_panel(main_window, dock) is None:
        return
    setattr(main_window, _UI_READY_ATTR, True)


def _dock_agent_panel(main_window, dock):
    """Add the chat panel as a left auto-hide side panel — wired exactly like
    the product tree, catalogs, settings and plot-properties panels (a left
    sidebar tab plus a View-menu toggle). The ``assistant`` window icon set on
    the panel becomes the tab icon."""
    from SciQLop.core.extensions import owned_by
    dock_manager = getattr(main_window, "dock_manager", None)
    if dock_manager is None:
        return None
    with owned_by("sciqlop"):  # shared by every backend: withdrawing the one that created it must not close it
        main_window.add_side_pan(dock)
    return dock_manager.findDockWidget(_DOCK_TITLE)
