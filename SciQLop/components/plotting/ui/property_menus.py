"""Right-click 'Properties ▸', 'Inputs ▸' and 'Reduce ▸' submenus for the plot under the mouse.

Each entry opens, in a small window at the mouse, the same editor the inspector shows:
the plotting library's property editor for the plot, an axis or a curve, or the
'Adjustable inputs' box for a curve's inputs. Both edit the same object, so the
inspector stays in step.
"""
from __future__ import annotations

from typing import Callable, NamedTuple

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


class Entry(NamedTuple):
    label: str   # in the menu
    title: str   # of the editor's window
    target: object


def _visible_axes(plot) -> list[Entry]:
    axes = [(label, getattr(plot, getter, lambda: None)()) for label, getter in AXES]
    return [Entry(label, label, axis) for label, axis in axes if axis is not None and axis.visible()]


def _curve(graph) -> Entry | tuple[str, list[Entry]]:
    """A line graph's look (colour, width, style) is set per component: a submenu of them, named after
    the curve. A curve of one component, or a colour map (which has none), is one entry."""
    name = graph_name(graph)
    components = graph.components() if hasattr(graph, "components") else []
    if len(components) > 1:
        return name, [Entry(c.name(), f"{name} › {c.name()}", c) for c in components]
    return Entry(name, name, components[0] if components else graph)


def _pane_curves(pane) -> list[Entry]:
    """A projection's curve is drawn by one curve per pane, whose component has the name people know."""
    return [Entry(c.name(), c.name(), c) for g in plot_graphs(pane) for c in g.components()]


def _knob_states(plot) -> list[Entry]:
    states = [(graph_name(g), getattr(g, "_knob_state", None)) for g in plot_graphs(plot)]
    return [Entry(name, name, state) for name, state in states if state is not None and state.specs]


def _property_editor(entry: Entry):
    def build(parent):
        from SciQLopPlots import DelegateRegistry
        return DelegateRegistry.instance().create_delegate(entry.target, parent)
    return build


def _knobs_editor(entry: Entry):
    def build(parent):
        from SciQLop.components.plotting.ui.knob_inspector.section import KnobsSection
        return KnobsSection(entry.target, graph_name=entry.title, parent=parent)
    return build


def _open(entry: Entry, editor, parent, global_pos: QPoint) -> EditorWindow:
    window = EditorWindow(entry.title, entry.target, editor(entry), parent)
    window.move(global_pos)
    window.show()
    return window


def _add_entries(menu: QMenu, entries, editor, parent, global_pos) -> None:
    for entry in entries:
        if isinstance(entry, Entry):
            menu.addAction(entry.label).triggered.connect(
                lambda _checked=False, e=entry: _open(e, editor, parent, global_pos))
        else:
            label, children = entry
            _add_entries(menu.addMenu(label), children, editor, parent, global_pos)


def _add_submenu(menu: QMenu, title: str, tooltip: str, groups: list[list], editor, parent, global_pos) -> None:
    """``groups``: lists of entries, a separator between two."""
    if not any(groups):
        return
    sub = menu.addMenu(title)
    sub.setToolTipsVisible(True)
    sub.menuAction().setToolTip(tooltip)
    for group in filter(None, groups):
        if sub.actions():
            sub.addSeparator()
        _add_entries(sub, group, editor, parent, global_pos)


def add_property_menus(menu: QMenu, plot, parent: QWidget, global_pos: QPoint, pane=None) -> None:
    """Append 'Properties ▸' (plot, visible axes, then curves) and 'Inputs ▸' (curves with inputs).
    *pane*: the one under the mouse in a projection *plot*, whose axes and curves are listed."""
    pane = pane or plot
    plot_and_axes = [Entry("This plot", "This plot", plot), *_visible_axes(pane)]
    curves = [_curve(g) for g in plot_graphs(plot)] if pane is plot else _pane_curves(pane)
    _add_submenu(menu, "Properties", "Edit the look of this plot, one of its axes or one of its curves.",
                 [plot_and_axes, curves], _property_editor, parent, global_pos)
    _add_submenu(menu, "Inputs", "Change the adjustable inputs of a curve in this plot.",
                 [_knob_states(plot)], _knobs_editor, parent, global_pos)
    _add_reduce_menu(menu, plot, global_pos)


def _add_reduce_menu(menu: QMenu, plot, global_pos: QPoint) -> None:
    from SciQLop.components.plotting.ui.reduce_editor import open_reduce_editor, reducible_graphs
    reducible = reducible_graphs(plot)
    if not reducible:
        return
    sub = menu.addMenu("Reduce")
    sub.setToolTipsVisible(True)
    sub.menuAction().setToolTip("Choose how a curve's extra axes are reduced: keep one, pick a value, "
                                "sum, average or integrate.")
    for graph, axes in reducible:
        sub.addAction(graph_name(graph)).triggered.connect(
            lambda _checked=False, g=graph, a=axes: open_reduce_editor(plot, g, a, global_pos))
