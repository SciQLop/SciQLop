"""What the conversation uses, as far as the agent tells: a ring in the bar of the input box, and its details."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from SciQLop.core.ui.tooltips import rich_tooltip

from ..backend import UsageSnapshot
from .buttons import use_application_text_size
from .formatters import billed_cost, cost_sentence, fmt_carbon, fmt_duration, fmt_quota, fmt_tokens, info_segments


class TokenBar(QProgressBar):
    """A slim, textless meter. Height derives from the font's x-height so it
    scales with the UI instead of using a hardcoded pixel size."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextVisible(False)
        self.setRange(0, 100)
        self.setFixedHeight(max(4, int(self.fontMetrics().xHeight())))


class _Dial(QToolButton):
    """A ring filled up to the share of the context in use; empty when the agent doesn't tell it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoRaise(True)
        use_application_text_size(self)
        self._percent: Optional[float] = None

    def set_percent(self, percent: Optional[float]) -> None:
        self._percent = percent
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        side = self.fontMetrics().ascent()
        width = max(2, side // 5)
        ring = QRect(0, 0, side, side)
        ring.moveCenter(self.rect().center())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = self.palette().color(QPalette.ColorRole.Text)
        faint = QColor(text)
        faint.setAlphaF(0.25)
        painter.setPen(QPen(faint, width))
        painter.drawEllipse(ring)
        if self._percent is not None:
            painter.setPen(QPen(text, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawArc(ring, 90 * 16, -int(16 * 360 * min(self._percent, 100) / 100))
        painter.end()


class UsageBadge(QWidget):
    """How full the context is, and what was billed; the rest is one click away."""

    details_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._snapshot: Optional[UsageSnapshot] = None
        self._effort: Optional[str] = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._cost = QLabel("", self)
        self._cost.setStyleSheet("color: palette(placeholder-text);")
        row.addWidget(self._cost)
        self.details_button = _Dial(self)
        self.details_button.setAccessibleName("Usage")
        self.details_button.clicked.connect(self.details_requested)
        row.addWidget(self.details_button)
        self._render()

    @property
    def snapshot(self) -> Optional[UsageSnapshot]:
        return self._snapshot

    def text(self) -> str:
        """All that is known, in short: the tooltip."""
        return " · ".join(info_segments(self._snapshot, self._effort))

    def cost_text(self) -> str:
        return self._cost.text()

    def set_snapshot(self, snapshot: Optional[UsageSnapshot]) -> None:
        self._snapshot = snapshot
        self._render()

    def set_effort(self, effort: Optional[str]) -> None:
        self._effort = effort
        self._render()

    def _render(self) -> None:
        self._cost.setText(billed_cost(self._snapshot))
        self._cost.setVisible(bool(self._cost.text()))
        self.details_button.set_percent(self._snapshot.context_percent if self._snapshot else None)
        self.details_button.setToolTip(rich_tooltip("Usage", self.text()))
        self.setVisible(bool(self.text()))


class ContextBreakdownPopup(QWidget):
    """Context-window breakdown, opened from the ring.

    A `Qt.Popup` rather than a dialog so clicking away dismisses it.
    """

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self._snapshot: Optional[UsageSnapshot] = None
        self.category_rows: list[tuple[str, str]] = []

        outer = QVBoxLayout(self)
        self._title = QLabel("", self)
        outer.addWidget(self._title)

        self._grid_host = QWidget(self)
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._grid_host)

        self._limits = QLabel("", self)
        outer.addWidget(self._limits)

        self._footer = QLabel("", self)
        self._footer.setStyleSheet("color: gray;")
        outer.addWidget(self._footer)

    def limits_text(self) -> str:
        return self._limits.text()

    def footer_text(self) -> str:
        return self._footer.text()

    def set_snapshot(self, snapshot: Optional[UsageSnapshot]) -> None:
        self._snapshot = snapshot
        self._render_title()
        self._render_categories()
        self._limits.setText(self._build_limits())
        self._limits.setVisible(bool(self._limits.text()))
        self._footer.setText(self._build_footer())

    def _render_title(self) -> None:
        snapshot = self._snapshot
        if snapshot is None or snapshot.context_max is None:
            self._title.setText("Context")
            return
        used = fmt_tokens(snapshot.context_tokens)
        total = fmt_tokens(snapshot.context_max)
        percent = snapshot.context_percent
        suffix = f", {percent:.0f}%" if percent is not None else ""
        self._title.setText(f"Context ({used} / {total}{suffix})")

    def _render_categories(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        categories = self._snapshot.context_categories if self._snapshot else ()
        ordered = sorted(categories, key=lambda c: c.tokens, reverse=True)
        largest = max((c.tokens for c in ordered), default=0)

        self.category_rows = [(c.name, fmt_tokens(c.tokens)) for c in ordered]
        for row, category in enumerate(ordered):
            self._grid.addWidget(QLabel(category.name, self._grid_host), row, 0)
            self._grid.addWidget(
                QLabel(fmt_tokens(category.tokens), self._grid_host), row, 1)
            meter = TokenBar(self._grid_host)
            meter.setValue(int(100 * category.tokens / largest) if largest else 0)
            self._grid.addWidget(meter, row, 2)

    def _build_limits(self) -> str:
        if self._snapshot is None:
            return ""
        return "\n".join(filter(None, (*map(fmt_quota, self._snapshot.quotas), cost_sentence(self._snapshot))))

    def _build_footer(self) -> str:
        snapshot = self._snapshot
        if snapshot is None:
            return ""
        parts: list[str] = []
        if snapshot.num_turns:
            parts.append(
                f"{snapshot.num_turns} turn"
                + ("s" if snapshot.num_turns != 1 else ""))
        duration = fmt_duration(snapshot.duration_api_ms)
        if duration:
            parts.append(f"{duration} api")
        carbon = fmt_carbon(snapshot.carbon)
        if carbon:
            parts.append(carbon)
        return " · ".join(parts)
