"""What the conversations are doing, on the icon that opens the chat."""
from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from .session_tabs import SessionState, draw_state

_SHARE_OF_ICON = 0.45
_SAID = {SessionState.WAITING: "waiting for you", SessionState.UNREAD: "with a new answer",
         SessionState.WORKING: "being answered"}


def most_pressing(states: List[SessionState]) -> Tuple[SessionState, int]:
    """The one thing the icon has room for, and how many conversations it is about."""
    first = next((state for state in SessionState if state in states), SessionState.IDLE)
    return first, states.count(first)


class PaneMarker(QWidget):
    def __init__(self, icon: QWidget):
        super().__init__(icon)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.state, self.count = SessionState.IDLE, 0
        icon.installEventFilter(self)
        self._place()
        self.hide()

    def show_states(self, states: List[SessionState]) -> None:
        self.state, self.count = most_pressing(states)
        said = _SAID.get(self.state)
        self.parent().setAccessibleDescription(
            f"{self.count} conversation{'s' if self.count > 1 else ''} {said}" if said else "")
        self.setVisible(said is not None)
        self.update()

    def _place(self) -> None:
        icon = self.parent()
        side = round(min(icon.width(), icon.height()) * _SHARE_OF_ICON)
        self.setGeometry(icon.width() - side, 0, side, side)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._place()
        return False

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        counted = self.state is SessionState.WAITING
        radius = self.width() / (2 if counted else 2.6)
        centre = QPointF(self.width() / 2, self.height() / 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.palette().window())  # keeps it apart from the icon under it
        painter.drawEllipse(centre, radius, radius)
        draw_state(painter, self.state, centre, radius * 0.88, self.palette())
        if counted:
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(max(1, round(radius * 1.3)))
            painter.setFont(font)
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius),
                             Qt.AlignmentFlag.AlignCenter, str(min(self.count, 9)))


def marker_on(icon: Optional[QWidget], marker: Optional[PaneMarker]) -> Optional[PaneMarker]:
    """*marker* while its icon is still the pane's, else a new one: folding a pinned pane makes another icon."""
    import shiboken6
    if icon is None:
        return None
    if marker is not None and shiboken6.isValid(marker) and marker.parent() is icon:
        return marker
    return PaneMarker(icon)
