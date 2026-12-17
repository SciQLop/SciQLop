"""The window of one event's discussion: its messages, oldest first, and a box to write one."""
from __future__ import annotations

import asyncio
from html import escape

import shiboken6
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from .discussions import Message
from .sharing_dialog import describe

DELETE = "delete"


def _message_html(message: Message, me: str | None) -> str:
    head = f"<b>{escape(message.author)}</b> <span style='color:gray'>{message.when:%Y-%m-%d %H:%M} UTC</span>"
    if message.deleted:
        return f"<p>{head}<br><i>Deleted.</i></p>"
    if message.author == me:
        head += f" &nbsp;<a href='{DELETE}:{escape(message.id)}'>Delete</a>"
    return f"<p>{head}<br>{escape(message.text).replace(chr(10), '<br>')}</p>"


def thread_html(messages: list[Message], me: str | None) -> str:
    if not messages:
        return "<p><i>No messages yet. Write the first one below.</i></p>"
    return "".join(_message_html(m, me) for m in messages)


def confirm_delete(parent) -> bool:
    answer = QMessageBox.question(parent, "Delete message", "Delete this message? Its place in the discussion stays, "
                                  "marked as deleted.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    return answer == QMessageBox.StandardButton.Yes


class DiscussionWindow(QWidget):
    def __init__(self, discussions, session, room_id: str, event: str, title: str, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"Discussion: {title}")
        self.resize(480, 520)
        self._discussions, self._session = discussions, session
        self._room_id, self._event = room_id, event
        self._me: str | None = None
        self._shown = -1  # how many messages are shown: a changed count reloads them
        self._changing = False  # posting or deleting reloads by itself, after

        self.thread = QTextBrowser()
        self.thread.setOpenLinks(False)
        self.thread.anchorClicked.connect(self._on_link)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("Write a message. @ then a member's email mentions them.")
        self.editor.setMaximumHeight(110)
        self.mention = QToolButton(text="Mention")
        self.mention.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.mention.setMenu(QMenu(self.mention))
        self.mention.setEnabled(False)
        self.send = QPushButton("Send")
        self.send.setToolTip(f"Send ({QKeySequence('Ctrl+Return').toString(QKeySequence.SequenceFormat.NativeText)})")
        self.send.clicked.connect(lambda: asyncio.ensure_future(self.post()))
        QShortcut(QKeySequence("Ctrl+Return"), self.editor, lambda: asyncio.ensure_future(self.post()))
        self.status = QLabel()
        self.status.setWordWrap(True)

        buttons = QHBoxLayout()
        buttons.addWidget(self.mention)
        buttons.addStretch()
        buttons.addWidget(self.send)
        layout = QVBoxLayout(self)
        layout.addWidget(self.thread, 1)
        layout.addWidget(self.status)
        layout.addWidget(self.editor)
        layout.addLayout(buttons)

        discussions.counts_changed.connect(self._on_counts_changed)

    def _on_counts_changed(self, room_id: str) -> None:
        if (room_id == self._room_id and not self._changing
                and self._discussions.count(room_id, self._event) != self._shown):
            asyncio.ensure_future(self.load())

    async def open(self) -> None:
        """Who the person is and whom they can mention, then the messages."""
        self.status.setText("Loading…")
        try:
            self._me = await self._session.email()
            people = await self._discussions.people(self._room_id)
        except Exception as error:
            return self._failed("Cannot open the discussion", error)
        if not shiboken6.isValid(self):
            return
        self._fill_mentions([p for p in people if p != self._me])
        await self.load()

    def _fill_mentions(self, people: list[str]) -> None:
        menu = self.mention.menu()
        for email in people:
            menu.addAction(email, lambda e=email: self.editor.insertPlainText(f"@{e} "))
        self.mention.setEnabled(bool(people))

    async def load(self) -> None:
        try:
            messages = await self._discussions.messages(self._room_id, self._event)
        except Exception as error:
            return self._failed("Cannot read the messages", error)
        if not shiboken6.isValid(self):
            return
        self._shown = sum(not m.deleted for m in messages)
        self.thread.setHtml(thread_html(messages, self._me))
        self.thread.verticalScrollBar().setValue(self.thread.verticalScrollBar().maximum())
        self.status.clear()

    async def post(self) -> None:
        text = self.editor.toPlainText().strip()
        if not text:
            return
        self.send.setEnabled(False)
        if await self._change(self._discussions.post(self._room_id, self._event, text), "Not sent"):
            self.editor.clear()
        if shiboken6.isValid(self):
            self.send.setEnabled(True)

    def _on_link(self, url: QUrl) -> None:
        kind, _, message = url.toString().partition(":")
        if kind == DELETE and confirm_delete(self):
            asyncio.ensure_future(self.delete(message))

    async def delete(self, message: str) -> None:
        await self._change(self._discussions.delete(self._room_id, message), "Not deleted")

    async def _change(self, call, failure: str) -> bool:
        """Runs a post or a delete, then shows the discussion as it is now; False if it failed."""
        self._changing = True
        try:
            await call
        except Exception as error:
            self._failed(failure, error)
            return False
        finally:
            self._changing = False
        if shiboken6.isValid(self):
            await self.load()
        return shiboken6.isValid(self)

    def _failed(self, what: str, error: Exception) -> None:
        if shiboken6.isValid(self):
            self.status.setText(f"{what}: {describe(error)}")


def show_discussion(discussions, session, room_id: str, event: str, title: str, parent=None) -> DiscussionWindow:
    window = DiscussionWindow(discussions, session, room_id, event, title, parent)
    window.show()
    asyncio.ensure_future(window.open())
    return window
