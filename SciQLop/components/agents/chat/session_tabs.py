"""One tab per open conversation, whichever agent it is with, and what each is doing."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List

from PySide6.QtCore import QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QStyle, QStyleOptionTab, QStylePainter, QTabBar

from SciQLop.core.ui.tooltips import plain_tooltip

NEEDS_USER_COLOUR = "#c2620a"  # readable on light and dark windows; the palette has no "attention" colour

_LEAST_CHARS, _MOST_CHARS = 16, 30


class SessionState(Enum):
    WAITING = "needs you"
    UNREAD = "new answer"
    WORKING = "working"
    IDLE = "idle"


@dataclass(frozen=True)
class SessionTab:
    title: str
    agent: str
    state: SessionState

    @property
    def spoken(self) -> str:
        return f"{self.title}, {self.agent}, {self.state.value}"


def draw_state(painter: QPainter, state: SessionState, centre: QPointF, radius: float, palette: QPalette) -> None:
    """A ring for working, a disc for the others: told apart without their colour."""
    if state is SessionState.IDLE:
        return
    colour = QColor(NEEDS_USER_COLOUR) if state is SessionState.WAITING else palette.color(QPalette.ColorRole.Highlight)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if state is SessionState.WORKING:
        thickness = radius * 0.5
        painter.setPen(QPen(colour, thickness))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        radius -= thickness / 2
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
    painter.drawEllipse(centre, radius, radius)
    painter.restore()


class SessionTabs(QTabBar):
    picked = Signal(int)
    close_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("agentSessionTabs")
        self._tabs: List[SessionTab] = []
        self.setTabsClosable(True)
        self.setExpanding(False)
        self.setDocumentMode(True)
        self.setDrawBase(False)
        self.setUsesScrollButtons(True)
        self.currentChanged.connect(self.picked)
        self.tabCloseRequested.connect(self.close_requested)
        self.hide()

    @property
    def tabs(self) -> List[SessionTab]:
        return list(self._tabs)

    def set_tabs(self, tabs: List[SessionTab], shown: int) -> None:
        self.blockSignals(True)
        self._tabs = list(tabs)
        while self.count() > len(tabs):
            self.removeTab(self.count() - 1)
        while self.count() < len(tabs):
            self.addTab("")
        for index, tab in enumerate(tabs):
            self.setTabToolTip(index, plain_tooltip(tab.spoken))
            self.setAccessibleTabName(index, tab.spoken)
        self.setCurrentIndex(shown)
        self.blockSignals(False)
        self.setVisible(len(tabs) > 1)  # alone, the line below says all of it
        self.update()

    def tabSizeHint(self, _index: int) -> QSize:
        metrics = self.fontMetrics()
        share = self.width() // max(1, self.count())
        width = min(max(share, _LEAST_CHARS * metrics.averageCharWidth()), _MOST_CHARS * metrics.averageCharWidth())
        return QSize(width, 2 * metrics.lineSpacing() + metrics.height())

    def minimumTabSizeHint(self, index: int) -> QSize:
        return self.tabSizeHint(index)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.setIconSize(self.iconSize() + QSize(1, 0))  # what makes QTabBar ask for the sizes again
            self.setIconSize(self.iconSize() - QSize(1, 0))

    def paintEvent(self, _event) -> None:
        painter = QStylePainter(self)
        for index, tab in enumerate(self._tabs):
            option = QStyleOptionTab()
            self.initStyleOption(option, index)
            painter.drawControl(QStyle.ControlElement.CE_TabBarTabShape, option)
            self._draw_words(painter, tab, self._words_area(index), index == self.currentIndex())

    def _words_area(self, index: int) -> QRect:
        area = self.tabRect(index).adjusted(self.fontMetrics().averageCharWidth(), 0, 0, 0)
        close = self.tabButton(index, QTabBar.ButtonPosition.RightSide)
        if close is None:  # macOS puts it on the left
            close = self.tabButton(index, QTabBar.ButtonPosition.LeftSide)
            if close is not None:
                area.setLeft(close.geometry().right() + self.fontMetrics().averageCharWidth() // 2)
        else:
            area.setRight(close.geometry().left())
        return area

    def _draw_words(self, painter: QStylePainter, tab: SessionTab, area: QRect, shown: bool) -> None:
        metrics, palette = self.fontMetrics(), self.palette()
        line = metrics.lineSpacing()
        top = area.top() + (area.height() - 2 * line) // 2
        font = self.font()
        font.setBold(shown or tab.state in (SessionState.WAITING, SessionState.UNREAD))
        painter.setFont(font)
        painter.setPen(palette.color(QPalette.ColorRole.WindowText))
        painter.drawText(QRect(area.left(), top, area.width(), line), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(tab.title, Qt.TextElideMode.ElideRight, area.width()))
        painter.setFont(self.font())
        left, second = area.left(), QRect(area.left(), top + line, area.width(), line)
        if tab.state is not SessionState.IDLE:
            radius = metrics.xHeight() * 0.6
            draw_state(painter, tab.state, QPointF(left + radius, second.center().y() + 1), radius, palette)
            second.setLeft(left + int(3 * radius))
        words = tab.agent if tab.state is SessionState.IDLE else f"{tab.state.value} · {tab.agent}"
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(second, Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(words, Qt.TextElideMode.ElideRight, second.width()))
