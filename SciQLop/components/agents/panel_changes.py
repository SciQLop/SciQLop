"""What the tools of an agent changed on the plot panels during one answer, and how to take it back.

Each call is compared with the panels as they were right before it, so what the user does in between stays theirs."""
from __future__ import annotations

import asyncio
import math
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from SciQLop.components.plotting.panel_introspection import plot_graphs
from SciQLop.components.plotting.panel_template import PlotModel, restore_plot, restore_timeseries, saved_plot
from SciQLop.core import TimeRange
from SciQLop.core.graph_context import graph_name

_ID = "sciqlop_undo_id"  # names, places and wrappers of plots all change; a property of the widget stays
_TOUCH_PANELS = {f"sciqlop_{name}" for name in (
    "set_time_range", "plot_product", "remove_plot", "remove_graph", "move_plot", "create_panel", "build_panel",
    "exec_python", "run_notebook_cell")}


@dataclass(frozen=True)
class _Plot:
    id: str
    curves: Tuple[str, ...]
    log_axes: Tuple[bool, ...]
    names: Tuple[str, ...] = field(compare=False)
    model: Optional[PlotModel] = field(compare=False)  # its axis ranges follow the data as it loads


@dataclass(frozen=True)
class _Panel:
    name: str = field(compare=False)
    time_range: Optional[Tuple[float, float]]
    plots: Tuple[_Plot, ...]


_Panels = Dict[str, _Panel]


def _id_of(widget) -> str:
    known = widget.property(_ID)
    if not known:
        known = uuid.uuid4().hex
        widget.setProperty(_ID, known)
    return known


def _by_id(widgets: Iterable) -> Dict[str, Any]:
    return {_id_of(widget): widget for widget in widgets}


def _axes(plot) -> list:
    return [axis for axis in (plot.y_axis(), plot.y2_axis(), plot.z_axis()) if axis is not None] \
        if hasattr(plot, "y2_axis") else []


def _plot_state(plot) -> _Plot:
    curves = plot_graphs(plot)
    return _Plot(_id_of(plot), tuple(map(_id_of, curves)), tuple(axis.log() for axis in _axes(plot)),
                 tuple(map(graph_name, curves)), saved_plot(plot))


def _panel_state(panel) -> _Panel:
    shown = panel.time_axis_range()
    time_range = (float(shown.start()), float(shown.stop()))
    return _Panel(panel.objectName(), time_range if all(map(math.isfinite, time_range)) else None,
                  tuple(map(_plot_state, panel.plots())))


def _join(names: List[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), *names[-1:]]))


class PanelChanges:
    def __init__(self, main_window):
        self._main_window = main_window
        self._calls: List[Tuple[_Panels, _Panels]] = []  # before, after

    def _widgets(self) -> Dict[str, Any]:
        window = self._main_window
        return _by_id(map(window.plot_panel, window.plot_panels())) if window is not None else {}

    def _panels(self) -> _Panels:
        return {panel_id: _panel_state(panel) for panel_id, panel in self._widgets().items()}

    @contextmanager
    def watching(self):
        before = self._panels()
        try:
            yield
        finally:
            after = self._panels()
            if any(before.get(panel_id) != panel for panel_id, panel in after.items()):
                self._calls.append((before, after))

    def _made(self) -> set:
        return {panel_id for before, after in self._calls for panel_id in after.keys() - before.keys()}

    def _changed(self) -> set:
        """Those that existed, and don't end as they were."""
        first: _Panels = {}
        last: _Panels = {}
        for before, after in self._calls:
            for panel_id in before.keys() & after.keys():
                if before[panel_id] != after[panel_id]:
                    first.setdefault(panel_id, before[panel_id])
                    last[panel_id] = after[panel_id]
        return {panel_id for panel_id in first if first[panel_id] != last[panel_id]} - self._made()

    def summary(self) -> str:
        """"Changed Panel0, made Panel1"; empty when there is nothing to undo."""
        names = {panel_id: panel.name for _before, after in self._calls for panel_id, panel in after.items()}
        told = [f"{verb} {_join(sorted(names[panel_id] for panel_id in ids))}"
                for verb, ids in (("changed", self._changed()), ("made", self._made())) if ids]
        sentence = ", ".join(told)
        return sentence[:1].upper() + sentence[1:]

    def undo(self) -> List[str]:
        """Take the calls back, last one first. Returns what could not be."""
        made, problems = self._made(), []
        for before, after in reversed(self._calls):
            for panel_id, panel in after.items():
                widget = self._widgets().get(panel_id)
                if panel_id not in before:
                    problems += self._close(widget, panel)
                elif before[panel_id] == panel:
                    continue
                elif widget is not None:
                    problems += _take_back(widget, before[panel_id], panel)
                elif panel_id not in made:
                    problems.append(f"{panel.name} is closed")
        self._calls = []
        return list(dict.fromkeys(problems))

    def _close(self, widget, made: _Panel) -> List[str]:
        if widget is None:
            return []
        if _by_id(widget.plots()).keys() - {plot.id for plot in made.plots}:
            _take_back(widget, _Panel("", None, ()), made)
            return [f"{widget.objectName()} stays open: it has plots you added"]
        self._main_window.remove_panel(widget)
        return []


def _take_back(panel, before: _Panel, after: _Panel) -> List[str]:
    problems = []
    was, became = ({plot.id: plot for plot in state.plots} for state in (before, after))
    for plot_id, plot in _by_id(panel.plots()).items():
        if plot_id in became and plot_id not in was:
            panel.remove_plot(plot)
        elif plot_id in became:
            problems += _take_back_plot(panel, plot, was[plot_id], became[plot_id])
    for plot in before.plots:
        if plot.id not in became:
            problems += _bring_back(panel, plot, plot.curves)
    _put_in_order(panel, [plot.id for plot in before.plots])
    if before.time_range is not None and before.time_range != after.time_range:
        panel.set_time_axis_range(TimeRange(*before.time_range))
    return problems


def _take_back_plot(panel, plot, was: _Plot, became: _Plot) -> List[str]:
    for curve_id, curve in _by_id(plot_graphs(plot)).items():
        if curve_id in became.curves and curve_id not in was.curves:
            plot.remove(curve)
    lost = tuple(curve for curve in was.curves if curve not in became.curves)
    problems = _bring_back(panel, was, lost, plot) if lost else []
    if was.log_axes != became.log_axes:
        for axis, log in zip(_axes(plot), was.log_axes):
            axis.set_log(log)
    return problems


def _bring_back(panel, was: _Plot, curves: Tuple[str, ...], plot=None) -> List[str]:
    """A plot (in *plot*: only some *curves* of it) that is gone, from its products."""
    name = dict(zip(was.curves, was.names))
    if was.model is None or (plot is not None and was.model.kind != PlotModel().kind):
        return [f"{_join([_quoted(name[c]) for c in curves]) or 'A plot'} of {panel.objectName()} can't come back"]
    if was.model.kind != PlotModel().kind:
        found = restore_plot(panel, was.model, [])
        _remember(found if hasattr(found, "setProperty") else panel.plots()[-1], was.id, ())
        return []
    products = dict(zip(was.curves, was.model.products))
    wanted = [c for c in curves if products[c].path]
    problems = [f"{_quoted(name[c])} of {panel.objectName()} can't come back: its data came from Python"
                for c in curves if not products[c].path]
    missing: List[str] = []
    model = was.model.model_copy(update={"products": [products[c] for c in wanted]})
    had = _by_id(plot_graphs(plot)).keys() if plot is not None else ()
    restored = restore_timeseries(panel, model, missing, plot) if wanted else None
    if restored is not None:
        new = [graph for graph in plot_graphs(restored) if graph.property(_ID) not in had]
        back = [c for c in wanted if products[c].path not in missing]
        _remember(restored, was.id, zip(new, back))
    return problems + [f"{path} can't come back to {panel.objectName()}: there is no such product any more"
                       for path in missing]


def _quoted(name: str) -> str:
    return f'"{name}"'


def _remember(plot, plot_id: str, curves: Iterable[Tuple[Any, str]]) -> None:
    """It takes the place of the one that is gone: an earlier call may have to be taken back on it too."""
    plot.setProperty(_ID, plot_id)
    for curve, curve_id in curves:
        curve.setProperty(_ID, curve_id)


def _put_in_order(panel, wanted: List[str]) -> None:
    def order() -> List[str]:
        return [_id_of(plot) for plot in panel.plots()]

    wanted = [plot_id for plot_id in wanted if plot_id in order()]
    if [plot_id for plot_id in order() if plot_id in wanted] == wanted:
        return
    for index, plot_id in enumerate(wanted):
        panel.move_plot(order().index(plot_id), index)


async def _result_of(handler, payload: Dict[str, Any]) -> Any:
    result = handler(payload)
    return await result if asyncio.iscoroutine(result) else result


def _recorded_handler(handler, changes: Callable[[], Optional[PanelChanges]]):
    async def run(payload: Dict[str, Any]) -> Any:
        current = changes()
        if current is None:
            return await _result_of(handler, payload)
        with current.watching():
            return await _result_of(handler, payload)
    return run


def recorded(tools: List[Dict[str, Any]], changes: Callable[[], Optional[PanelChanges]]) -> List[Dict[str, Any]]:
    """The same tools, those that may touch a panel telling the changes of the answer in progress. A tool of a plugin
    may; one of SciQLop that never does is left alone, or what the user does while it runs would count as its doing."""
    return [{**tool, "handler": _recorded_handler(tool["handler"], changes)}
            if tool["gated"] and (tool["name"] in _TOUCH_PANELS or not tool["name"].startswith("sciqlop_")) else tool
            for tool in tools]
