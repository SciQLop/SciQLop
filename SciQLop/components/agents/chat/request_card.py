"""What an agent waits for, above the input box: the first request of the conversation on screen as a card, and a
line for a conversation that waits elsewhere. In Qt, not in the page: the page draws text the agent wrote."""
from __future__ import annotations

import html
from typing import Optional

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from SciQLop.core.ui.tooltips import plain_tooltip

from .question_card import QuestionCard
from .requests import Answer, Permission, Request
from .tool_words import TOOL_WORDS, arguments_text, wants

_ARM_DELAY_MS = 400  # a double click on one card must not answer the next
_PREVIEW_LINES = 12
_QUESTION_LINES = 24
NO_DETAIL = "The agent gave no detail about this action."


def permission_text(agent: str, permission: Permission) -> str:
    agent, tool = html.escape(agent), html.escape(permission.tool)
    words = wants(permission.tool)
    if words is None:
        return f"<b>{agent}</b> wants to use <b>{tool}</b>."
    return f"<b>{agent}</b> wants to {words}." if permission.sciqlop_tool else f"<b>{agent}</b> wants to {words} ({tool})."


def _lasting_label(tool: str) -> str:
    words = TOOL_WORDS.get(tool)
    if words is None:
        return f"Allow any use of {tool} for this conversation"
    return f"Allow any {words.anything} for this conversation" if words.anything else "Allow for this conversation"


def _button(text: str, on_click, tooltip: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click leaves the keyboard to the input box
    button.setToolTip(tooltip)
    button.clicked.connect(lambda _checked=False: on_click())
    return button


class _Preview(QPlainTextEdit):
    """As high as its text, up to a limit; then it scrolls."""

    def __init__(self, text: str):
        super().__init__(text)
        self.setReadOnly(True)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.document().documentLayout().documentSizeChanged.connect(lambda _size: self._fit())
        self._fit()

    def _fit(self) -> None:
        lines = max(1, min(_PREVIEW_LINES, round(self.document().size().height())))
        around = self.height() - self.viewport().height() + 2 * round(self.document().documentMargin())
        self.setFixedHeight(lines * self.fontMetrics().lineSpacing() + around + 1)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()  # the theme's margins are known now


class _PermissionCard(QFrame):
    answered = Signal(object)

    def __init__(self, agent: str, permission: Permission):
        super().__init__()
        self.setObjectName("agentPermissionCard")
        layout = QVBoxLayout(self)
        heading = QLabel(permission_text(agent, permission))
        heading.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(_Preview(arguments_text(permission.arguments) or NO_DETAIL))
        row = QHBoxLayout()
        row.addWidget(_button("Allow once", lambda: self.answered.emit(Answer.ONCE)))
        row.addWidget(_button("No", lambda: self.answered.emit(Answer.NO)))
        row.addStretch(1)
        layout.addLayout(row)
        if permission.sciqlop_tool:
            lasting = QHBoxLayout()
            lasting.addWidget(_button(
                _lasting_label(permission.tool), lambda: self.answered.emit(Answer.CONVERSATION),
                "This conversation will not ask about this tool again, until SciQLop quits."))
            lasting.addStretch(1)
            layout.addLayout(lasting)


class _Fitted(QScrollArea):
    """A card of any height, scrolling past a limit."""

    def __init__(self, card: QWidget):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setWidget(card)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def eventFilter(self, watched, event) -> bool:
        """QScrollArea watches its own widget: the card's height changes once the theme reaches its content."""
        handled = super().eventFilter(watched, event)
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self._fit()
        return handled

    def _fit(self) -> None:
        width = self.viewport().width()
        card = self.widget()
        height = card.heightForWidth(width) if card.hasHeightForWidth() else card.sizeHint().height()
        self.setFixedHeight(min(height, _QUESTION_LINES * self.fontMetrics().lineSpacing()))


def _agent_of(request: Request) -> str:
    return request.owner.agent


class RequestArea(QWidget):
    answered = Signal(object, object)  # request, answer
    show_requested = Signal(object)    # request

    def __init__(self, keyboard_home: QWidget, parent=None):
        super().__init__(parent)
        self._keyboard_home = keyboard_home
        self._request: Optional[Request] = None
        self._card: Optional[QWidget] = None
        self._elsewhere: Optional[Request] = None
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._more = QLabel()
        self._more.setStyleSheet("color: gray;")
        self._layout.addWidget(self._more)
        self._layout.addWidget(self._make_elsewhere_row())
        self.hide()

    def _make_elsewhere_row(self) -> QWidget:
        self._elsewhere_row = QWidget()
        row = QHBoxLayout(self._elsewhere_row)
        row.setContentsMargins(0, 0, 0, 0)
        self._elsewhere_label = QLabel()
        self._elsewhere_label.setTextFormat(Qt.TextFormat.PlainText)
        self._elsewhere_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self._elsewhere_label, 1)
        row.addWidget(_button("Show", lambda: self.show_requested.emit(self._elsewhere)))
        return self._elsewhere_row

    def set_requests(self, own: list, elsewhere: list, title: str = "") -> None:
        self._set_card(own[0] if own else None)
        self._more.setText(f"{len(own) - 1} more after this one")
        self._more.setVisible(len(own) > 1)
        self._elsewhere = elsewhere[0] if elsewhere else None
        if elsewhere:
            text = f"{_agent_of(elsewhere[0])} is waiting for you: {title}"
            self._elsewhere_label.setText(text)
            self._elsewhere_label.setToolTip(plain_tooltip(text))
        self._elsewhere_row.setVisible(bool(elsewhere))
        self.setVisible(bool(own or elsewhere))

    def _set_card(self, request: Optional[Request]) -> None:
        if request is self._request:
            return
        self._drop_card()
        self._request = request
        if request is None:
            return
        self._card = self._make_card(request)
        self._layout.insertWidget(0, self._card)
        self._arm_later(self._card)

    def _make_card(self, request: Request) -> QWidget:
        permission = isinstance(request.subject, Permission)
        card = (_PermissionCard(_agent_of(request), request.subject) if permission
                else QuestionCard(request.subject.questions, heading=f"{_agent_of(request)} asks:"))
        card.answered.connect(lambda answer: self.answered.emit(request, answer))
        return card if permission else _Fitted(card)

    @staticmethod
    def _arm_later(card: QWidget) -> None:
        buttons = card.findChildren(QPushButton)
        for button in buttons:
            button.setEnabled(False)
            QTimer.singleShot(_ARM_DELAY_MS, button, lambda b=button: b.setEnabled(True))

    def _drop_card(self) -> None:
        if self._card is None:
            return
        focused = QApplication.focusWidget()
        if focused is not None and self._card.isAncestorOf(focused):
            self._keyboard_home.setFocus()
        self._layout.removeWidget(self._card)
        self._card.hide()
        self._card.deleteLater()  # a click on one of its buttons may be what got us here
        self._card = None
