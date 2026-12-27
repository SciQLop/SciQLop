"""The chat's input box: text, pasted images, names of SciQLop's things, prompt history."""
from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import (
    QImage,
    QInputMethodEvent,
    QKeyEvent,
    QStandardItem,
    QStandardItemModel,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QLineEdit,
    QListView,
    QSizePolicy,
    QTextEdit,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from SciQLop.core.ui.shortcuts import native_shortcut_text
from SciQLop.core.ui.tooltips import plain_tooltip, rich_tooltip
from .conversation import Message
from .history import PromptHistory
from .dropped import is_from_sciqlop
from .references import Token, free_mark, meaning_at, mentioned, token_at
from .suggestions import Suggestion, dropped_file


_MOST_LINES = 8


class ChatInput(QTextEdit):
    send_requested = Signal()
    images_changed = Signal(list)
    typed = Signal()  # the user changed the text; not said when a draft or an older prompt is put in the box

    _DEFAULT_PLACEHOLDER = "Ask anything · @ # / to name things"

    def __init__(self, tempdir: Path, parent=None):
        super().__init__(parent)
        self._tempdir = Path(tempdir)
        self._tempdir.mkdir(parents=True, exist_ok=True)
        self._pending_images: List[str] = []
        self.setPlaceholderText(self._DEFAULT_PLACEHOLDER)
        self.setToolTip(rich_tooltip(
            "Your message",
            "@ names a product, a catalogue or a file, # what is on screen, / a command of the agent. "
            f"↑ ↓ bring back earlier prompts, {native_shortcut_text('Ctrl+R')} searches them. "
            f"{native_shortcut_text('Ctrl+V')} pastes images too."))
        self.setAcceptRichText(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._composing = False  # an input method holds letters that are not in the text yet
        self.document().documentLayout().documentSizeChanged.connect(self._fit_text)
        self._fit_text()

        self._meanings: Dict[str, str] = {}  # what each name picked in a menu stands for, since SciQLop started

        self._history = PromptHistory()
        self._history_index = -1
        self._draft = ""

        self._search_popup: _HistorySearchPopup | None = None

    def token(self) -> Optional[Token]:
        """The `/`, `@` or `#` word that ends at the cursor."""
        return token_at(_text_before(self.textCursor()), self._meanings)

    def add_reference(self, mark: str, meaning: str) -> str:
        """Know what *mark* stands for from now on; returns the name to write, another one if that one is taken."""
        mark = free_mark(mark, meaning, self._meanings)
        self._meanings[mark] = meaning
        return mark

    def type_trigger(self, trigger: str) -> None:
        """Open a menu for someone who doesn't know its key. A command only goes at the start."""
        cursor = self.textCursor()
        if trigger == "/":
            cursor.movePosition(QTextCursor.MoveOperation.Start)
        elif _text_before(cursor)[-1:].strip():
            cursor.insertText(" ")
        cursor.insertText(trigger)
        self.setTextCursor(cursor)
        self.setFocus()
        self.typed.emit()

    def add_line(self, text: str) -> None:
        """At the end, under what is already written."""
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(f"\n{text}" if self.toPlainText().strip() else text)
        self.setTextCursor(cursor)
        self.setFocus()

    def add_names(self, things: Iterable[Suggestion]) -> None:
        """Name them at the cursor."""
        names = ", ".join(self.add_reference(thing.mark, thing.meaning) for thing in things)
        cursor = self.textCursor()
        before = _text_before(cursor)
        cursor.insertText(f"{' ' if before[-1:].strip() else ''}{names} ")
        self.setTextCursor(cursor)
        self.setFocus()

    def replace_token(self, text: str) -> None:
        token, cursor = self.token(), self.textCursor()
        if token is not None:
            word = _text_before(cursor)[token.start:]
            cursor.setPosition(cursor.position() - _qt_length(word), QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(f"{text} ")
        self.setTextCursor(cursor)

    def _navigate_history(self, direction: int) -> bool:
        entries = self._history.entries()
        if not entries:
            return False
        if self._history_index == -1:
            self._draft = self.toPlainText()
        new_index = self._history_index + direction
        if new_index < -1:
            return False
        if new_index >= len(entries):
            return False
        self._history_index = new_index
        if new_index == -1:
            self.setPlainText(self._draft)
        else:
            self.setPlainText(entries[new_index])
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.setTextCursor(cursor)
        return True

    def _open_history_search(self) -> None:
        if self._search_popup is None:
            self._search_popup = _HistorySearchPopup(self._history, self)
            self._search_popup.prompt_selected.connect(self._on_history_selected)
        self._search_popup.show_at(self)

    def _on_history_selected(self, prompt: str) -> None:
        self.setPlainText(prompt)
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.setTextCursor(cursor)
        self.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not self._composing \
                and not event.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.AltModifier):
            self.send_requested.emit()
            return

        # Ctrl+R → fuzzy history search
        if event.key() == Qt.Key.Key_R and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._open_history_search()
            return

        # Up/Down → history navigation (only when cursor is on first/last line)
        if event.key() == Qt.Key.Key_Up and self._cursor_on_first_line():
            if self._navigate_history(1):
                return
        if event.key() == Qt.Key.Key_Down and self._cursor_on_last_line():
            if self._navigate_history(-1):
                return

        with self._telling_when_typed():
            super().keyPressEvent(event)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        self._composing = bool(event.preeditString())
        with self._telling_when_typed():
            super().inputMethodEvent(event)

    @contextmanager
    def _telling_when_typed(self):
        before = self.toPlainText()
        yield
        if self.toPlainText() != before:
            self.typed.emit()

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            meaning = self._meaning_under(event.pos())
            if meaning is not None:
                QToolTip.showText(event.globalPos(), plain_tooltip(meaning), self)
                return True
        return super().viewportEvent(event)

    def _meaning_under(self, point: QPoint) -> Optional[str]:
        before = _text_before(self.cursorForPosition(point))
        return meaning_at(self.toPlainText(), len(before), self._meanings)

    def _cursor_on_first_line(self) -> bool:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfLine)
        return cursor.atStart()

    def _cursor_on_last_line(self) -> bool:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.EndOfLine)
        return cursor.atEnd()

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        if is_from_sciqlop(source):  # the pane around takes it: a text box would take its text only
            return False
        if source.hasImage() or source.hasUrls():
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        paths = [url.toLocalFile() for url in source.urls() if url.isLocalFile()]
        # Files first: macOS adds a picture of their icon to the files copied in Finder.
        if not any(map(os.path.exists, paths)) and self._paste_image(source):
            return
        others = [path for path in paths if not (self._looks_like_image(path) and self.attach_file(path))]
        if others:
            self.add_names(map(dropped_file, others))
        if paths:
            return
        super().insertFromMimeData(source)

    def _paste_image(self, source: QMimeData) -> bool:
        image = source.imageData() if source.hasImage() else None
        if not isinstance(image, QImage) or image.isNull():
            return False
        self._attach_image(image)
        return True

    def _attach_image(self, image: QImage) -> None:
        path = self._tempdir / f"paste_{uuid.uuid4().hex}.png"
        if not image.save(str(path), "PNG"):
            return
        self._set_images([*self._pending_images, str(path)])

    def attach_file(self, path: str) -> bool:
        image = QImage(path)
        if image.isNull():
            return False
        self._attach_image(image)
        return True

    def remove_image(self, index: int) -> None:
        self._set_images([path for i, path in enumerate(self._pending_images) if i != index])

    def _set_images(self, paths: Iterable[str]) -> None:
        self._pending_images = list(paths)
        self.images_changed.emit(self._pending_images)
        self.textChanged.emit()  # an image alone can be sent

    def _fit_text(self, *_size) -> None:
        line = self.fontMetrics().lineSpacing()
        margins = 2 * (self.document().documentMargin() + self.frameWidth())
        text = self.document().size().height() - 2 * self.document().documentMargin()
        self.setFixedHeight(int(min(max(text, line), _MOST_LINES * line) + margins + 1))

    @staticmethod
    def _looks_like_image(path: str) -> bool:
        return Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}

    def payload(self) -> Message:
        body = self.toPlainText()
        return Message(body.strip(), tuple(self._pending_images), mentioned(body, self._meanings))

    def set_payload(self, message: Message) -> None:
        self._meanings.update(message.references)
        self._history_index = -1
        self._draft = ""
        self.setPlainText(message.text)
        self._set_images(message.images)
        self.moveCursor(QTextCursor.MoveOperation.End)

    def remember(self, prompts: Iterable[str]) -> None:
        for prompt in prompts:
            self._history.add(prompt)

    def take_payload(self) -> Message:
        message = self.payload()
        self.clear()
        self._set_images(())
        self._history_index = -1
        self._draft = ""
        if message.text:
            self._history.add(message.text)
        return message


def _text_before(cursor: QTextCursor) -> str:
    text = cursor.document().toPlainText()
    return text.encode("utf-16-le", "surrogatepass")[:2 * cursor.position()].decode("utf-16-le", "replace")


def _qt_length(text: str) -> int:
    """Qt counts an emoji as two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


class _HistorySearchPopup(QWidget):
    """Overlay popup for fuzzy-searching prompt history (Ctrl+R)."""

    prompt_selected = Signal(str)

    def __init__(self, history: PromptHistory, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Popup)
        self._history = history

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        self._input = QLineEdit(self)
        self._input.setPlaceholderText("Search history…")
        self._input.textChanged.connect(self._on_query_changed)
        self._input.installEventFilter(self)
        layout.addWidget(self._input)

        self._list = QListView(self)
        self._model = QStandardItemModel(self)
        self._list.setModel(self._model)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.clicked.connect(self._on_item_clicked)
        layout.addWidget(self._list)

        self.setMinimumWidth(400)
        self.setMaximumHeight(300)

    def show_at(self, anchor: QWidget) -> None:
        self._input.clear()
        self._refresh_results("")
        pos = anchor.mapToGlobal(anchor.rect().topLeft())
        pos.setY(pos.y() - self.sizeHint().height() - 4)
        self.move(pos)
        self.show()
        self._input.setFocus()

    def _on_query_changed(self, text: str) -> None:
        self._refresh_results(text)

    def _refresh_results(self, query: str) -> None:
        self._model.clear()
        for entry in self._history.search(query, limit=20):
            item = QStandardItem(_truncate(entry, 120))
            item.setData(entry, Qt.ItemDataRole.UserRole)
            item.setEditable(False)
            self._model.appendRow(item)

    def _on_item_clicked(self, index) -> None:
        prompt = index.data(Qt.ItemDataRole.UserRole)
        if prompt:
            self.prompt_selected.emit(prompt)
        self.hide()

    def eventFilter(self, obj, event) -> bool:
        if obj is self._input and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key.Key_Escape:
                self.hide()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                idx = self._list.currentIndex()
                if not idx.isValid() and self._model.rowCount() > 0:
                    idx = self._model.index(0, 0)
                if idx.isValid():
                    prompt = idx.data(Qt.ItemDataRole.UserRole)
                    if prompt:
                        self.prompt_selected.emit(prompt)
                self.hide()
                return True
            if event.key() == Qt.Key.Key_Down:
                idx = self._list.currentIndex()
                next_row = (idx.row() + 1) if idx.isValid() else 0
                if next_row < self._model.rowCount():
                    self._list.setCurrentIndex(self._model.index(next_row, 0))
                return True
            if event.key() == Qt.Key.Key_Up:
                idx = self._list.currentIndex()
                if idx.isValid() and idx.row() > 0:
                    self._list.setCurrentIndex(self._model.index(idx.row() - 1, 0))
                return True
        return super().eventFilter(obj, event)


def _truncate(text: str, max_len: int) -> str:
    single_line = text.replace("\n", " ").strip()
    if len(single_line) <= max_len:
        return single_line
    return single_line[:max_len - 1] + "…"
