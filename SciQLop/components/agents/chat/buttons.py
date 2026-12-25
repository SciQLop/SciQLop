"""Small buttons of the chat that never push the dock wider."""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontInfo, QIcon, QPalette
from PySide6.QtWidgets import (
    QApplication, QSizePolicy, QStyle, QStyleOptionToolButton, QStylePainter, QToolButton)

import SciQLop
from SciQLop.components.theming import register_icon, theme_icon
from SciQLop.core.ui import Metrics

# Material icons (Apache 2.0), like the other theme icons.
for _name in ("menu", "more_horiz", "arrow_upward", "stop"):
    register_icon(_name, lambda file=f"{_name}.svg": QIcon(
        os.path.join(SciQLop.sciqlop_root, "resources", "icons", file)))


def use_application_text_size(button: QToolButton) -> None:
    """macOS writes smaller in tool buttons than anywhere else."""
    font = button.font()
    font.setPointSizeF(QFontInfo(QApplication.font()).pointSizeF())
    button.setFont(font)


def tool_button(icon: str, name: str, tooltip: str, on_click=None,
                color: QPalette.ColorRole | None = None) -> QToolButton:
    button = QToolButton()
    button.setIcon(theme_icon(icon, color))
    button.setIconSize(QSize(Metrics.ex(1.2), Metrics.ex(1.2)))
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
        use_application_text_size(self)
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
