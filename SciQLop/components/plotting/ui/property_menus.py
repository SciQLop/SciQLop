"""Right-click 'Properties ▸' and 'Inputs ▸' submenus for the plot under the mouse.

Each entry opens, in a small window at the mouse, the same editor the inspector shows:
the plotting library's property editor for the plot, an axis or a curve, or the
'Adjustable inputs' box for a curve's inputs. Both edit the same object, so the
inspector stays in step.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QFrame, QMenu, QVBoxLayout, QWidget

from SciQLop.core.graph_context import graph_name
from SciQLop.components.plotting.panel_introspection import plot_graphs

AXES = (("X axis", "x_axis"), ("Y axis", "y_axis"), ("Right Y axis", "y2_axis"), ("Colour axis", "z_axis"))


class EditorWindow(QFrame):
    """A small window holding one editor, opened at the mouse. A tool window, not a pop-up:
    a pop-up closes on any click elsewhere, which deleted it while the colour dialog it had
    opened was still running. It closes with Escape, or when what it edits goes away."""

    def __init__(self, title: str, target, build: Callable[[QWidget], QWidget], parent: QWidget):
        super().__init__(parent, Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(title)
        self.target = target
        QVBoxLayout(self).addWidget(build(self))
        target.destroyed.connect(self.close)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Cancel):
            self.close()
        else:
            super().keyPressEvent(event)


def _visible_axes(plot) -> list[tuple[str, object]]:
    axes = [(label, getattr(plot, getter, lambda: None)()) for label, getter in AXES]
    return [(label, axis) for label, axis in axes if axis is not None and axis.visible()]


def _styled_parts(graph) -> list[tuple[str, object]]:
    """A line graph's look (colour, width, style) is set per component (Bx, By, Bz);
    a colour map has no components and carries its look itself."""
    components = graph.components() if hasattr(graph, "components") else []
    return [(c.name(), c) for c in components] or [(graph_name(graph), graph)]


def _property_targets(plot) -> list[tuple[str, object]]:
    curves = [part for g in plot_graphs(plot) for part in _styled_parts(g)]
    return [("This plot", plot), *_visible_axes(plot), *curves]


def _knob_states(plot) -> list[tuple[str, object]]:
    states = [(graph_name(g), getattr(g, "_knob_state", None)) for g in plot_graphs(plot)]
    return [(name, state) for name, state in states if state is not None and state.specs]


def _property_editor(target):
    def build(parent):
        from SciQLopPlots import DelegateRegistry
        return DelegateRegistry.instance().create_delegate(target, parent)
    return build


def _knobs_editor(state, name):
    def build(parent):
        from SciQLop.components.plotting.ui.knob_inspector.section import KnobsSection
        return KnobsSection(state, graph_name=name, parent=parent)
    return build


def _open(title, target, build, parent, global_pos: QPoint) -> EditorWindow:
    window = EditorWindow(title, target, build, parent)
    window.move(global_pos)
    window.show()
    return window


def _add_submenu(menu: QMenu, title: str, tooltip: str, entries, parent, global_pos) -> None:
    if not entries:
        return
    sub = menu.addMenu(title)
    sub.setToolTipsVisible(True)
    sub.menuAction().setToolTip(tooltip)
    for label, target, build in entries:
        sub.addAction(label).triggered.connect(
            lambda _checked=False, lb=label, t=target, b=build: _open(lb, t, b, parent, global_pos))


def add_property_menus(menu: QMenu, plot, parent: QWidget, global_pos: QPoint) -> None:
    """Append 'Properties ▸' (plot, visible axes, curves) and 'Inputs ▸' (curves with inputs)."""
    _add_submenu(menu, "Properties", "Edit the look of this plot, one of its axes or one of its curves.",
                 [(label, t, _property_editor(t)) for label, t in _property_targets(plot)], parent, global_pos)
    _add_submenu(menu, "Inputs", "Change the adjustable inputs of a curve in this plot.",
                 [(name, state, _knobs_editor(state, name)) for name, state in _knob_states(plot)],
                 parent, global_pos)
