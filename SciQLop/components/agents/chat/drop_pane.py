"""The conversation and its input box, as one place to drop things on."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget

from .dropped import dropped, is_from_sciqlop
from .input_box import ChatInput

_MOST_THINGS = 20


class DropPane(QWidget):
    refused = Signal(str)  # why

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.input: ChatInput | None = None

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if self.input.isEnabled() and (is_from_sciqlop(mime) or self.input.canInsertFromMimeData(mime)):
            self._take_a_copy(event)

    def dropEvent(self, event) -> None:
        self._take_a_copy(event)
        if not is_from_sciqlop(event.mimeData()):
            self.input.insertFromMimeData(event.mimeData())
            return
        things = dropped(event.mimeData())
        if len(things) > _MOST_THINGS:
            self.refused.emit(f"That's {len(things)} things, and a message takes {_MOST_THINGS} at most. "
                              "Drop their catalogue or folder instead.")
        elif things:
            self.input.add_names(things)

    @staticmethod
    def _take_a_copy(event) -> None:
        """Never a move: the list it came from would remove what was dragged."""
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
