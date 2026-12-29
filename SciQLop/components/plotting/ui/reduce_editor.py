"""The editor that turns data with several axes besides time (a particle distribution) into a spectrogram or a
line: one row per axis, keep it, pick one value, or sum, average or integrate it, optionally over part of it.
Applying replaces the curve by the same product with that ``reduce`` list (see backend/axes_reduction.py)."""
from __future__ import annotations

import json
import threading
from typing import Callable, Optional, Sequence

import shiboken6
from PySide6.QtCore import QObject, QPoint, Signal, Slot
from PySide6.QtWidgets import (QComboBox, QGridLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from SciQLop.components.plotting.backend.axes_reduction import (
    MODES, AxisChoice, AxisInfo, choices_from, default_choices, kept, operations, show_as_from, show_as_operations)
from SciQLop.components.plotting.ui.property_menus import EditorWindow
from SciQLop.core.graph_context import context_of, graph_name, rich_of

MODE_LABELS = {"keep": "Keep", "value": "One value", "sum": "Sum", "mean": "Average", "integrate": "Integrate"}
SHOW_AS = ((None, "Values as stored"), ("e2", "Energy flux shape (values × E²)"),
           ("proton", "Energy flux of protons"), ("electron", "Energy flux of electrons"),
           ("alpha", "Energy flux of alpha particles"), ("oxygen+", "Energy flux of O⁺ ions"))


class ReductionRequest(QObject):
    """Asks, once, for a reduction of a curve's data. ``ask`` runs on the fetch thread and can come before the
    curve's plot exists: it is held until ``attach``."""

    needed = Signal(object)

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._axes = None
        self._attached = False

    def ask(self, axes) -> None:
        with self._lock:
            if self._axes is not None:
                return
            self._axes, attached = axes, self._attached
        if attached and shiboken6.isValid(self):
            self.needed.emit(axes)

    def attach(self, slot: Callable) -> None:
        """``slot``: a bound method of a QObject, so it runs in that object's thread and goes away with it."""
        self.needed.connect(slot)
        with self._lock:
            self._attached, axes = True, self._axes
        if axes is not None:
            self.needed.emit(axes)


def _number(text: str) -> Optional[float]:
    text = text.strip()
    return float(text) if text else None


class _AxisRow:
    def __init__(self, grid: QGridLayout, row: int, axis: AxisInfo, choice: AxisChoice, changed: Callable):
        self.axis = axis
        unit = f" ({axis.unit})" if axis.unit else ""
        grid.addWidget(QLabel(f"{axis.name or f'Axis {row}'}{unit}"), row, 0)
        self.mode = QComboBox()
        for mode in MODES:
            self.mode.addItem(MODE_LABELS[mode], mode)
        self.mode.setCurrentIndex(MODES.index(choice.mode))
        grid.addWidget(self.mode, row, 1)
        self.value = self._edit(f"{axis.lo:g} to {axis.hi:g}", choice.value)
        lo, hi = choice.range or (None, None)
        self.lo, self.hi = self._edit(f"{axis.lo:g}", lo), self._edit(f"{axis.hi:g}", hi)
        self.range = QWidget()
        range_layout = QGridLayout(self.range)
        range_layout.setContentsMargins(0, 0, 0, 0)
        for column, widget in enumerate((QLabel("from"), self.lo, QLabel("to"), self.hi)):
            range_layout.addWidget(widget, 0, column)
        grid.addWidget(self.value, row, 2)
        grid.addWidget(self.range, row, 2)
        for signal in (self.mode.currentIndexChanged, self.value.textChanged, self.lo.textChanged,
                       self.hi.textChanged):
            signal.connect(changed)
        self.mode.currentIndexChanged.connect(self._show_inputs)
        self._show_inputs()

    @staticmethod
    def _edit(placeholder: str, value: Optional[float]) -> QLineEdit:
        edit = QLineEdit("" if value is None else f"{value:g}")
        edit.setPlaceholderText(placeholder)
        return edit

    def _show_inputs(self) -> None:
        picks_one = self.mode.currentData() == "value"
        self.value.setVisible(picks_one)
        self.range.setVisible(not picks_one)

    def choice(self) -> AxisChoice:
        """Raises ValueError, naming the axis, when a number cannot be read."""
        try:
            return self._choice()
        except ValueError:
            raise ValueError(f"{self.axis.name or 'an axis'}: type a number, like 1e3") from None

    def _choice(self) -> AxisChoice:
        mode = self.mode.currentData()
        if mode == "value":
            value = _number(self.value.text())
            if value is None:
                raise ValueError
            return AxisChoice("value", value=value)
        lo, hi = _number(self.lo.text()), _number(self.hi.text())
        if lo is None and hi is None:
            return AxisChoice(mode)
        return AxisChoice(mode, range=(self.axis.lo if lo is None else lo, self.axis.hi if hi is None else hi))


class ReduceEditor(QWidget):
    def __init__(self, axes: Sequence[AxisInfo], choices: Optional[list[AxisChoice]],
                 apply: Callable[[list, bool], None], parent: Optional[QWidget] = None, show_as: Optional[str] = None):
        super().__init__(parent)
        self._axes, self._apply = tuple(axes), apply
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("A plot shows time and at most one more axis. "
                                "Choose what to do with each axis of this data:"))
        grid = QGridLayout()
        self.rows = [_AxisRow(grid, i + 1, axis, choice, self._update)
                     for i, (axis, choice) in enumerate(zip(self._axes, choices or default_choices(axes)))]
        layout.addLayout(grid)
        self.show_as = self._show_as_box(show_as)
        layout.addWidget(self.show_as)
        if choices is None:
            layout.addWidget(QLabel("The current reduction has steps this editor cannot show: "
                                    "applying replaces them."))
        self.status = QLabel()
        layout.addWidget(self.status)
        self.apply_button = QPushButton("Apply")
        self.apply_button.clicked.connect(self._on_apply)
        layout.addWidget(self.apply_button)
        self._update()

    def _show_as_box(self, current: Optional[str]) -> QComboBox:
        box = QComboBox()
        box.setToolTip("A phase space density kept along its energy axis can be shown as an energy flux, "
                       "like the instrument's omni spectrogram: f × 2E²/m² for the chosen particle.")
        for data, label in SHOW_AS:
            box.addItem(label, data)
        box.setCurrentIndex(max(box.findData(current), 0))
        box.currentIndexChanged.connect(self._update)
        return box

    def _energy_flux_possible(self, choices: list[AxisChoice]) -> bool:
        kept_axes = [axis for axis, c in zip(self._axes, choices) if c.mode == "keep"]
        return len(kept_axes) == 1 and kept_axes[0].energy_flux

    def choices(self) -> list[AxisChoice]:
        return [row.choice() for row in self.rows]

    def _verdict(self) -> tuple[str, bool]:
        try:
            choices = self.choices()
        except ValueError as e:
            return str(e), False
        kept_axes = [row.axis.name for row, c in zip(self.rows, choices) if c.mode == "keep"]
        if len(kept_axes) > 1:
            return "Keep at most one axis.", False
        return (f"Gives a spectrogram over {kept_axes[0]}." if kept_axes else "Gives a line."), True

    def _update(self) -> None:
        try:
            self.show_as.setEnabled(self._energy_flux_possible(self.choices()))
        except ValueError:
            pass
        text, ok = self._verdict()
        self.status.setText(text)
        self.apply_button.setEnabled(ok)

    def _on_apply(self) -> None:
        choices = self.choices()
        show_as = self.show_as.currentData() if self.show_as.isEnabled() else None
        self._apply(operations(self._axes, choices) + show_as_operations(show_as), kept(choices) == 1)


def _hide_unused_right_axis(plot) -> None:
    """A removed colour map leaves its energy axis on the right of the plot; a new one shows it again."""
    from SciQLop.components.plotting.panel_introspection import plot_graphs
    right = plot.y2_axis()
    if not any(g.y_axis() is right for g in plot_graphs(plot)):
        right.set_visible(False)


def replot_reduced(plot, graph, ops: list, spectrogram: bool):
    """Replaces ``graph`` by the same product reduced with ``ops``: a colour map and a line are different graphs."""
    from SciQLop.components.plotting.ui.time_sync_panel import plot_product
    path = graph.property("sqp_product_path")
    ctx = context_of(graph)
    inputs = dict(ctx.knobs) if ctx is not None and ctx.knobs else None
    time_offset = float(graph.property("sqp_time_offset") or 0.0)
    plot.remove(graph)
    _hide_unused_right_axis(plot)
    return plot_product(plot, path.split("//"), reduce=ops, spectrogram=spectrogram, product_inputs=inputs,
                        time_offset=time_offset)


def open_reduce_editor(plot, graph, axes: Sequence[AxisInfo], global_pos: Optional[QPoint] = None) -> EditorWindow:
    current = json.loads(graph.property("sqp_reduce") or "[]")
    choices = choices_from(axes, current) if current else default_choices(axes)

    def build(parent):
        return ReduceEditor(axes, choices, lambda ops, spectrogram: replot_reduced(plot, graph, ops, spectrogram),
                            parent, show_as=show_as_from(current))

    window = EditorWindow(f"Reduce {graph_name(graph)}", graph, build, plot)
    window.move(global_pos if global_pos is not None else plot.mapToGlobal(plot.rect().center()))
    window.show()
    return window


class ReductionPrompt(QObject):
    """Opens the editor over ``plot`` when ``graph``'s data needs reducing; a child of the graph, gone with it."""

    def __init__(self, plot, graph):
        super().__init__(graph)
        self._plot = plot

    @Slot(object)
    def open(self, axes) -> None:
        open_reduce_editor(self._plot, self.parent(), axes)


def reducible_graphs(plot) -> list[tuple[object, tuple]]:
    """The curves of ``plot`` whose data has axes besides time, with those axes."""
    from SciQLop.components.plotting.panel_introspection import plot_graphs
    graphs = [(g, getattr(getattr(rich_of(g), "fetch_callback", None), "source_axes", ())) for g in plot_graphs(plot)]
    return [(g, axes) for g, axes in graphs if axes]
