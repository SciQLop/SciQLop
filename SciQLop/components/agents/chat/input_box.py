"""The chat's input box: text, pasted images, `/` completion and prompt history."""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Iterable, List

from PySide6.QtCore import QMimeData, QStringListModel, Qt
from PySide6.QtGui import (
    QImage,
    QKeyEvent,
    QStandardItem,
    QStandardItemModel,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QCompleter,
    QLineEdit,
    QListView,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from SciQLop.core.ui.shortcuts import native_shortcut_text
from .conversation import Message
from .history import PromptHistory


class ChatInput(QTextEdit):
    _DEFAULT_PLACEHOLDER = (
        "Ask about the current SciQLop state… "
        f"({native_shortcut_text('Ctrl+V')} to paste images, / for commands, "
        f"↑↓ history, {native_shortcut_text('Ctrl+R')} search)"
    )

    def __init__(self, tempdir: Path, parent=None):
        super().__init__(parent)
        self._tempdir = Path(tempdir)
        self._tempdir.mkdir(parents=True, exist_ok=True)
        self._pending_images: List[str] = []
        self.setPlaceholderText(self._DEFAULT_PLACEHOLDER)
        self.setAcceptRichText(False)

        self._completer_model = QStringListModel([], self)
        self._completer = QCompleter(self._completer_model, self)
        self._completer.setWidget(self)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.activated.connect(self._insert_completion)

        self._history = PromptHistory()
        self._history_index = -1
        self._draft = ""

        self._search_popup: _HistorySearchPopup | None = None

    def set_completions(self, words: List[str]) -> None:
        self._completer_model.setStringList(sorted(set(words)))

    def _current_slash_token(self) -> str:
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.LineUnderCursor)
        line = cursor.selectedText()
        stripped = line.lstrip()
        if not stripped.startswith("/"):
            return ""
        token = stripped.split(" ", 1)[0]
        return token

    def _insert_completion(self, completion: str) -> None:
        cursor = self.textCursor()
        token = self._current_slash_token()
        if not token:
            cursor.insertText(completion + " ")
            return
        for _ in range(len(token)):
            cursor.deletePreviousChar()
        cursor.insertText(completion + " ")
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
        popup = self._completer.popup()
        if popup and popup.isVisible():
            if event.key() in (
                Qt.Key.Key_Return,
                Qt.Key.Key_Enter,
                Qt.Key.Key_Tab,
                Qt.Key.Key_Escape,
                Qt.Key.Key_Up,
                Qt.Key.Key_Down,
            ):
                event.ignore()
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

        super().keyPressEvent(event)
        token = self._current_slash_token()
        if len(token) >= 1 and self._completer_model.rowCount() > 0:
            self._completer.setCompletionPrefix(token)
            rect = self.cursorRect()
            rect.setWidth(
                self._completer.popup().sizeHintForColumn(0)
                + self._completer.popup().verticalScrollBar().sizeHint().width()
            )
            self._completer.complete(rect)
        else:
            if popup:
                popup.hide()

    def _cursor_on_first_line(self) -> bool:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfLine)
        return cursor.atStart()

    def _cursor_on_last_line(self) -> bool:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.EndOfLine)
        return cursor.atEnd()

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        if source.hasImage() or source.hasUrls():
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        if source.hasImage():
            image = source.imageData()
            if isinstance(image, QImage) and not image.isNull():
                self._attach_image(image)
                return
        if source.hasUrls():
            handled = False
            for url in source.urls():
                if url.isLocalFile():
                    path = url.toLocalFile()
                    if self._looks_like_image(path):
                        image = QImage(path)
                        if not image.isNull():
                            self._attach_image(image)
                            handled = True
            if handled:
                return
        super().insertFromMimeData(source)

    def _attach_image(self, image: QImage) -> None:
        path = self._tempdir / f"paste_{uuid.uuid4().hex}.png"
        if not image.save(str(path), "PNG"):
            return
        self._pending_images.append(str(path))
        cursor = self.textCursor()
        cursor.insertText(f"{self._image_mark(path)} ")
        self.setTextCursor(cursor)

    @staticmethod
    def _looks_like_image(path: str) -> bool:
        return Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}

    def payload(self) -> Message:
        body = self.toPlainText()
        images = tuple(path for path in self._pending_images if self._image_mark(path) in body)
        for path in images:
            body = body.replace(self._image_mark(path), "")
        return Message(body.strip(), images)

    def set_payload(self, message: Message) -> None:
        self._pending_images = list(message.images)
        self._history_index = -1
        self._draft = ""
        self.setPlainText(" ".join([message.text, *map(self._image_mark, message.images)]).strip())
        self.moveCursor(QTextCursor.MoveOperation.End)

    def remember(self, prompts: Iterable[str]) -> None:
        for prompt in prompts:
            self._history.add(prompt)

    @staticmethod
    def _image_mark(path: str) -> str:
        return f"[image:{Path(path).name}]"

    def take_payload(self) -> tuple[str, List[str]]:
        body, images = self.payload().text, list(self.payload().images)
        self._pending_images.clear()
        self.clear()
        self._history_index = -1
        self._draft = ""
        if body:
            self._history.add(body)
        return body, images


class _HistorySearchPopup(QWidget):
    """Overlay popup for fuzzy-searching prompt history (Ctrl+R)."""

    from PySide6.QtCore import Signal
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
