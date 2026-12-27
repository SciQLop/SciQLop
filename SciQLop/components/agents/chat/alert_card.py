"""A notice in the corner of SciQLop's window about a conversation that is not on screen."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QVBoxLayout

from SciQLop.core.ui import Metrics

_SHOWN_MS = 12_000


class AlertCard(QFrame):
    open_requested = Signal()

    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self.setObjectName("agentAlertCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self._title, self._text = QLabel(self), QLabel(self)
        bold = self._title.font()
        bold.setBold(True)
        self._title.setFont(bold)
        said = QVBoxLayout()
        for label in (self._title, self._text):
            label.setTextFormat(Qt.TextFormat.PlainText)
            said.addWidget(label)
        self.open_button = QPushButton("Show", self)
        self.open_button.clicked.connect(self.open_requested)
        close = QPushButton("Dismiss", self)
        close.setFlat(True)
        close.clicked.connect(self.hide)
        row = QHBoxLayout(self)
        row.setContentsMargins(*Metrics.margins(1, 0.6, 1, 0.6))
        row.addLayout(said, 1)
        row.addWidget(self.open_button)
        row.addWidget(close)
        self._gone = QTimer(self, singleShot=True, interval=_SHOWN_MS)
        self._gone.timeout.connect(self.hide)
        window.installEventFilter(self)
        self.hide()

    @property
    def title(self) -> str:
        return self._title.text()

    @property
    def text(self) -> str:
        return self._full_text

    def tell(self, title: str, text: str) -> None:
        self._full_text = text
        self._title.setText(title)
        self._text.setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, Metrics.em(22)))
        self.show()
        self._place()
        self.raise_()
        self._gone.start()

    def _place(self) -> None:
        window = self.parent()
        self.adjustSize()
        gap = Metrics.em(1)
        self.move(window.width() - self.width() - gap,
                  window.height() - window.statusBar().height() - self.height() - gap)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return False
