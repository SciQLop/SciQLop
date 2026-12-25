"""The conversation, drawn by a web page: markdown, highlighted code, LaTeX
math, and what the agent did."""
from __future__ import annotations

import json
import os
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from SciQLop.core.web_channel_page import WebChannelPage

from .code_runs import CodeRuns, Run
from .links import open_link
from .messages import DEFAULT_ROLE_LABELS, ChatMessage
from .render_model import find_code, last_change, message_text, transcript_model
from .starters import Starter

_RENDER_INTERVAL_MS = 80


class TranscriptBridge(QObject):
    """QWebChannel-exposed backend. Owns none of the state: it reads and
    mutates it on the `WebTranscriptView` that created it, so Python stays
    the single source of truth rather than the DOM."""

    transcript_changed = Signal(str)

    def __init__(self, view: "WebTranscriptView", parent: Optional[QObject] = None):
        super().__init__(parent)
        self._view = view

    @Slot(str, bool)
    def set_open(self, part_id: str, is_open: bool) -> None:
        self._view._set_open(part_id, is_open)

    @Slot(int)
    def copy_message(self, index: int) -> None:
        self._view._copy_message(index)

    @Slot(str)
    def copy_code(self, code_id: str) -> None:
        self._view._copy_code(code_id)

    @Slot(str)
    def run_code(self, code_id: str) -> None:
        self._view._run_code(code_id)

    @Slot(str)
    def code_to_notebook(self, code_id: str) -> None:
        self._view._code_to_notebook(code_id)

    @Slot(int)
    def pick_starter(self, index: int) -> None:
        self._view._pick_starter(index)

    @Slot(int)
    def undo(self, index: int) -> None:
        self._view._undo(index)

    @Slot()
    def try_again(self) -> None:
        self._view.retry_requested.emit()

    @Slot(str)
    def open_link(self, url: str) -> None:
        refusal = open_link(url)
        if refusal:
            self._view.link_refused.emit(refusal)

    @Slot(result=str)
    def current_state(self) -> str:
        return self._view._model_json()


class WebTranscriptView(WebChannelPage):
    link_refused = Signal(str)
    retry_requested = Signal()
    notebook_requested = Signal(str)     # this code
    starter_picked = Signal(object)      # a Starter
    undo_requested = Signal(object)      # the ChatMessage whose changes to take back
    resources_dir = os.path.join(os.path.dirname(__file__), "..", "resources", "web")
    template_name = "transcript.html.j2"
    allows_remote_content = False
    without_browser_text = (
        "The conversation can't be shown: it needs the embedded browser, and SciQLop was started "
        "without it (--no-webengine).")

    def __init__(self, parent=None, kernel: Callable[[], object] = lambda: None):
        self._role_labels: Dict[str, str] = dict(DEFAULT_ROLE_LABELS)
        self._last_messages: List[ChatMessage] = []
        self._pending_messages: Optional[List[ChatMessage]] = None
        self._opened: Dict[str, bool] = {}
        self._starters: List[Starter] = []
        super().__init__("Agent Transcript", parent)
        if self._view is not None:
            self._refuse_drops()
            self._view.loadFinished.connect(self._refuse_drops)  # a reload may bring a new inner widget
        self._runs = CodeRuns(kernel, self)
        self._runs.changed.connect(self._redraw)
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(_RENDER_INTERVAL_MS)
        self._render_timer.timeout.connect(self._flush)

    def _create_backend(self) -> QObject:
        return TranscriptBridge(self)

    def _refuse_drops(self, _loaded: bool = True) -> None:
        """The pane around takes them: a page would open a dropped file in place of the conversation."""
        for widget in (self._view, *self._view.findChildren(QWidget)):
            widget.setAcceptDrops(False)

    def set_assistant_label(self, label: str) -> None:
        self._role_labels["assistant"] = label or "Assistant"

    def render_messages(self, messages: List[ChatMessage]) -> None:
        self._pending_messages = messages
        if not self._render_timer.isActive():
            self._render_timer.start()

    def flush_now(self) -> None:
        self._render_timer.stop()
        self._flush()

    def _flush(self) -> None:
        if self._pending_messages is None:
            return
        self._last_messages = self._pending_messages
        self._pending_messages = None
        self.backend.transcript_changed.emit(self._model_json())

    def _copy_message(self, index: int) -> None:
        if 0 <= index < len(self._last_messages):
            QGuiApplication.clipboard().setText(message_text(self._last_messages[index]))

    def _copy_code(self, code_id: str) -> None:
        block = find_code(self._last_messages, code_id)
        if block is not None:
            QGuiApplication.clipboard().setText(block.code)

    def _undo(self, index: int) -> None:
        last = last_change(self._last_messages)
        if last is not None and 0 <= index < len(self._last_messages) and self._last_messages[index] is last:
            self.undo_requested.emit(last)

    def _run_code(self, code_id: str) -> None:
        block = find_code(self._last_messages, code_id)
        if block is not None and block.is_python:
            self._runs.toggle(code_id, block.code)

    def _code_to_notebook(self, code_id: str) -> None:
        block = find_code(self._last_messages, code_id)
        if block is not None and block.is_python:
            self.notebook_requested.emit(block.code)

    def set_starters(self, starters: List[Starter]) -> None:
        if starters != self._starters:
            self._starters = starters
            self._redraw()

    def _pick_starter(self, index: int) -> None:
        if 0 <= index < len(self._starters):
            self.starter_picked.emit(self._starters[index])

    def _set_open(self, part_id: str, is_open: bool) -> None:
        self._opened[part_id] = is_open
        self._redraw()

    def _redraw(self) -> None:
        if self._pending_messages is None:
            self._pending_messages = self._last_messages
        self.flush_now()

    def _model_json(self) -> str:
        messages = transcript_model(
            self._last_messages, opened=self._opened, role_labels=self._role_labels, run_of=self._run_of)
        return json.dumps({"messages": messages,
                           "starters": [] if messages else [starter.label for starter in self._starters]})

    def _run_of(self, code_id: str) -> Optional[Run]:
        return self._runs.of(code_id)
