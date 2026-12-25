"""Something to choose from a list: the agent, its model, its effort, what it may do. Buttons and menus draw it."""
from __future__ import annotations

from typing import Any, Iterable, List, Tuple

from PySide6.QtCore import QObject, Signal

Entry = Tuple[str, Any]  # (label, value)


class Choices(QObject):
    changed = Signal(object)  # the user chose this value
    listed = Signal()         # the entries, or the chosen one, are not the same any more

    def __init__(self, entries: Iterable[Entry] = (), parent=None):
        super().__init__(parent)
        self.entries: List[Entry] = list(entries)
        self.value = self._first()

    def _first(self) -> Any:
        return self.entries[0][1] if self.entries else None

    def values(self) -> List[Any]:
        return [value for _, value in self.entries]

    @property
    def label(self) -> str:
        return next((label for label, value in self.entries if value == self.value), "")

    def set_entries(self, entries: Iterable[Entry], value: Any = None) -> None:
        self.entries = list(entries)
        self.value = value if value in self.values() else self._first()
        self.listed.emit()

    def show(self, value: Any) -> None:
        """Make it the chosen one because it already is, not because the user asks for it."""
        if value in self.values():
            self.value = value
            self.listed.emit()

    def select(self, value: Any) -> None:
        if value == self.value or value not in self.values():
            return
        self.show(value)
        self.changed.emit(value)
