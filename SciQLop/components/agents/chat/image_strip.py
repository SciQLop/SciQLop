"""The pictures that go with a message, small, above its text."""
from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QToolButton, QWidget

from .buttons import tool_button


class ImageStrip(QScrollArea):
    removed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._side = 3 * self.fontMetrics().height()
        self._removers: list[QToolButton] = []
        self.viewport().setAutoFillBackground(False)
        self.hide()

    def count(self) -> int:
        return len(self._removers)

    def remove_button(self, index: int) -> QToolButton:
        return self._removers[index]

    def set_images(self, paths: Sequence[str]) -> None:
        self._removers = []
        content = QWidget()
        content.setAutoFillBackground(False)
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        for index, path in enumerate(paths):
            row.addWidget(self._thumbnail(path))
            remover = tool_button("close", "Remove this image", "Remove this image", lambda i=index: self.removed.emit(i))
            self._removers.append(remover)
            row.addWidget(remover, 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        self.setWidget(content)
        content.setAutoFillBackground(False)  # setWidget() turns it on
        self.setFixedHeight(self._side + self.horizontalScrollBar().sizeHint().height())
        self.setVisible(bool(paths))

    def _thumbnail(self, path: str) -> QLabel:
        label = QLabel()
        label.setPixmap(QPixmap(path).scaled(2 * self._side, self._side, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
        return label
