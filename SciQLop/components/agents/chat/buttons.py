"""Small buttons of the chat that never push the dock wider."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QSizePolicy, QStyle, QStyleOptionToolButton, QStylePainter, QToolButton


def tool_button(text: str, name: str, tooltip: str, on_click=None) -> QToolButton:
    button = QToolButton()
    button.setText(text)
    button.setAccessibleName(name)
    button.setToolTip(tooltip)
    button.setAutoRaise(True)
    if on_click is not None:
        button.clicked.connect(lambda _checked=False: on_click())
    return button


class ShrinkingButton(QToolButton):
    """Takes the room of its text when there is some, and shows a cut text when there isn't."""

    def __init__(self, tooltip: str, parent=None, can_shrink: bool = True):
        super().__init__(parent)
        self.full_text = ""
        self._can_shrink = can_shrink
        self.setToolTip(tooltip)
        self.setAutoRaise(True)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set_full_text(self, text: str) -> None:
        self.full_text = text
        self.setAccessibleName(text)
        self.setText(text.replace("&", "&&"))

    def minimumSizeHint(self) -> QSize:
        hint = self.sizeHint()
        return QSize(min(8 * self.fontMetrics().averageCharWidth(), hint.width()), hint.height()) \
            if self._can_shrink else hint

    def paintEvent(self, _event) -> None:
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        missing = self.sizeHint().width() - self.width()
        if missing > 0:
            room = self.fontMetrics().horizontalAdvance(self.full_text) - missing
            option.text = self.fontMetrics().elidedText(self.full_text, Qt.TextElideMode.ElideRight, room)\
                .replace("&", "&&")
        QStylePainter(self).drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
