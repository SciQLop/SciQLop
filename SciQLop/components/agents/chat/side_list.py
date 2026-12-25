"""A list next to the chat when there is room for both; over the chat, until something is picked, when there isn't."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

_WIDE_ENOUGH_CHARS = 110
_LEAST_WIDTH = 120
_WRITE_AFTER_MS = 400


class SideList(QWidget):
    open_changed = Signal(bool)   # beside the chat only: over it, the list is never there to stay
    width_changed = Signal(int)

    def __init__(self, listed: QWidget, chat: QWidget, is_open: bool, list_width: int, parent=None):
        super().__init__(parent)
        self._list = listed
        self._is_open = is_open       # when there is room
        self._covers = False          # shown over the chat
        self._available = True
        self._width = max(_LEAST_WIDTH, list_width)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.addWidget(chat)
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.splitterMoved.connect(self._on_moved)
        layout.addWidget(self._splitter)
        listed.setAutoFillBackground(True)
        listed.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._write_later = QTimer(self)
        self._write_later.setSingleShot(True)
        self._write_later.setInterval(_WRITE_AFTER_MS)
        self._write_later.timeout.connect(lambda: self.width_changed.emit(self._width))
        self._arrange()

    @property
    def wide(self) -> bool:
        return self.width() >= _WIDE_ENOUGH_CHARS * self.fontMetrics().averageCharWidth()

    def set_available(self, available: bool) -> None:
        self._available = available
        self._arrange()

    def toggle(self) -> None:
        if self.wide:
            self._is_open = not self._is_open
            self.open_changed.emit(self._is_open)
        else:
            self._covers = not self._covers
        self._arrange()

    def fold(self) -> None:
        """Something was picked: the chat is what the user wants to see now."""
        self._covers = False
        self._arrange()

    def _on_moved(self, *_args) -> None:
        if self._splitter.count() > 1:
            self._width = self._splitter.sizes()[0]
            self._write_later.start()

    def _arrange(self) -> None:
        if self.wide:
            self._covers = False
            self._put_beside()
        else:
            self._put_over()

    def _put_beside(self) -> None:
        if self._splitter.indexOf(self._list) < 0:
            self._splitter.insertWidget(0, self._list)
            self._splitter.setStretchFactor(1, 1)
            self._splitter.setSizes([self._width, max(self.width() - self._width, 1)])
        self._list.setVisible(self._available and self._is_open)

    def _put_over(self) -> None:
        if self._list.parent() is not self:
            self._list.setParent(self)
        shown = self._available and self._covers
        if shown:
            self._list.setGeometry(0, 0, min(self.width(), 45 * self.fontMetrics().averageCharWidth()), self.height())
            self._list.raise_()
        self._list.setVisible(shown)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange()
