"""The list above the input box while a `/`, `@` or `#` word is typed. The keyboard stays in the box."""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QAbstractListModel, QEvent, QModelIndex, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from SciQLop.core.ui.tooltips import rich_tooltip

from .input_box import ChatInput
from .references import Token
from .suggestions import HINT, Suggestion, Suggestions

_MOST_ROWS = 10


class _SuggestionModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.suggestions: List[Suggestion] = []

    def set_suggestions(self, suggestions: List[Suggestion]) -> None:
        self.beginResetModel()
        self.suggestions = suggestions
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.suggestions)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        suggestion = self.suggestions[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return suggestion
        if role == Qt.ItemDataRole.DisplayRole:
            return suggestion.label
        if role == Qt.ItemDataRole.ToolTipRole:
            return rich_tooltip(suggestion.label, suggestion.detail)
        return None

    def flags(self, index):
        if index.isValid() and self.suggestions[index.row()].kind == HINT:
            return Qt.ItemFlag.NoItemFlags
        return super().flags(index)


class _SuggestionDelegate(QStyledItemDelegate):
    """Name, then where it is found, muted; what it is at the right end."""

    def sizeHint(self, option, index) -> QSize:
        return QSize(0, int(option.fontMetrics.height() * 1.5))

    def paint(self, painter, option, index) -> None:
        suggestion = index.data(Qt.ItemDataRole.UserRole)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        # The theme's selected line is a pale tint of the background, not Highlight: Text reads on both.
        strong, muted = (opt.palette.color(role) for role in (QPalette.ColorRole.Text, QPalette.ColorRole.PlaceholderText))
        gap = opt.fontMetrics.averageCharWidth()
        rest = opt.rect.adjusted(gap, 0, -gap, 0)

        def write(text: str, color, rect: QRect, side=Qt.AlignmentFlag.AlignLeft) -> int:
            shown = opt.fontMetrics.elidedText(text, Qt.TextElideMode.ElideMiddle, max(rect.width(), 0))
            painter.setPen(color)
            painter.drawText(rect, side | Qt.AlignmentFlag.AlignVCenter, shown)
            return opt.fontMetrics.horizontalAdvance(shown)

        painter.save()
        if suggestion.kind == HINT:
            write(suggestion.label, muted, rest)
        else:
            if suggestion.kind != "command":
                rest.setRight(rest.right() - write(suggestion.kind, muted, rest, Qt.AlignmentFlag.AlignRight) - 2 * gap)
            rest.setLeft(rest.left() + write(suggestion.label, strong, rest) + 2 * gap)
            write(suggestion.detail, muted, rest)
        painter.restore()


class SuggestionMenu(QListView):
    picked = Signal(object)

    def __init__(self, box: ChatInput, anchor: QWidget, suggestions: Suggestions, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("agentSuggestionMenu")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setModel(_SuggestionModel(self))
        self.setItemDelegate(_SuggestionDelegate(self))
        self.hide()
        self._box = box
        self._anchor = anchor
        self._suggestions = suggestions
        self._token: Optional[Token] = None      # the word the list answers
        self._refused: Optional[Token] = None    # the word Esc was pressed on
        self._row_chosen = False
        suggestions.ready.connect(self._show)
        box.typed.connect(self._on_typed)
        box.cursorPositionChanged.connect(self._on_cursor_moved)
        self.clicked.connect(self._pick)
        box.installEventFilter(self)
        anchor.installEventFilter(self)

    def _on_typed(self) -> None:
        token = self._box.token()
        if token is None or _same_word(token, self._refused):
            self.close_menu()
            return
        self._refused = None
        if token != self._token:
            self._row_chosen = False
        self._token = token
        self._suggestions.ask(token)

    def _on_cursor_moved(self) -> None:
        if self._token is not None and not _same_word(self._box.token(), self._token):
            self.close_menu()

    def close_menu(self) -> None:
        self._token = None
        self._suggestions.stop()
        self.hide()

    def _show(self, suggestions: List[Suggestion]) -> None:
        if self._token is None:
            return
        chosen = self.currentIndex().data(Qt.ItemDataRole.UserRole) if self._row_chosen else None
        self.model().set_suggestions(suggestions)
        if not suggestions:
            self.hide()
            return
        self.setCurrentIndex(self.model().index(suggestions.index(chosen) if chosen in suggestions else 0, 0))
        self._place()
        self.show()
        self.raise_()

    def _place(self) -> None:
        """Over the conversation, its bottom on the top of the input box."""
        corner = self._anchor.mapTo(self.parentWidget(), QPoint(0, 0))
        rows = min(self.model().rowCount(), _MOST_ROWS)
        height = min(rows * self.sizeHintForRow(0) + 2 * self.frameWidth(), corner.y())
        self.setGeometry(corner.x(), corner.y() - height, self._anchor.width(), height)

    def _pick(self, index: QModelIndex) -> None:
        suggestion = index.data(Qt.ItemDataRole.UserRole)
        if suggestion is None or suggestion.kind == HINT:
            return
        self.close_menu()
        self.picked.emit(suggestion)

    def _move(self, step: int) -> None:
        rows = [r for r, s in enumerate(self.model().suggestions) if s.kind != HINT]
        if not rows:
            return
        row = self.currentIndex().row()
        self._row_chosen = True
        self.setCurrentIndex(self.model().index(rows[(rows.index(row) + step) % len(rows) if row in rows else 0], 0))

    def _refuse(self) -> None:
        self._refused = self._token
        self.close_menu()

    def _take_key(self, key: int) -> bool:
        actions = {Qt.Key.Key_Down: lambda: self._move(1), Qt.Key.Key_Up: lambda: self._move(-1),
                   Qt.Key.Key_Return: lambda: self._pick(self.currentIndex()),
                   Qt.Key.Key_Enter: lambda: self._pick(self.currentIndex()),
                   Qt.Key.Key_Tab: lambda: self._pick(self.currentIndex()), Qt.Key.Key_Escape: self._refuse}
        if key not in actions:
            return False
        actions[key]()
        return True

    def eventFilter(self, watched, event) -> bool:
        if self.isVisible():
            if event.type() == QEvent.Type.Resize:
                self._place()
            elif watched is not self._box:
                return False
            elif event.type() == QEvent.Type.KeyPress and event.modifiers() in (
                    Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
                return self._take_key(event.key())
            elif event.type() == QEvent.Type.FocusOut:
                self.close_menu()
        return False


def _same_word(token: Optional[Token], other: Optional[Token]) -> bool:
    return token is not None and other is not None and token[::2] == other[::2]
