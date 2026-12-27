"""The messages that wait for the end of the answer, above the input box."""
from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from SciQLop.core.ui.tooltips import plain_tooltip

from .buttons import use_application_text_size
from .conversation import Message

_ON_HOLD = "Not sent yet"
_WHY_ON_HOLD = "The last answer was stopped or failed. These messages wait until you send them."


def _summary(message: Message) -> str:
    images = len(message.images)
    pictures = [f"[{images} image{'s' if images > 1 else ''}]"] if images else []
    return " ".join([*message.text.split(), *pictures])


def _button(text: str, tooltip: str, on_click) -> QToolButton:
    button = QToolButton()
    button.setText(text)
    use_application_text_size(button)
    button.setToolTip(tooltip)
    button.setAutoRaise(True)
    button.clicked.connect(lambda _checked=False: on_click())
    return button


def _label(text: str, tooltip: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # cut, never widens the dock
    label.setToolTip(plain_tooltip(tooltip or text))
    return label


class QueueView(QWidget):
    edit_requested = Signal(int)
    remove_requested = Signal(int)
    send_now_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.hide()

    def set_queue(self, messages: Sequence[Message], on_hold: bool) -> None:
        self._clear()
        for index, message in enumerate(messages):
            self._add_row(
                _label(_summary(message)),
                _button("Edit", "Put this message back in the input box", lambda i=index: self.edit_requested.emit(i)),
                _button("Remove", "Don't send this message", lambda i=index: self.remove_requested.emit(i)))
        if messages and on_hold:
            self._add_row(_label(_ON_HOLD, _WHY_ON_HOLD), _button(
                "Send now", "Send the waiting messages, one after the other", self.send_now_requested.emit))
        self.setVisible(bool(messages))

    def _add_row(self, label: QLabel, *buttons: QToolButton) -> None:
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label, 1)
        for button in buttons:
            layout.addWidget(button)
        self._layout.addWidget(row)

    def _clear(self) -> None:
        while self._layout.count():
            row = self._layout.takeAt(0).widget()
            row.hide()
            row.setParent(None)
            row.deleteLater()  # a click on one of its buttons may be what got us here
