"""What the tools of an agent changed on the plot panels during one answer, and how to take it back.

Each call is compared with the panels as they were right before it, so what the user does in between stays theirs."""
from __future__ import annotations

import asyncio
import math
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from SciQLop.components.sciqlop_logging import getLogger
from SciQLop.components.plotting.panel_introspection import plot_graphs
from SciQLop.components.plotting.panel_template import PlotModel, restore_plot, restore_timeseries, saved_plot
from SciQLop.core import TimeRange
from SciQLop.core.graph_context import graph_name

log = getLogger(__name__)

_USER_MAY_HAVE_ACTED_S = 2.  # in a call that lasts longer, a new plot may be the user's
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


@dataclass(frozen=True)
class _Call:
    before: _Panels
    after: _Panels
    seconds: float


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


def _saved(plot) -> Optional[PlotModel]:
    try:
        return saved_plot(plot, tell=log.debug)
    except Exception:
        log.debug("a plot the agent may remove can't be brought back", exc_info=True)
        return None


def _plot_state(plot) -> _Plot:
    curves = plot_graphs(plot)
    return _Plot(_id_of(plot), tuple(map(_id_of, curves)), tuple(axis.log() for axis in _axes(plot)),
                 tuple(map(graph_name, curves)), _saved(plot))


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
        self._calls: List[_Call] = []
        self.clock = time.monotonic

    def _widgets(self) -> Dict[str, Any]:
        window = self._main_window
        return _by_id(map(window.plot_panel, window.plot_panels())) if window is not None else {}

    def _panels(self) -> _Panels:
        return {panel_id: _panel_state(panel) for panel_id, panel in self._widgets().items()}

    def _seen(self) -> Optional[_Panels]:
        """None if they can't be read: a tool never fails because its changes can't be undone."""
        try:
            return self._panels()
        except Exception:
            log.error("the panels can't be read: what the agent does now can't be undone", exc_info=True)
            return None

    @contextmanager
    def watching(self):
        before, start = self._seen(), self.clock()
        try:
            yield
        finally:
            after = self._seen()
            if before is not None and after is not None \
                    and any(before.get(panel_id) != panel for panel_id, panel in after.items()):
                self._calls.append(_Call(before, after, self.clock() - start))

    def _made(self) -> set:
        return {panel_id for call in self._calls for panel_id in call.after.keys() - call.before.keys()}

    def _changed(self) -> set:
        """Those that existed, and don't end as they were."""
        first: _Panels = {}
        last: _Panels = {}
        for call in self._calls:
            for panel_id in call.before.keys() & call.after.keys():
                if call.before[panel_id] != call.after[panel_id]:
                    first.setdefault(panel_id, call.before[panel_id])
                    last[panel_id] = call.after[panel_id]
        return {panel_id for panel_id in first if first[panel_id] != last[panel_id]} - self._made()

    def summary(self) -> str:
        """"Changed Panel0, made Panel1"; empty when there is nothing to undo."""
        names = {panel_id: panel.name for call in self._calls for panel_id, panel in call.after.items()}
        told = [f"{verb} {_join(sorted(names[panel_id] for panel_id in ids))}"
                for verb, ids in (("changed", self._changed()), ("made", self._made())) if ids]
        sentence = ", ".join(told)
        return sentence[:1].upper() + sentence[1:]

    def maybe_the_users(self) -> str:
        """What Undo removes that came while a long call ran, and may be the user's: '"n" and "v" of Panel0'."""
        shown = self._widgets()
        found = []
        for call in self._calls:
            if call.seconds < _USER_MAY_HAVE_ACTED_S:
                continue
            for panel_id in call.after.keys() & shown.keys():
                names = _new_curves(call.before.get(panel_id), call.after[panel_id], shown[panel_id])
                if names:
                    found.append(f"{_join([_quoted(name) for name in names])} of {shown[panel_id].objectName()}")
        return _join(list(dict.fromkeys(found)))

    def undo(self) -> List[str]:
        """Take the calls back, last one first. Returns what could not be."""
        made, calls, self._calls = self._made(), self._calls, []
        problems: List[str] = []
        for call in reversed(calls):
            for panel_id, panel in call.after.items():
                if panel_id not in call.before or call.before[panel_id] != panel:
                    problems += self._undo_on(panel_id, call.before.get(panel_id), panel, panel_id in made)
        return list(dict.fromkeys(problems))

    def _undo_on(self, panel_id: str, before: Optional[_Panel], after: _Panel, made: bool) -> List[str]:
        widget = self._widgets().get(panel_id)
        if widget is None:
            return [] if made else [f"{after.name} is closed"]
        name = widget.objectName()
        try:
            return self._close(widget, after) if before is None else _take_back(widget, before, after)
        except Exception as error:
            log.error("undo on %s failed", name, exc_info=True)
            return [f"{name} could not be put back ({error})"]

    def _close(self, widget, made: _Panel) -> List[str]:
        known = {plot.id: plot for plot in made.plots}
        if any(plot_id not in known or _added_by_user(plot, known[plot_id])
               for plot_id, plot in _by_id(widget.plots()).items()):
            _take_back(widget, _Panel("", None, ()), made)
            return [f"{widget.objectName()} stays open: it has things you added"]
        self._main_window.remove_panel(widget)
        return []


def _new_curves(before: Optional[_Panel], after: _Panel, shown) -> List[str]:
    had = {curve for plot in before.plots for curve in plot.curves} if before is not None else set()
    still = {curve for plot in shown.plots() for curve in _by_id(plot_graphs(plot))}
    return [name for plot in after.plots for curve, name in zip(plot.curves, plot.names)
            if curve not in had and curve in still]


def _added_by_user(plot, known: _Plot) -> bool:
    return bool(_by_id(plot_graphs(plot)).keys() - set(known.curves))


def _take_back(panel, before: _Panel, after: _Panel) -> List[str]:
    problems = []
    was, became = ({plot.id: plot for plot in state.plots} for state in (before, after))
    for plot_id, plot in _by_id(panel.plots()).items():
        if plot_id in was and plot_id in became:
            problems += _take_back_plot(panel, plot, was[plot_id], became[plot_id])
        elif plot_id in became and _added_by_user(plot, became[plot_id]):
            _remove_curves(plot, became[plot_id].curves)
            problems.append(f"a plot of {panel.objectName()} stays: it has curves you added")
        elif plot_id in became:
            panel.remove_plot(plot)
    order = [plot.id for plot in before.plots]
    if [plot_id for plot_id in order if plot_id in became] != [plot.id for plot in after.plots if plot.id in was]:
        _put_in_order(panel, order)
    for plot in before.plots:
        if plot.id not in became and plot.id not in _order(panel):  # a call that overlapped may have it back already
            problems += _bring_back(panel, plot, plot.curves)
            _put_beside_its_neighbour(panel, plot.id, order)
    if before.time_range is not None and before.time_range != after.time_range:
        panel.set_time_axis_range(TimeRange(*before.time_range))
    return problems


def _remove_curves(plot, curves: Iterable[str]) -> None:
    for curve_id, curve in _by_id(plot_graphs(plot)).items():
        if curve_id in curves:
            plot.remove(curve)


def _take_back_plot(panel, plot, was: _Plot, became: _Plot) -> List[str]:
    _remove_curves(plot, set(became.curves) - set(was.curves))
    shown = _by_id(plot_graphs(plot))
    lost = tuple(curve for curve in was.curves if curve not in became.curves and curve not in shown)
    problems = _bring_back(panel, was, lost, plot) if lost else []
    if was.log_axes != became.log_axes:
        for axis, log in zip(_axes(plot), was.log_axes):
            axis.set_log(log)
    return problems


def _bring_back(panel, was: _Plot, curves: Tuple[str, ...], plot=None) -> List[str]:
    """A plot (in *plot*: only some *curves* of it) that is gone, from its products."""
    name = dict(zip(was.curves, was.names))
    if was.model is None or (plot is not None and was.model.kind != PlotModel().kind):
        return [f"{_join([_quoted(name[c]) for c in curves]) or 'a plot'} of {panel.objectName()} can't come back"]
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


def _order(panel) -> List[str]:
    return [_id_of(plot) for plot in panel.plots()]


def _put_in_order(panel, wanted: List[str]) -> None:
    wanted = [plot_id for plot_id in wanted if plot_id in _order(panel)]
    if [plot_id for plot_id in _order(panel) if plot_id in wanted] != wanted:
        for index, plot_id in enumerate(wanted):
            panel.move_plot(_order(panel).index(plot_id), index)


def _put_beside_its_neighbour(panel, plot_id: str, order: List[str]) -> None:
    """After the plot it came after, wherever the user moved that one."""
    now = _order(panel)
    if plot_id not in now:
        return
    now.remove(plot_id)
    place = order.index(plot_id)
    above = next((now.index(p) + 1 for p in reversed(order[:place]) if p in now), None)
    below = next((now.index(p) for p in order[place + 1:] if p in now), len(now))
    panel.move_plot(_order(panel).index(plot_id), below if above is None else above)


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
