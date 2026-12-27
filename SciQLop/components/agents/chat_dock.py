"""Generic multi-backend chat dock."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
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
from .chat.references import with_note, without_note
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
from .chat.sessions_view import grouped_sessions, all_groups, all_tags, claimed_ids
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
    left: Optional[tuple] = None  # (resume_id, conversation) the agent still has open during a load
    conversation: Conversation = field(default_factory=Conversation)
    notice: Optional[Notice] = None  # what the user has to do before this agent can answer

    @property
    def running(self) -> bool:
        return self.turn is not None and not self.turn.done()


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


class AgentChatDock(QWidget):
    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Agents")
        self.setWindowIcon(get_icon("assistant"))
        self._main_window = main_window
        self._contributions_pending = False
        self._tempdir = Path(tempfile.mkdtemp(prefix="sciqlop_agents_"))
        self._sessions: Dict[str, _AgentSession] = {}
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
        # Conversations off screen that are still answering; each is closed once its answer lands.
        self._background: List[_AgentSession] = []
        self._conversations = Conversations()
        self._requests = Requests(self._show_requests)
        self._outside_notice: Optional[QPushButton] = None
        self._program_updates = ProgramUpdates(self._spawn, self._refresh_notice, self._on_program_updated)
        self._conversation = Conversation()  # the one the input box belongs to
        self._bg_tasks: set[asyncio.Task] = set()
        self._breakdown_popup: Optional[ContextBreakdownPopup] = None
        self._loop = asyncio.get_event_loop()
        self._usage_refresher = UsageRefresher(
            self._current_backend, self._apply_usage_snapshot)

        self._build_ui()
        self.refresh_backends()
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
        for session in self._sessions.values():
            session.stale = True
        session = self._sessions.get(self._current)
        if session is not None and not session.messages and not session.running:
            self._rebuild_current_session()

    def _rebuild_current_session(self) -> None:
        self._forget_session(self._current)
        self._use_agent(self._current)

    def _forget_session(self, name: str) -> None:
        self._retire(self._sessions.pop(name))

    def _retire(self, session: _AgentSession) -> None:
        """A conversation leaves the screen: one still answering finishes in the background."""
        self._abandon_load(session)
        if session.running:
            self._background.append(session)
        else:
            self._close_backend(session.backend)

    def _show(self, session: _AgentSession) -> None:
        """Put a background conversation back on screen, in place of the one shown for its agent."""
        self._background.remove(session)
        self._retire(self._sessions.pop(session.agent))
        self._sessions[session.agent] = session
        self._bind_to_session(session)

    def _agent_sessions(self, agent: Optional[str]) -> List[_AgentSession]:
        shown = self._sessions.get(agent)
        return ([shown] if shown else []) + [s for s in self._background if s.agent == agent]

    def _running_ids(self) -> set:
        return {self._live_session_id(s) for s in self._agent_sessions(self._current) if s.running} - {None}

    def _close_backend(self, backend) -> None:
        """Best effort, on the event loop: a connected backend's loop tasks keep it, and its agent process,
        alive after the dock lets go of it. `_disconnect` is the teardown of backends written before the
        optional `aclose` (sciqlop_claude)."""
        self._spawn(self._closed(backend))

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
        live = [*self._sessions.values(), *self._background]
        for session in live:
            session.stopping = True  # an answer that ends now must not send the next message
        self._conversation.draft = self._input.payload()
        self._input.remember(unsent_texts(
            {self._conversation, *self._conversations.all(), *(s.conversation for s in live)}))
        await asyncio.gather(*(self._closed(session.backend) for session in live))

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._header = ConversationHeader(self)
        self._header.new_requested.connect(self._on_reset)
        self._header.rename_requested.connect(self._on_title_rename)
        self._header.export_requested.connect(self._on_export)
        self._header.settings_requested.connect(self._open_chat_settings)
        layout.addWidget(self._header)

        self._notice = QWidget(self)
        notice_row = QHBoxLayout(self._notice)
        notice_row.setContentsMargins(0, 0, 0, 0)
        self._notice_label = QLabel(self._notice)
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
        self._session_panel.session_selected.connect(lambda _id: self._side_list.fold())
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
        if self._current in names:
            return
        if not names:
            self._current = None
            return
        self._use_agent(self._agents.value)

    def _drop_stale_sessions(self) -> None:
        """Forget sessions whose backend was withdrawn, or replaced while not in use, so the next
        selection builds one from the current factory. The live session survives a replacement; a withdrawn
        backend's answers are cancelled, its code is going away."""
        for session in [*self._sessions.values(), *self._background]:
            if session.agent not in AGENT_BACKENDS and session.running:
                session.turn.cancel()
        for name in [n for n, s in self._sessions.items() if self._is_stale(n, s)]:
            self._forget_session(name)

    def _is_stale(self, name: str, session: _AgentSession) -> bool:
        if name not in AGENT_BACKENDS:
            return True
        return name != self._current and AGENT_BACKENDS.get(name) != session.source

    def _list_agents(self) -> List[str]:
        names = available_backends()
        self._agents.set_entries([(name, name) for name in names], self._preferred_backend(names) if names else None)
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
        self._header.list_button.setEnabled(usable and self._current_supports_sessions())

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
        signed_out = getattr(session.backend, "signed_out", None)
        if session.notice is None and signed_out is not None and signed_out():
            self._offer_sign_in(session)
        else:
            self._tell(session, session.notice)

    def _offer_sign_in(self, session: _AgentSession) -> None:
        self._tell(session, Notice(
            f"{session.agent} needs you to sign in.", "Sign in", lambda: self._sign_in(session)))

    def _sign_in(self, session: _AgentSession) -> None:
        signing_in = self._spawn(self._signing_in(session))
        self._tell(session, Notice(
            f"Finish signing in to {session.agent} in your browser.", "Cancel", signing_in.cancel))

    async def _signing_in(self, session: _AgentSession) -> None:
        try:
            await session.backend.sign_in()
        except asyncio.CancelledError:
            self._offer_sign_in(session)
            raise
        except Exception as error:
            log.error("signing in to %s failed", session.agent, exc_info=error)
            self._tell(session, Notice(f"Signing in to {session.agent} failed: {_error_text(error)}", "Try again",
                                       lambda: self._sign_in(session)))
            return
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

    def _open_chat_settings(self) -> None:
        panel = getattr(self._main_window, "settings_panel", None)
        if panel is not None:
            _reveal_dock(self._main_window, panel.windowTitle())
            panel.show_category(AgentChatSettings.category, AgentChatSettings.subcategory)

    def _on_title_rename(self) -> None:
        session_id = self._live_session_id(self._sessions.get(self._current))
        if session_id is not None:
            self._on_session_rename(session_id)

    def _refresh_title(self) -> None:
        session = self._sessions.get(self._current)
        if session is None:
            self._header.set_title("", can_rename=False)
            return
        session_id = self._live_session_id(session)
        named = AgentSessionMeta().get(session.backend.display_name, session_id).name if session_id else ""
        self._header.set_title(named or _title(session), can_rename=session_id is not None)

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
        try:
            session = self._sessions.get(name) or self._create_session(name)
        except ToolMissing as missing:
            # `missing` is unbound once the except block ends.
            tool, installed = missing.tool, getattr(missing, "installed", None)
            self._show_backend_failure(name, missing)
            # Declining the offer below leaves this button as the way back to it.
            self._show_notice(f"{name} needs {tool.package} in this workspace.", "Install…",
                              lambda: self._install_then_retry(name, tool, installed))
            # Deferred: this also runs while the dock is first built, which must not block on a dialog.
            QTimer.singleShot(0, lambda: self._install_then_retry(name, tool, installed))
            return
        except Exception as error:
            self._show_backend_failure(name, error)
            return
        if self._current is None:
            self._set_status("")
        self._current = name
        with AgentChatSettings() as cfg:
            cfg.last_backend = name
        self._sessions[name] = session
        self._set_enabled()
        self._bind_to_session(session)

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
        message = f"{name} could not start: {error}" if str(error) else f"{name} could not start ({type(error).__name__})"
        self._set_empty(message)
        self._set_status(message)
        self._show_notice("", "Try again", lambda: self._use_agent(name))

    def _create_session(self, name: str) -> _AgentSession:
        be_tempdir = self._tempdir / name / "tool_images"
        be_tempdir.mkdir(parents=True, exist_ok=True)
        session: Optional[_AgentSession] = None  # bound below; the callbacks need to know who asks
        approved_cells = ApprovedCells(lambda tool: self._write_mode == AgentWriteMode.YOLO or (
            session is not None and tool in map(bare_name, session.conversation.allowed)))

        async def confirm(tool_name: str, tool_input: dict, *, sciqlop_tool: bool = False) -> bool:
            return await self._confirm_tool_call(session, tool_name, tool_input, sciqlop_tool)

        async def ask_question(questions: list) -> dict:
            return await self._ask_question(session, questions)

        # Publish before the backend exists: the CLI agents read AGENTS.md when
        # they create a session, not when they answer a prompt.
        guidance = load_guidance(current_workspace_dir())
        ctx = BackendContext(
            main_window=self._main_window,
            tools=recorded(approved_cells.guarded(build_sciqlop_tools(self._main_window)),
                           lambda: session.changes if session else None),
            tempdir=be_tempdir,
            confirm_cb=confirm,
            write_mode=self._write_mode,
            ask_question_cb=ask_question,
            guidance=guidance,
        )
        backend = create_backend(name, ctx)
        source = AGENT_BACKENDS.get(name) if name in AGENT_BACKENDS else None
        session = _AgentSession(
            backend=backend, source=source, agent=name, conversation=self._conversations.of(name, None),
            approved_cells=approved_cells)
        return session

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
        self._spawn(self._prepare_session(be))
        self._populate_session_list(be)
        self._transcript.render_messages(session.messages)
        self._transcript.flush_now()
        self._offer_starters()
        self._set_running(session.running)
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
        if not self._conversations.reachable(left):
            self._input.remember(unsent_texts([left]))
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

    async def _prepare_session(self, backend) -> None:
        """Settle effort, then connect, then read usage — strictly in order.

        Effort can only be applied when the SDK client is created, so applying
        it drops any existing client. Run concurrently with the connect step
        that populates the strip, that teardown races the very connection the
        usage read depends on: the client comes up for the slash commands, the
        effort push tears it down, and the read finds nothing. Ordering the
        three removes the race rather than papering over it.
        """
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

    def _populate_session_list(self, backend: AgentBackend) -> None:
        self._side_list.set_available(backend.supports_sessions)
        self._header.list_button.setEnabled(backend.supports_sessions)
        self._refresh_title()
        if not backend.supports_sessions:
            self._session_panel.set_groups([])
            return
        current_id = self._live_session_id(self._sessions.get(self._current))
        entries = self._list_sessions(backend)
        self._archive_claimed(backend, entries)
        groups = grouped_sessions(entries, AgentSessionMeta(),
                                  backend.display_name, self._session_filter,
                                  recent_limit=AgentChatSettings().recent_sessions)
        self._session_panel.set_groups(groups, current_id, can_delete=deletes_sessions(backend),
                                       running_ids=self._running_ids(),
                                       waiting_ids=self._waiting_ids())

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
        for session in [*self._sessions.values(), *self._background]:
            backend = session.backend
            if hasattr(backend, "set_write_mode"):
                backend.set_write_mode(mode)
            elif hasattr(backend, "set_allow_writes"):
                # Older plugins: keep binary compatibility.
                backend.set_allow_writes(mode != AgentWriteMode.NONE)
        with AgentChatSettings() as cfg:
            cfg.write_mode = mode

    def _on_reset(self) -> None:
        if self._current is None:
            return
        session = self._sessions[self._current]
        if session.running and not session.backend.supports_sessions:
            if not self._stop_answer_for_new_session(session):
                return
        if self._needs_new_backend(session) or session.running:
            self._rebuild_current_session()
            return
        self._spawn(self._reset_backend(self._clear_session()))

    def _stop_answer_for_new_session(self, session: _AgentSession) -> bool:
        """An agent without a session list could never show this answer again, yet it would keep using
        tools out of sight: stop it, or stay."""
        if QMessageBox.question(
                self, NEW_CONVERSATION,
                f"{session.agent} is still answering, and this answer cannot be reopened later. "
                "Stop it and start a new conversation?"
        ) != QMessageBox.StandardButton.Yes:
            return False
        self._stop(session)
        return True

    def _needs_new_backend(self, session: _AgentSession) -> bool:
        """Tools or skills changed since it was built, or its backend was replaced (kept alive while in use)."""
        return session.stale or AGENT_BACKENDS.find(self._current) != session.source

    def draft_conversation(self, prompt: str, backend: Optional[str] = None) -> None:
        """Open a fresh session with *prompt* in the input box, unsent, for
        flows SciQLop prepares on the user's behalf (the crash report): the
        user still picks the model, edits the prompt and sends it. *backend*
        switches to that agent first; None keeps the current one."""
        if backend is not None:
            self._select_backend(backend)
        if self._current is None:
            return
        self._on_reset()
        self._input.remember([self._input.payload().text])
        self._input.set_payload(Message(prompt))
        self._input.setFocus()

    def _select_backend(self, name: str) -> None:
        self._agents.select(name)

    def _clear_session(self) -> _AgentSession:
        session = self._sessions[self._current]
        self._abandon_load(session)
        session.messages = []
        session.resume_id = None
        session.conversation = self._conversations.of(session.agent, None)
        self._show_conversation(session.conversation)
        self._transcript.render_messages(session.messages)
        self._offer_starters()
        self._refresh_title()
        return session

    async def _reset_backend(self, session: _AgentSession) -> None:
        await session.backend.reset()
        self._populate_session_list(session.backend)

    def _on_session_selected(self, session_id: str) -> None:
        if self._current is None:
            return
        answering = self._background_session(session_id)
        if answering is not None:
            self._show(answering)
            return
        session = self._sessions[self._current]
        if not session.backend.supports_sessions or session_id == session.resume_id:
            return
        if session.load is not None:
            self._abandon_load(session)
            if session_id == session.resume_id:
                self._show_conversation(session.conversation)
                self._set_status("Ready.")
                return
        if session_id == self._live_session_id(session):
            return
        if session.running:
            self._rebuild_current_session()
            session = self._sessions[self._current]
        session.left = (session.resume_id, session.conversation)
        session.resume_id = session_id
        session.conversation = self._conversations.of(session.agent, session_id)
        self._show_conversation(session.conversation)
        replay_dir = self._tempdir / self._current / "session_replay" / session_id
        shutil.rmtree(replay_dir, ignore_errors=True)
        self._refresh_title()
        self._set_status("Loading the conversation…")
        # Session replay can take seconds (it spawns an agent process). Keep it
        # off the Qt main thread so the GUI stays responsive and a later click
        # can supersede the still-running load.
        session.load = self._spawn(self._load_session(session, session_id, replay_dir))

    @staticmethod
    def _abandon_load(session: _AgentSession) -> None:
        if session.load is not None:
            session.load.cancel()
            AgentChatDock._give_back_previous(session)

    @staticmethod
    def _give_back_previous(session: _AgentSession) -> None:
        """Back to the conversation the agent still has open; what waits for the other one stays there, on hold."""
        session.load = None
        session.conversation.paused = bool(session.conversation.queue)
        session.resume_id, session.conversation = session.left

    def _load_failed(self, session: _AgentSession, error: Exception) -> None:
        self._give_back_previous(session)
        if self._is_current(session):
            self._show_conversation(session.conversation)
            self._set_status(f"This conversation could not be opened: {error}")
            self._populate_session_list(session.backend)
            self._spawn(self._refresh_completions_then_usage())

    async def _load_session(self, session: _AgentSession, session_id: str, replay_dir: Path) -> None:
        """Replay a stored conversation off the main thread, have the agent resume it, then show it."""
        try:
            messages = await self._stored_messages(session.backend, session_id, replay_dir)
            if self._is_current(session):
                self._info_bar.set_snapshot(None)  # the old session's figures are gone
            await session.backend.resume(session_id)
        except Exception as error:
            log.error("opening session %s failed: %r", session_id, error)
            self._load_failed(session, error)
            return
        session.load = None
        session.messages = _as_the_user_wrote_them(messages)
        session.version_reminder = _version_reminder(session.backend, session_id)
        if self._is_current(session):
            self._transcript.render_messages(session.messages)
            self._transcript.flush_now()
            self._refresh_title()
            self._set_status("Ready.")
            # `resume()` drops the client: without a refresh the strip would stay blank for good.
            self._spawn(self._refresh_completions_then_usage())
        self._send_unless_on_hold(session)

    async def _stored_messages(self, backend: AgentBackend, session_id: str, replay_dir: Path) -> list:
        loader = getattr(backend, "async_load_session", None)
        if loader is not None:
            return await loader(session_id, replay_dir)
        return await self._loop.run_in_executor(None, backend.load_session, session_id, replay_dir)

    def _on_session_rename(self, session_id: str) -> None:
        session = self._sessions.get(self._current)
        if session is None:
            return
        meta = AgentSessionMeta()
        current = meta.get(session.backend.display_name, session_id).name
        name, ok = QInputDialog.getText(self, "Rename the conversation", "Name:", text=current)
        if ok:
            meta.set_name(session.backend.display_name, session_id, name.strip())
            self._populate_session_list(session.backend)

    def _on_session_pin(self, session_id: str) -> None:
        session = self._sessions.get(self._current)
        if session is None:
            return
        meta = AgentSessionMeta()
        cur = meta.get(session.backend.display_name, session_id).pinned
        meta.set_pinned(session.backend.display_name, session_id, not cur)
        self._populate_session_list(session.backend)

    def _current_backend(self):
        session = self._sessions.get(self._current)
        return session.backend if session else None

    def _on_session_filter(self, text: str) -> None:
        self._session_filter = text
        be = self._current_backend()
        if be is not None:
            self._populate_session_list(be)

    def _on_session_dropped(self, session_id: str, group: str) -> None:
        be = self._current_backend()
        if be is None:
            return
        AgentSessionMeta().set_group(be.display_name, session_id, group)
        self._populate_session_list(be)

    def _on_session_move(self, session_id: str) -> None:
        be = self._current_backend()
        if be is None:
            return
        meta = AgentSessionMeta()
        groups = all_groups(self._list_sessions(be), meta, be.display_name)
        current = meta.get(be.display_name, session_id).group
        choices = groups + [""] if "" not in groups else groups
        idx = choices.index(current) if current in choices else 0
        name, ok = QInputDialog.getItem(
            self, "Move to group", "Group (blank = Ungrouped):", choices, idx, True)
        if ok:
            meta.set_group(be.display_name, session_id, name.strip())
            self._populate_session_list(be)

    def _on_session_tags(self, session_id: str) -> None:
        be = self._current_backend()
        if be is None:
            return
        meta = AgentSessionMeta()
        current = meta.get(be.display_name, session_id).tags
        known = all_tags(self._list_sessions(be), meta, be.display_name)
        text = self._prompt_tags(", ".join(current), known)
        if text is None:
            return
        tags = []
        for raw in text.split(","):
            t = raw.strip()
            if t and t not in tags:
                tags.append(t)
        meta.set_tags(be.display_name, session_id, tags)
        self._populate_session_list(be)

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
        be = self._current_backend()
        if be is None:
            return
        new, ok = QInputDialog.getText(self, "Rename group", "New name:", text=old)
        if ok:
            AgentSessionMeta().rename_group(be.display_name, old, new.strip())
            self._populate_session_list(be)

    def _on_group_delete(self, group: str) -> None:
        be = self._current_backend()
        if be is None:
            return
        if QMessageBox.question(
                self, "Delete group",
                f"Ungroup all conversations of '{group}'? They are kept."
        ) == QMessageBox.StandardButton.Yes:
            AgentSessionMeta().delete_group(be.display_name, group)
            self._populate_session_list(be)

    def _on_session_delete(self, session_id: str) -> None:
        be = self._current_backend()
        if be is None:
            return
        if not deletes_sessions(be):
            self._set_status(f"{be.display_name} can't delete conversations")
            return
        session = self._sessions.get(self._current)
        if session_id in (session.resume_id, self._live_session_id(session)):
            self._set_status("The conversation you are in can't be deleted")
            return
        if session_id in self._running_ids():
            self._set_status("A conversation that is still being answered can't be deleted")
            return
        name = AgentSessionMeta().get(be.display_name, session_id).name or session_id
        if QMessageBox.question(
                self, "Delete the conversation",
                f"Delete '{name}' for good? It can't be "
                "recovered."
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            be.delete_session(session_id)
        except Exception as error:
            log.warning("deleting session %s failed: %r", session_id, error)
        AgentSessionMeta().forget(be.display_name, session_id)
        self._conversations.forget(self._current, session_id)
        self._populate_session_list(be)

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

    def _list_sessions(self, backend: AgentBackend):
        """Session listing is auxiliary: a backend whose CLI is not installed
        yet raises here (its acp_command() raises until then), and degrading to
        an empty list must never break the caller — least of all the bind that
        carries the on_activated install offer."""
        try:
            return backend.list_sessions()
        except Exception as error:
            log.warning("listing sessions failed: %r", error)
            return []

    def _archive_claimed(self, backend: AgentBackend, entries) -> None:
        """Ask the backend to keep the sessions the user claimed. Best effort:
        a failure here must never break rendering the list."""
        archive = getattr(backend, "archive_sessions", None)
        if archive is None:
            return
        try:
            archive(claimed_ids(entries, AgentSessionMeta(), backend.display_name))
        except Exception as error:
            log.warning("archiving sessions failed: %r", error)

    def _current_supports_sessions(self) -> bool:
        session = self._sessions.get(self._current)
        return bool(session and session.backend.supports_sessions)

    def _background_session(self, session_id: str) -> Optional[_AgentSession]:
        return next((s for s in self._background
                     if s.agent == self._current and self._live_session_id(s) == session_id), None)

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
        self._set_turn_state(session, True, "Thinking…")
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
            if self._is_current(session):
                self._set_status("Stopped." if session.stopping else "Ready.")
                # An ACP agent announces its slash commands once the turn has opened its session.
                self._spawn(self._refresh_completions_then_usage())
        except asyncio.CancelledError:
            end = TurnEnd.STOPPED
            _finish(assistant, stopped=True)
            if self._is_current(session):
                self._transcript.render_messages(session.messages)
                self._set_status("Stopped.")
            raise
        except Exception as e:
            log.error("%s failed to answer", session.agent, exc_info=True)
            assistant.done = True
            session.messages.append(
                ChatMessage(role="error", blocks=[TextBlock(text=_error_text(e))], done=True, retry=True))
            if self._is_current(session):
                self._transcript.render_messages(session.messages)
                self._set_status("")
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
        if session.running or session.load is not None:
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
        self._set_turn_state(session, False)
        self._sessions_after_turn(session)
        if end is TurnEnd.DONE and conversation.queue:
            self._send_next(session)
            return
        if self._is_current(session):
            self._refresh_queue()
        elif not self._conversations.reachable(conversation):
            self._input.remember(unsent_texts([conversation]))
        if session in self._background:
            self._background.remove(session)
            self._close_backend(session.backend)

    def _set_turn_state(self, session: _AgentSession, running: bool, status: Optional[str] = None) -> None:
        if self._is_current(session):
            self._set_running(running)
            if status is not None:
                self._set_status(status)

    def _sessions_after_turn(self, session: _AgentSession) -> None:
        """A new session reaches disk only once its first turn lands, so without
        a rebuild here the conversation in progress is missing from the panel —
        and a claimed session's archived copy would lag a turn behind."""
        if session.agent == self._current:
            self._populate_session_list(self._current_backend())  # archives as it goes
            return
        self._archive_claimed(session.backend, self._list_sessions(session.backend))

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
        session.stopping = True
        self._requests.dismiss(session)
        self._spawn(session.backend.cancel())
        self._spawn(self._end_if_ignored(session, session.turn))

    async def _end_if_ignored(self, session: _AgentSession, turn: asyncio.Task) -> None:
        await asyncio.wait({turn}, timeout=_STOP_GRACE_S)
        if turn.done():
            return
        turn.cancel()
        await asyncio.wait({turn})
        if self._sessions.get(session.agent) is session and session.backend.supports_sessions:
            self._replace_backend(session)

    def _replace_backend(self, session: _AgentSession) -> None:
        """What a deaf agent still says would land in the next answer: another one takes the conversation over."""
        shown = self._is_current(session)
        session_id = self._live_session_id(session)
        fresh = self._create_session(session.agent)
        fresh.messages = session.messages
        fresh.resume_id = session_id
        fresh.conversation = session.conversation
        fresh.model = session.model
        fresh.left = (session_id, session.conversation)
        self._close_backend(session.backend)
        self._sessions[session.agent] = fresh
        fresh.load = self._spawn(self._take_over(fresh, session_id))
        if shown:
            self._bind_to_session(fresh)

    async def _take_over(self, session: _AgentSession, session_id: Optional[str]) -> None:
        try:
            if session.model is not None:
                await session.backend.set_model(session.model)
            if session_id is not None:
                await session.backend.resume(session_id)
        except Exception as error:
            log.error("taking over conversation %s failed: %r", session_id, error)
            self._load_failed(session, error)
            return
        session.load = None
        self._send_unless_on_hold(session)

    def _send_unless_on_hold(self, session: _AgentSession) -> None:
        if session.conversation.queue and not session.conversation.paused:
            self._send_next(session)

    def _set_running(self, running: bool) -> None:
        self._offer_send()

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
        answer = await self._requests.ask(session, Permission(tool_name, shown, sciqlop_tool))
        if answer is Answer.ONCE:
            session.approved_cells.add(tool_name, tool_input or {}, shown)
        if answer is Answer.CONVERSATION:
            allowed.add(tool_name)
        return answer in (Answer.ONCE, Answer.CONVERSATION)

    async def _ask_question(self, session: _AgentSession, questions: list) -> dict:
        return await self._requests.ask(session, Questions(questions)) or {}

    def _show_requests(self) -> None:
        if not shiboken6.isValid(self):
            return
        shown = self._sessions.get(self._current)
        elsewhere = self._requests.others(shown)
        self._request_area.set_requests(
            self._requests.of(shown), elsewhere, _title(elsewhere[0].owner) if elsewhere else "")
        self._session_panel.set_marks(self._running_ids(), self._waiting_ids())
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
        self._notify_outside()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._notify_outside()

    def _waiting_ids(self) -> set:
        """The conversations of the current agent that wait for the user."""
        asking = {self._live_session_id(r.owner) for r in self._requests.waiting() if r.owner.agent == self._current}
        return (asking - {None}) | self._conversations.on_hold(self._current)

    def _bring_up(self, session: _AgentSession) -> None:
        if session.agent != self._current:
            self._agents.select(session.agent)
        if session in self._background:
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
