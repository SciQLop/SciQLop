"""The conversation, drawn by a web page: markdown, highlighted code, LaTeX
math, and what the agent did."""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from SciQLop.core.web_channel_page import WebChannelPage

from .links import open_link
from .render_model import message_text, transcript_model
from .messages import DEFAULT_ROLE_LABELS, ChatMessage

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
    resources_dir = os.path.join(os.path.dirname(__file__), "..", "resources", "web")
    template_name = "transcript.html.j2"
    allows_remote_content = False
    without_browser_text = (
        "The conversation can't be shown: it needs the embedded browser, and SciQLop was started "
        "without it (--no-webengine).")

    def __init__(self, parent=None):
        self._role_labels: Dict[str, str] = dict(DEFAULT_ROLE_LABELS)
        self._last_messages: List[ChatMessage] = []
        self._pending_messages: Optional[List[ChatMessage]] = None
        self._opened: Dict[str, bool] = {}
        super().__init__("Agent Transcript", parent)
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(_RENDER_INTERVAL_MS)
        self._render_timer.timeout.connect(self._flush)

    def _create_backend(self) -> QObject:
        return TranscriptBridge(self)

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

    def _set_open(self, part_id: str, is_open: bool) -> None:
        self._opened[part_id] = is_open
        self.render_messages(self._last_messages)
        self.flush_now()

    def _model_json(self) -> str:
        model = transcript_model(
            self._last_messages, opened=self._opened, role_labels=self._role_labels)
        return json.dumps(model)
