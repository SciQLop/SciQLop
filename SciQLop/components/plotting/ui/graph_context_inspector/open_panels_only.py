"""Properties lists the panels SciQLop has open, the ones its API knows.

Every SciQLopMultiPlotPanel adds itself to PlotsModel when it is made, also one that a plugin keeps in a window of
its own: a row nobody can find on screen, whose removal would break that window.
"""
from __future__ import annotations

from typing import Callable, List

from PySide6.QtCore import QModelIndex, QObject, QTimer, Slot
from PySide6.QtWidgets import QTreeView, QWidget

from SciQLopPlots import PlotsModel


class _OpenPanelsOnly(QObject):
    def __init__(self, tree: QTreeView, open_panels: Callable[[], List[QWidget]]):
        super().__init__(tree)
        self._tree, self._open_panels = tree, open_panels
        tree.model().rowsInserted.connect(self._on_rows_inserted)

    @Slot(QModelIndex, int, int)
    def _on_rows_inserted(self, parent: QModelIndex, first: int, last: int) -> None:
        """Hides without looking: the panel is still being constructed, no Python object may be made for it."""
        if parent.isValid():
            return
        for row in range(first, last + 1):
            self._tree.setRowHidden(row, QModelIndex(), True)
        QTimer.singleShot(0, self, self.refresh)

    @Slot()
    def refresh(self) -> None:
        model, panels = self._tree.model(), self._open_panels()
        for row in range(model.rowCount()):
            listed = _is_in(PlotsModel.object(model.index(row, 0)), panels)
            self._tree.setRowHidden(row, QModelIndex(), not listed)


def _is_in(widget, panels: List[QWidget]) -> bool:
    return widget is not None and any(panel is widget or panel.isAncestorOf(widget) for panel in panels)


def list_open_panels_only(properties_panel, open_panels: Callable[[], List[QWidget]], changed) -> None:
    """``changed``: the signal that tells the open panels are others now."""
    from SciQLopPlots import PlotsTreeView
    listed = _OpenPanelsOnly(properties_panel.findChild(PlotsTreeView), open_panels)
    changed.connect(listed.refresh)
    listed.refresh()
