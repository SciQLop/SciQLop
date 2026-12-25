"""One small window to choose the agent, its model and how much effort it spends."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from .choices import Choices

_MOST_ROWS = 9
_ROWS_BEFORE_FILTER = 10


class _ChoiceList(QListWidget):
    picked = Signal()

    def __init__(self, choices: Choices, parent=None):
        super().__init__(parent)
        self._choices = choices
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        choices.listed.connect(self._fill)
        self.itemClicked.connect(self._pick)
        self.itemActivated.connect(self._pick)
        self._fill()

    def _fill(self) -> None:
        self.clear()
        for row, (label, value) in enumerate(self._choices.entries):
            chosen = value == self._choices.value
            item = QListWidgetItem(f"{'✓' if chosen else '\u2003'} {label}", self)
            item.setToolTip(label if len(label) > 40 else "")
            if chosen:
                self.setCurrentRow(row)
        self.fit()

    def fit(self) -> None:
        shown = sum(not self.isRowHidden(row) for row in range(self.count()))
        rows = max(1, min(shown, _MOST_ROWS))
        self.setFixedHeight(rows * max(self.sizeHintForRow(0), self.fontMetrics().height()) + 2 * self.frameWidth() + 2)

    def filter(self, text: str) -> None:
        words = text.lower().split()
        for row in range(self.count()):
            self.setRowHidden(row, not all(word in self.item(row).text().lower() for word in words))
        self.fit()

    def first_shown(self) -> QListWidgetItem | None:
        return next((self.item(row) for row in range(self.count()) if not self.isRowHidden(row)), None)

    def _pick(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        value = self._choices.entries[self.row(item)][1]
        self.picked.emit()
        self._choices.select(value)


class AgentMenu(QWidget):
    def __init__(self, agents: Choices, models: Choices, efforts: Choices, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("agentMenu")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._layout = QVBoxLayout(self)
        self.agents = self._section("Agent", agents)
        self.model_filter = QLineEdit(self)
        self.model_filter.setPlaceholderText("Find a model…")
        self.model_filter.setClearButtonEnabled(True)
        self.model_filter.installEventFilter(self)
        self.models = self._section("Model", models, self.model_filter)
        self.model_filter.textChanged.connect(self.models.filter)
        self.efforts = self._section("Effort", efforts)
        self.models.picked.connect(self.hide)
        self.efforts.picked.connect(self.hide)
        self.setMinimumWidth(38 * self.fontMetrics().averageCharWidth())

    def _section(self, title: str, choices: Choices, *above: QWidget) -> _ChoiceList:
        label = QLabel(title, self)
        label.setStyleSheet("color: palette(placeholder-text);")
        listed = _ChoiceList(choices, self)
        for widget in (label, *above, listed):
            self._layout.addWidget(widget)

        def follow():
            label.setVisible(bool(choices.entries))
            listed.setVisible(bool(choices.entries))
            for widget in above:
                widget.setVisible(len(choices.entries) > _ROWS_BEFORE_FILTER)
            if self.isVisible():
                self.adjustSize()

        choices.listed.connect(follow)
        follow()
        return listed

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.model_filter.clear()
        (self.model_filter if self.model_filter.isVisible() else self.models).setFocus()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.model_filter and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.models._pick(self.models.first_shown())
                return True
            if event.key() == Qt.Key.Key_Down:
                self.models.setCurrentItem(self.models.first_shown())
                self.models.setFocus()
                return True
        return False
