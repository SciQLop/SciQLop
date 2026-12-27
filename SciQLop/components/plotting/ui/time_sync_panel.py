from typing import Optional, List, Union

import contextvars
import functools
import math
import threading
import time as _time
import json
import traceback
from datetime import timedelta
import numpy as np
from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget
from PySide6.QtGui import QColor
from SciQLopPlots import SciQLopMultiPlotPanel, SciQLopTheme, ProductsModel, SciQLopPlot, \
    GraphType, SciQLopNDProjectionPlot, OverlayLevel, OverlaySizeMode, OverlayPosition, \
    SciQLopLineGraph, SciQLopSingleLineGraph, SciQLopWaterfallGraph, SciQLopColorMap

from SciQLop.components.theming import register_icon
from SciQLop.core.product_kinds import product_kind_of
from SciQLop.core import TimeRange
from SciQLop.core import listify
from SciQLop.components import sciqlop_logging
from SciQLop.components.plotting.backend.data_provider import provider_of, DataProvider
from SciQLop.components.plotting.backend.axes_reduction import NeedsReduction
from SciQLop.components.plotting.ui.reduce_editor import ReductionPrompt, ReductionRequest
from SciQLop.components.plotting.backend.color_axis import apply_color_axis
from SciQLop.components.plotting.backend.easy_provider import EasyProvider
from SciQLop.components.plotting.backend.fetch_messages import describe_fetch_error, no_data_message
from SciQLop.components.settings.backend.plot_backend_settings import PlotBackendSettings
from SciQLop.core.graph_context import (
    attach_context, attach_data_meta, build_speasy_ctx, build_provider_ctx, build_vp_ctx,
    build_static_ctx, build_function_ctx, GraphRichRefs,
    graph_name, update_knobs,
)
from SciQLop.user_api.threading import on_main_thread
import weakref

from SciQLop.core.source_kinds import VP
from SciQLop.core.plot_hints import apply_plot_hints, combine_hints, merge_hints, PlotHints
from SciQLop.core.property import SciQLopProperty
from SciQLop.components.plotting.drops import accept_drop_rules
import SciQLop.components.plotting.core_kinds  # noqa: F401  plot_product needs the time-series plot kind
from SciQLop.components.plotting.ui.diagnostic_overlay import overlay_of
from SciQLop.components.plotting.backend.palette import Palette, make_color_list
from SciQLop.components.plotting.ui.product_search_overlay import ProductSearchOverlay
from SciQLop.components.plotting.ui.graph_context_menu import add_graph_context_actions
from SciQLop.components.command_palette.menu_entries import add_menu_entries
from SciQLop.core.menus import PANEL, PANEL_EXPORT
from SciQLop.core.inspector_sections import PANEL_TARGET, PLOT_TARGET
from SciQLop.components.plotting.ui.contributed_sections import attach_sections, attach_graph_sections

log = sciqlop_logging.getLogger(__name__)

register_icon("QCP", QIcon("://icons/QCP.png"))


def _variable_is_successful(v) -> bool:
    if v is None:
        return False
    try:
        return len(v) > 0
    except TypeError:
        return True


import shiboken6

_PLOT_REGISTRIES: dict[int, "_PlotHintsRegistry"] = {}


def _plot_key(plot) -> Optional[int]:
    try:
        return int(shiboken6.getCppPointer(plot)[0])
    except Exception:
        return id(plot)


def _graph_key(graph) -> int:
    try:
        return int(shiboken6.getCppPointer(graph)[0])
    except Exception:
        return id(graph)


class _PlotHintsRegistry:
    """Per-plot accumulator of per-graph PlotHints.

    When several products are plotted on one plot (e.g. two line products),
    the y-axis label becomes the comma-joined list of each product's composed
    label. Graphs auto-deregister via their QObject.destroyed signal so
    removing a product cleans up the label without a manual refresh.

    Keyed by C++ pointers (not by Python wrapper identity, which shiboken
    does not preserve across calls).
    """

    def __init__(self, plot):
        self._plot = plot  # strong ref; evicted from _PLOT_REGISTRIES on destroyed
        self._entries: dict[int, PlotHints] = {}
        self._owned_axis_values: dict = {}  # see apply_plot_hints

    def register(self, graph, hints: PlotHints) -> int:
        key = _graph_key(graph)
        self._entries[key] = hints
        try:
            graph.destroyed.connect(lambda *_, k=key: self._drop(k))
        except (AttributeError, RuntimeError):
            log.debug("graph has no destroyed signal; leak-resistant cleanup off")
        self._recompute()
        return key

    @property
    def plot(self):
        return self._plot

    def hints_for(self, key: int) -> Optional[PlotHints]:
        """One graph's hints: the provider's static ones, refined by its first fetch."""
        return self._entries.get(key)

    def update_if_present(self, key: int, hints: PlotHints) -> None:
        if key in self._entries:
            self._entries[key] = hints
            # Deferred like _drop: a fetch completing mid-teardown would
            # otherwise call apply_plot_hints -> plot.y_axis() through the
            # dead vtable. A live plot still relabels on the next tick.
            self._schedule_recompute()

    def graph_for_key(self, key: int):
        """Re-resolve the live graph for a C++-pointer key on this plot.

        Shiboken doesn't preserve wrapper identity, so we never hold a graph
        ref across the async fetch — we look it up fresh by C++ pointer. Returns
        None if the plot or graph is gone."""
        if not shiboken6.isValid(self._plot):
            return None
        try:
            candidates = self._plot.plottables()
        except (AttributeError, RuntimeError):
            return None
        for g in candidates:
            try:
                if _graph_key(g) == key and shiboken6.isValid(g):
                    return g
            except (RuntimeError, ValueError):
                continue
        return None

    def _drop(self, key: int) -> None:
        if self._entries.pop(key, None) is not None:
            self._schedule_recompute()

    def _schedule_recompute(self) -> None:
        # _drop runs from a graph's `destroyed` signal, which fires while the
        # owning plot may be mid-teardown (its child graphs are deleted from
        # ~QWidget::deleteChildren, *after* the derived ~SciQLopPlot body has
        # reset the vtable). Calling apply_plot_hints -> plot.y_axis() then
        # dispatches through the dead vtable and segfaults — for projection
        # plots whose curves function is a direct child this is reliable.
        # Defer to the event loop: a real single-graph removal relabels on the
        # next tick, while a teardown finds the plot gone and skips. See
        # docs/qt-lifetime-patterns.md.
        # The app as context runs it on the GUI thread: update_if_present is
        # called on the fetch worker, where a bare timer fires off the GUI
        # thread, or never. Unlike on_main_thread, the worker doesn't block.
        QTimer.singleShot(0, QApplication.instance(), self._recompute_if_alive)

    def _recompute_if_alive(self) -> None:
        if shiboken6.isValid(self._plot):
            self._recompute()

    def _recompute(self) -> None:
        try:
            apply_plot_hints(self._plot, combine_hints(list(self._entries.values())),
                             self._owned_axis_values)
        except RuntimeError:
            log.debug("plot already destroyed during hints recompute")


def _get_or_create_registry(plot) -> Optional["_PlotHintsRegistry"]:
    if plot is None:
        return None
    key = _plot_key(plot)
    if key is None:
        return _PlotHintsRegistry(plot)
    reg = _PLOT_REGISTRIES.get(key)
    if reg is not None and not shiboken6.isValid(reg._plot):
        _PLOT_REGISTRIES.pop(key, None)
        reg = None
    if reg is None:
        reg = _PlotHintsRegistry(plot)
        _PLOT_REGISTRIES[key] = reg
        try:
            plot.destroyed.connect(lambda *_, k=key: _PLOT_REGISTRIES.pop(k, None))
        except (AttributeError, RuntimeError):
            log.debug("plot has no destroyed signal; relying on isValid eviction")
    return reg


def hints_registry_of(plot_key: int) -> Optional["_PlotHintsRegistry"]:
    """The live registry of the plot with this C++-pointer key (see _plot_key), if it has one."""
    reg = _PLOT_REGISTRIES.get(plot_key)
    return reg if reg is not None and shiboken6.isValid(reg._plot) else None


class _PostFetchHintsApplier:
    """Refines a graph's hints via provider.plot_hints_from_variable() on the
    first successful fetch, then updates the plot's registry entry — so the
    combined label reflects the richer post-fetch information."""

    def __init__(self, provider: DataProvider, node, registry: Optional["_PlotHintsRegistry"],
                 graph_key: int, base_hints: PlotHints):
        self._provider = provider
        self._node = node
        self._registry_ref = weakref.ref(registry) if registry is not None else None
        self._graph_key = graph_key
        self._base_hints = base_hints
        self._applied = False

    def observe(self, variable) -> None:
        if self._applied:
            return
        if not _variable_is_successful(variable):
            return
        reg = self._registry_ref() if self._registry_ref is not None else None
        if reg is None:
            self._applied = True
            return
        self._apply_hints(reg, variable)
        self._stash_data_meta(reg, variable)
        self._applied = True

    def _apply_hints(self, reg, variable) -> None:
        try:
            extra = self._provider.plot_hints_from_variable(self._node, variable)
        except Exception:
            log.debug("plot_hints_from_variable failed for %s", self._node, exc_info=True)
            return
        reg.update_if_present(self._graph_key, merge_hints(self._base_hints, extra))

    def _stash_data_meta(self, reg, variable) -> None:
        """Capture the variable's stream metadata (worker thread) and write it
        onto the graph's context (main thread, graph re-resolved by pointer)."""
        extract = getattr(self._provider, "data_meta_from_variable", None)
        if extract is None:
            return
        try:
            data_meta = extract(self._node, variable)
        except Exception:
            log.debug("data_meta_from_variable failed for %s", self._node, exc_info=True)
            return
        if not data_meta:
            return
        on_main_thread(self._write_data_meta)(reg, self._graph_key, data_meta)

    @staticmethod
    def _write_data_meta(reg, graph_key: int, data_meta: dict) -> None:
        graph = reg.graph_for_key(graph_key)
        if graph is not None:
            attach_data_meta(graph, data_meta)


def shift_buffers(result, offset: float):
    """Provider buffers with the time array moved back by ``offset`` seconds.
    Only the time array is copied: value arrays are passed through, a
    spectrogram's can be large."""
    if not offset or not result:
        return result
    if isinstance(result, dict):
        return {**result, "data": shift_buffers(result["data"], offset)}
    t, *rest = result
    return type(result)([np.asarray(t) - offset, *rest])


_fetching: contextvars.ContextVar = contextvars.ContextVar("fetching", default=None)


def fetching_callback() -> Optional["_ProductCallbackBase"]:
    """Inside a provider's get_data: the callback of the graph the data is for. One virtual product serves
    every panel it is plotted in."""
    return _fetching.get()


class _Stopped(Exception):
    """The graph's product is gone, or is now drawn another way: it asks for no more data."""


class _ProductCallbackBase:
    """Shared state for product-fetch callbacks: provider, node, optional
    post-fetch hints applier, knob state. Subclasses override ``__call__``
    to shape the returned data and handle errors with the right empty value."""

    def __init__(self, provider: DataProvider, node,
                 post_fetch: Optional["_PostFetchHintsApplier"] = None,
                 knob_state=None, time_offset: float = 0.0, reduce: Optional[list] = None):
        self.provider = provider
        self.node = node
        self.time_offset = time_offset
        self.reduce = reduce
        self._post_fetch = post_fetch
        self.knob_state = knob_state
        self.last_error: Optional[str] = None
        self.source_axes: tuple = ()  # the data's axes besides time, before any reduction
        # Created with the callback: the first fetch can fail before the plot exists.
        self.error_reporter = _PlotErrorReporter(
            node.display_name() if hasattr(node, "display_name") else str(node))
        self.reduction_request = ReductionRequest()
        self._stopped: Optional[str] = None

    def stop(self, why: str) -> None:
        """No more fetches: the graph keeps its data and its plot says why."""
        self._stopped = why
        self.error_reporter.report(why, OverlayLevel.Info)

    def follow(self, provider: DataProvider, node) -> None:
        """Fetch from another version of the product from now on."""
        self.provider, self.node = provider, node
        self._stopped = None

    def _remember_source_axes(self, axes) -> None:
        self.source_axes = axes

    def _record_error(self, exc: Exception) -> None:
        # Runs on the fetch worker thread: a plain attribute, never a Qt call
        # (e.g. setProperty) on the graph.
        if isinstance(exc, NeedsReduction):
            return self._record_needs_reduction(exc)
        if isinstance(exc, _Stopped):
            return self.error_reporter.report(str(exc), OverlayLevel.Info)
        self.last_error = describe_fetch_error(exc)
        self.error_reporter.report(self.last_error)
        backtrace = "".join(traceback.format_exception(exc))
        log.error(f"Error getting data for {self.error_reporter.name}: {exc}\n\n{backtrace}")

    def _record_needs_reduction(self, exc: NeedsReduction) -> None:
        self.last_error = str(exc)
        self.error_reporter.report(f"{self.error_reporter.name}: {exc}", OverlayLevel.Info)
        self.reduction_request.ask(exc.axes)

    def _record_success(self) -> None:
        self.last_error = None
        self.error_reporter.clear()

    def _record_no_data(self) -> None:
        self.last_error = None
        self.error_reporter.report_no_data()

    def _knob_values(self):
        return self.knob_state.values if self.knob_state is not None else None

    def _fetch(self, start, stop):
        if self._stopped is not None:
            raise _Stopped(self._stopped)
        observer = self._post_fetch.observe if self._post_fetch is not None else None
        outer = _fetching.set(self)
        try:
            result = self.provider._get_data(self.node, start + self.time_offset,
                                             stop + self.time_offset,
                                             on_variable=observer,
                                             knobs=self._knob_values(), reduce=self.reduce,
                                             on_source_axes=self._remember_source_axes)
        finally:
            _fetching.reset(outer)
        return shift_buffers(result, self.time_offset)


def _has_points(result) -> bool:
    """At least one sample: inside a product's coverage, a range in a data gap comes back as empty arrays."""
    data = result.get("data") if isinstance(result, dict) else result
    if not data:
        return False
    try:
        return len(data[0]) > 0
    except TypeError:
        return True  # not arrays: whatever the plot makes of it


class _plot_product_callback(_ProductCallbackBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_data_fetched = None

    def __call__(self, start, stop):
        t0 = _time.monotonic() if self.on_data_fetched is not None else 0
        try:
            result = self._fetch(start, stop)
        except Exception as e:
            self._record_error(e)
            return []
        if _has_points(result):
            self._record_success()
        else:
            self._record_no_data()
        if self.on_data_fetched is not None:
            try:
                self.on_data_fetched(result, _time.monotonic() - t0, start, stop)
            except Exception:
                log.debug("on_data_fetched hook raised", exc_info=True)
        return result


class _projection_shaped_callback:
    """Reshape a product callback's ``(time, values)`` into ``[t, d0 .. dn-1]``.

    A projection plot draws one panel per pair of dimensions and picks how to
    read its buffers from *how many* it is handed: time plus one per subplot.
    A product hands back two -- a time array and an (N, k) values array -- which
    matches nothing, so `set_data` rejected it and the graph drew nothing at
    all. Splitting the columns is the whole fix; it is what the demo notebooks
    do by hand when they return ``t, x, y, z`` from a virtual product.
    """

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):          # keep on_data_fetched & friends usable
        return getattr(self._inner, name)

    def __call__(self, start, stop):
        result = self._inner(start, stop)
        if isinstance(result, dict):
            data = self._split(result["data"])
            return None if data is None else {"data": data, "color": result["color"]}
        return self._split(result)

    def _split(self, result):
        if result is None:
            return result
        if not isinstance(result, (tuple, list)) or len(result) != 2:
            return result                  # already shaped, or something we don't know
        try:
            return _projection_buffers(*result)
        except ValueError as e:
            log.error("%s: %s", getattr(self, "node", "product"), e)
            return None


_PROJECTION_PANES = 3  # SciQLopNDProjectionPlot always builds three panes


def _projection_buffers(time, values) -> list:
    """``(time, (N, k))`` -> ``[time, d0, d1, d2]``, the layout a projection
    plot reads: it picks how to read its buffers from their count.

    simplify: with more components than panes, e.g. a position and its
    magnitude, only the first three are projected."""
    values = np.asarray(values)
    if values.ndim != 2 or values.shape[1] < _PROJECTION_PANES:
        raise ValueError(f"a projection plot needs {_PROJECTION_PANES} components, "
                         f"got values of shape {values.shape}")
    return [time] + [np.ascontiguousarray(values[:, i]) for i in range(_PROJECTION_PANES)]


def _projection_labels(labels) -> list:
    """One label per pane: with any other count SciQLopPlots builds no curve
    at all, and the plot stays empty without an error."""
    defaults = ["x", "y", "z"]
    labels = list(labels)[:_PROJECTION_PANES]
    return labels + defaults[len(labels):_PROJECTION_PANES]


def _projection_legend(name: Optional[str], components: list) -> list:
    """Every pane draws the same curve, so its legend names the curve; the
    components go on the axes instead (see _label_projection_axes)."""
    return [name] * _PROJECTION_PANES if name else components


def _label_projection_axes(r, components: list) -> None:
    plot = r[0] if isinstance(r, tuple) else None
    if isinstance(plot, SciQLopNDProjectionPlot):
        plot.set_axis_labels(components)


def _y_is_descending(y):
    if len(y.shape) == 1 and len(y) > 1:
        return np.nanargmin(y) > np.nanargmax(y)
    elif len(y.shape) == 2 and y.shape[0] > 1:
        return np.nanargmin(y[0, :]) > np.nanargmax(y[0, :])
    else:
        return None


def _with_y_axis(result):
    """Some spectrogram products have no second axis, only time and 2D values
    (GH #144): plot them against the channel index."""
    if len(result) == 2:
        x, z = result
        return x, np.arange(np.shape(z)[1], dtype=np.float64), z
    return result


class _specgram_callback(_ProductCallbackBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._y_is_descending_ = None

    def follow(self, provider: DataProvider, node) -> None:
        super().follow(provider, node)
        self._y_is_descending_ = None

    def _y_is_descending(self, y):
        if self._y_is_descending_ is None:
            self._y_is_descending_ = _y_is_descending(y)
            log.debug(f"y_is_descending: {self._y_is_descending_}")
        return self._y_is_descending_

    def __call__(self, start, stop):
        empty = np.empty(0, dtype=np.float64)
        try:
            result = self._fetch(start, stop)
        except Exception as e:
            self._record_error(e)
            return empty, empty, empty
        if not result:
            # No data in the requested range — a routine outcome, not an error.
            self._record_no_data()
            return empty, empty, empty
        try:
            x, y, z = _with_y_axis(result)
            if len(x) == 0:
                self._record_no_data()
                return empty, empty, empty
            if self._y_is_descending(y):
                if len(y.shape) == 1:
                    y = y[::-1].copy()
                else:
                    y = y[:, ::-1].copy()
                z = z[:, ::-1].copy()
            self._record_success()
            return x, y, z
        except Exception as e:
            self._record_error(e)
            return empty, empty, empty


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        round(a.red() + t * (b.red() - a.red())),
        round(a.green() + t * (b.green() - a.green())),
        round(a.blue() + t * (b.blue() - a.blue())),
    )


def _theme_from_palette(palette: dict[str, str], parent=None) -> SciQLopTheme:
    is_dark = QColor(palette.get("Window", "#ffffff")).lightnessF() < 0.5
    theme = SciQLopTheme.dark(parent) if is_dark else SciQLopTheme.light(parent)
    _MAP = {
        "set_background": "Base",
        "set_foreground": "Text",
        "set_grid": "Mid",
        "set_selection": "Highlight",
        "set_legend_border": "Border",
    }
    for setter, key in _MAP.items():
        if key in palette:
            getattr(theme, setter)(QColor(palette[key]))
    if "Mid" in palette and "Base" in palette:
        # A palette's own `Midlight` is tuned for chrome (QtAds hover fills,
        # not-quite-Base tones), not for a minor grid line's contrast against
        # `Base` — halfway to `Mid` reads at a consistent, visible faintness
        # across every palette instead.
        theme.set_sub_grid(_mix(QColor(palette["Mid"]), QColor(palette["Base"]), 0.5))
    if "Base" in palette:
        c = QColor(palette["Base"])
        c.setAlpha(200)
        theme.set_legend_background(c)
    return theme


def _set_product_path(r, product_path_str):
    graph = r[1] if hasattr(r, '__iter__') else r
    graph.setProperty("sqp_product_path", product_path_str)


def _set_time_offset(r, time_offset: float) -> None:
    if time_offset:
        _graph_from_result(r).setProperty("sqp_time_offset", float(time_offset))


def _set_reduce(r, reduce: Optional[list]) -> None:
    """As JSON: a list of dicts would come back from a Qt property as Qt's own types."""
    if reduce:
        _graph_from_result(r).setProperty("sqp_reduce", json.dumps(reduce))


def shifted_name(name: str, time_offset: float) -> str:
    """The legend name of a graph drawn `time_offset` seconds shifted, e.g. "B (+27 days, 0:00:00)"."""
    if not time_offset:
        return name
    sign = "+" if time_offset > 0 else "−"
    return f"{name} ({sign}{timedelta(seconds=round(abs(time_offset), 3))})"


def _plot_from_result(r, target):
    """Extract the plot object from target.plot()'s return value.

    target.plot() may return a graph (when target is already a SciQLopPlot),
    or a (plot, graph) tuple (when target is a SciQLopMultiPlotPanel that
    created a new subplot). In the first case the plot is the target itself.
    """
    if hasattr(r, '__iter__'):
        return r[0]
    if isinstance(target, SciQLopPlot):
        return target
    return None


def _graph_from_result(r):
    return r[1] if hasattr(r, '__iter__') else r


def _trigger_refetch_impl(graph):
    call = getattr(graph, "call", None)
    if call is None:
        log.debug("graph has no function pipeline — cannot refetch on knob change")
        return
    invalidate = getattr(graph, "invalidate_cache", None)
    if invalidate is not None:
        try:
            invalidate()
        except Exception:
            log.debug("invalidate_cache failed", exc_info=True)
    try:
        # graph.range() returns stale m_range (never updated by axis-driven fetches);
        # read the live x-axis range instead
        current_range = graph.x_axis().range()
        call(current_range)
    except Exception:
        log.debug("could not trigger refetch for knob change", exc_info=True)


def _trigger_refetch(graph):
    from SciQLop.user_api.threading import on_main_thread
    on_main_thread(_trigger_refetch_impl)(graph)


@on_main_thread
def refetch_graphs_for_vp(vp_path: str) -> None:
    """Force every currently-plotted graph for *vp_path* to refetch its data.

    Called after a %%vp hot reload (same signature, only the callback body
    changed): the registry swaps the callback in place so future fetches see
    the new body, but a graph plotted before the swap keeps showing data
    fetched under the old body until something else triggers a new fetch
    (pan, zoom, knob change). Mirrors _trigger_refetch, applied to every
    graph already plotting this product instead of just one.
    """
    from SciQLop.user_api.gui import get_main_window
    from SciQLop.core.graph_context import context_of
    mw = get_main_window()
    for panel_name in mw.plot_panels():
        panel = mw.plot_panel(panel_name)
        if panel is None:
            continue
        for plot in panel.plots():
            for graph in plot.plottables():
                ctx = context_of(graph)
                if ctx is not None and ctx.kind == VP and ctx.vp_path == vp_path:
                    _trigger_refetch(graph)


def _trigger_remote_refetch_impl(graph):
    channel = getattr(graph, "_remote_channel", None)
    if channel is None:
        log.debug("graph has no remote channel — cannot refetch on knob change")
        return
    try:
        current_range = graph.x_axis().range()
        channel.on_data_requested_values(current_range.start(), current_range.stop())
    except Exception:
        log.debug("could not trigger remote refetch for knob change", exc_info=True)


def _trigger_remote_refetch(graph):
    from SciQLop.user_api.threading import on_main_thread
    on_main_thread(_trigger_remote_refetch_impl)(graph)


def _seed_product_inputs(graph, node, product_inputs: Optional[dict]) -> None:
    """Apply caller-supplied parameter values once the graph is fully wired
    (knob state + context), so the change reaches the data source and the
    graph context exactly like an inspector edit."""
    if not product_inputs:
        return
    state = getattr(graph, "_knob_state", None)
    if state is None:
        log.warning("product_inputs ignored: %s has no parameters", node)
        return
    state.set_all(dict(product_inputs))


def _in_read_only_panel(plot) -> bool:
    return bool(getattr(_owning_time_sync_panel(plot), "_read_only", False))


def _install_knob_ui(graph, plot, state) -> None:
    """The inspector section and on-plot handles that edit the graph's knobs; none in a read-only panel,
    where the knob values still reach the fetch."""
    from SciQLop.components.plotting.ui.knob_inspector import KnobInspectorExtension
    from SciQLop.components.plotting.ui.knob_inspector.plot_items import create_plot_items
    graph._visual_knob_dispose = None
    if _in_read_only_panel(plot):
        return
    if plot is not None:
        graph._visual_knob_dispose = create_plot_items(plot, state)
    if hasattr(graph, "add_inspector_extension"):
        ext = KnobInspectorExtension(state, parent=graph)
        graph._knob_inspector_ext = ext
        graph.add_inspector_extension(ext)
        graph._knob_ui_gone = ext.destroyed.connect(lambda *_: _dispose_graph_knobs(graph))


def _remove_knob_ui(graph) -> None:
    """Take the inputs' section and handles away, keeping the state and its re-fetch for the next ones."""
    dispose, ext = getattr(graph, "_visual_knob_dispose", None), getattr(graph, "_knob_inspector_ext", None)
    if dispose is not None:
        dispose()
    graph._visual_knob_dispose = graph._knob_inspector_ext = None
    if ext is not None and shiboken6.isValid(ext):
        QObject.disconnect(graph._knob_ui_gone)
        graph.remove_inspector_extension(ext)
        ext.deleteLater()


def _attach_knob_state(provider, node, callback, r, target=None):
    specs = []
    try:
        specs = provider.get_knobs(node)
    except Exception:
        log.error("get_knobs failed for %s", node, exc_info=True)
    if not specs:
        return
    from SciQLop.components.plotting.backend.graph_knobs import GraphKnobState
    graph = _graph_from_result(r)
    plot = _plot_from_result(r, target)
    state = GraphKnobState(specs, parent=graph)
    graph._knob_state = state
    callback.knob_state = state
    refetch_slot = lambda *_: _trigger_refetch(graph)
    graph._knobs_slot = refetch_slot
    state.knobs_changed.connect(refetch_slot)
    state.knobs_changed.connect(
        lambda values, g=graph: update_knobs(g, dict(values))
    )
    _install_knob_ui(graph, plot, state)


def _attach_remote_knob_state(provider, node, channel, r, target=None):
    """Twin of _attach_knob_state for remote (out_of_process) graphs.

    Duplicated rather than parameterizing _attach_knob_state: the two differ
    in how a value change reaches the data source (callback.knob_state
    assignment vs. channel.set_knobs push) and how refetch is triggered
    (graph.call vs. channel.on_data_requested_values) enough that threading
    both shapes through one function reads worse than two small twins, and
    _attach_knob_state already has direct test coverage on its exact
    (provider, node, callback, r, target) signature that would otherwise need
    updating for no behavioral reason.
    """
    specs = []
    try:
        specs = provider.get_knobs(node)
    except Exception:
        log.error("get_knobs failed for %s", node, exc_info=True)
    if not specs:
        return
    from SciQLop.components.plotting.backend.graph_knobs import GraphKnobState
    graph = _graph_from_result(r)
    plot = _plot_from_result(r, target)
    state = GraphKnobState(specs, parent=graph)
    graph._knob_state = state
    channel.set_knobs(state.values)
    state.knobs_changed.connect(lambda values: channel.set_knobs(values))
    refetch_slot = lambda *_: _trigger_remote_refetch(graph)
    graph._knobs_slot = refetch_slot
    state.knobs_changed.connect(refetch_slot)
    state.knobs_changed.connect(
        lambda values, g=graph: update_knobs(g, dict(values))
    )
    _install_knob_ui(graph, plot, state)


def _dispose_graph_knobs(graph):
    """Called when a graph's parameters extension is deleted from the inspector.

    Removes the on-plot knob handles (drag spans/lines) and disconnects the
    re-fetch slot. Leaves the graph itself alone — only its parameter UI goes."""
    dispose = getattr(graph, "_visual_knob_dispose", None)
    if dispose is not None:
        dispose()
    graph._visual_knob_dispose = None
    state = getattr(graph, "_knob_state", None)
    slot = getattr(graph, "_knobs_slot", None)
    if state is not None and slot is not None:
        try:
            state.knobs_changed.disconnect(slot)
        except (RuntimeError, TypeError):
            pass
    graph._knobs_slot = None


def _targets_in_menu_order():
    from SciQLop.core.export_targets import EXPORT_TARGETS
    import SciQLop.components.plotting.export  # noqa: F401  contributes the core formats; startup may not have yet
    return sorted(EXPORT_TARGETS.list(), key=lambda t: EXPORT_TARGETS.owner_of(t.id) != "sciqlop")


def _build_knob_reset_action(state, parent):
    from PySide6.QtGui import QAction
    action = QAction("Reset inputs to defaults", parent)

    def _do_reset():
        defaults = {s.name: s.default for s in state.specs}
        state.set_all(defaults)

    action.triggered.connect(_do_reset)
    return action


def _safe_plot_hints(provider, node) -> PlotHints:
    try:
        return provider.plot_hints(node)
    except Exception:
        log.debug("plot_hints failed for %s", node, exc_info=True)
        return PlotHints()


def _register_graph_hints(provider, node, r, target) -> Optional["_PostFetchHintsApplier"]:
    plot = _plot_from_result(r, target)
    if isinstance(plot, SciQLopNDProjectionPlot):
        return None  # no axes of its own; its panes are labelled by _label_projection_axes
    registry = _get_or_create_registry(plot)
    if registry is None:
        return None
    base_hints = _safe_plot_hints(provider, node)
    graph_key = registry.register(_graph_from_result(r), base_hints)
    return _PostFetchHintsApplier(provider, node, registry, graph_key, base_hints)


def _resolve_plot_target(p, kwargs):
    """If index targets an existing subplot, plot on that subplot instead of the panel.

    Returns (target, existing_plot_or_None). When target is an existing subplot,
    existing_plot is that subplot so callers can build the (plot, graph) pair.
    """
    index = kwargs.pop("index", None)
    if index is not None and isinstance(p, SciQLopMultiPlotPanel):
        plots = p.plots()
        if 0 <= index < len(plots):
            ptr = plots[index]
            # plot_type is only used by the panel to create the subplot type;
            # strip it when targeting an existing subplot
            kwargs.pop("plot_type", None)
            # plots() returns SciQLopPlotInterfacePtr which lacks patched methods,
            # so find the actual SciQLopPlot child by matching objectName
            name = ptr.objectName()
            for child in p.findChildren(SciQLopPlot):
                if child.objectName() == name:
                    return child, child
            return ptr, ptr
    return p, None


def _attach_error_reporter(callback, r, target) -> None:
    # The projection wrapper forwards attribute reads only: the reporter lives
    # on the product callback it wraps.
    reporter = getattr(getattr(callback, "_inner", callback), "error_reporter", None)
    plot = _plot_from_result(r, target)
    if reporter is not None and plot is not None:
        reporter.attach(plot, _graph_from_result(r))


def _attach_reduction_request(callback, r, target) -> None:
    """Data with too many axes is not drawn: the reduction editor opens over the plot instead."""
    request = getattr(getattr(callback, "_inner", callback), "reduction_request", None)
    plot, graph = _plot_from_result(r, target), _graph_from_result(r)
    if request is not None and plot is not None and graph is not None:
        request.attach(ReductionPrompt(plot, graph).open)


def _post_plot(r, provider, node, callback, target, product_path_str, existing_plot,
               product_inputs: Optional[dict] = None, time_offset: float = 0.0, reduce: Optional[list] = None):
    if not hasattr(r, '__iter__') and existing_plot is not None:
        r = (existing_plot, r)
    _set_product_path(r, product_path_str)
    _set_time_offset(r, time_offset)
    _set_reduce(r, reduce)
    _attach_error_reporter(callback, r, target)
    _attach_reduction_request(callback, r, target)
    callback._post_fetch = _register_graph_hints(provider, node, r, target)
    _attach_knob_state(provider, node, callback, r, target)
    _attach_graph_context(r, provider, node, target, fetch_callback=callback)
    _seed_product_inputs(_graph_from_result(r), node, product_inputs)
    # Pin the ProductsModelNode's Python wrapper to the graph's lifetime.
    # Shiboken can otherwise GC the wrapper between plot setup and the
    # first async data-fetch, taking the C++ node with it (see
    # shiboken-python-subclass-gc-pitfall memory). The callback already
    # references the node via self.node, but the callback's own lifetime
    # depends on the C++ graph holding it, which in turn depends on the
    # graph wrapper surviving; pinning here is the belt-and-suspenders.
    graph = _graph_from_result(r)
    if graph is not None:
        graph._product_node_keepalive = node
        graph._product_callback_keepalive = callback
        _apply_prefetch_margin(graph, provider)
    return r


# Each fetch covers 2x the view, so a pan or zoom inside it fetches nothing (GH #143)...
PREFETCH_MARGIN = 0.5
# ...within this many bytes: SciQLopPlots narrows the margin from the last fetch's
# density, so a 1 kHz product zoomed out to days (~1 GB per view) is not doubled.
PREFETCH_BUDGET_BYTES = 256_000_000


# Graphs drawn against their key axis, which clips a widened fetch off screen.
# Curves, projections and 2D histograms draw every point they hold, so a margin
# would show data outside the view (e.g. a whole orbit for a one-hour view).
_KEY_AXIS_GRAPHS = (SciQLopLineGraph, SciQLopSingleLineGraph, SciQLopWaterfallGraph, SciQLopColorMap)


def _apply_prefetch_margin(graph, provider) -> None:
    # Only cacheable providers: a plain VP may return a fixed number of points
    # for any range, and a widened fetch would keep coarse data after a zoom-in.
    if getattr(provider, "cacheable", False) and isinstance(graph, _KEY_AXIS_GRAPHS):
        graph.set_prefetch_margin(PREFETCH_MARGIN)
        graph.set_prefetch_budget_bytes(PREFETCH_BUDGET_BYTES)


def _install_graph_context_ui(plot, graph) -> None:
    """After attach_context: add the GraphContextExtension to the graph's
    inspector node so the read-only "Graph" section appears under it.
    """
    try:
        from SciQLop.components.plotting.ui.graph_context_inspector import (
            GraphContextExtension,
        )
        if hasattr(graph, "add_inspector_extension"):
            ext = GraphContextExtension(graph, parent=graph)
            # Shiboken Python-subclass keepalive: parent= alone is not enough,
            # see memory shiboken-python-subclass-gc-pitfall.md.
            graph._graph_context_ext = ext
            graph.add_inspector_extension(ext)
    except Exception:
        log.warning("graph_context inspector install failed", exc_info=True)


def _attach_plot_sections(plot) -> None:
    attach_sections(plot, PLOT_TARGET)
    attach_graph_sections(plot)
    # The sender owns this connection, so it dies with the plot; attach_graph_sections skips a dead plot.
    plot.graph_list_changed.connect(functools.partial(attach_graph_sections, plot))


def _with_reduce(ctx, fetch_callback):
    reduce = getattr(getattr(fetch_callback, "_inner", fetch_callback), "reduce", None)
    return ctx.model_copy(update={"reduce": list(reduce)}) if reduce else ctx


def _attach_graph_context(r, provider, node, target, fetch_callback=None):
    """Attach a GraphContext + rich refs to the graph just produced.

    EasyProvider and Speasy get their dedicated envelopes. Every other
    provider gets build_provider_ctx: its own source_kind if it names one,
    else the generic sciqlop.provider envelope.
    """
    try:
        # `r` is either (plot, graph) (panel target) or a bare graph (single
        # SciQLopPlot target, e.g. drag-drop — see SciQLopMultiPlotPanel::
        # dropEvent). Resolve both shapes like the sibling _post_plot helpers,
        # otherwise context silently never attaches for dropped graphs.
        graph = _graph_from_result(r)
        plot = _plot_from_result(r, target)
        if graph is None or plot is None:
            log.debug("graph_context: could not resolve plot/graph from result "
                      "— skipping attach")
            return
        from SciQLop.user_api.layers._renderer import _find_panel
        panel = target if isinstance(target, SciQLopMultiPlotPanel) \
            else _find_panel(plot)
        panel_name = panel.windowTitle() if panel is not None else ""
        plots = panel.plots() if panel is not None else []
        plot_index = next((i for i, p in enumerate(plots)
                           if p.objectName() == plot.objectName()), -1)
        if plot_index == -1:
            log.debug("graph_context: plot %r not in panel.plots() — using -1",
                      plot.objectName())
        graph_type = type(graph).__name__
        knobs = {}
        product_path = None
        try:
            if hasattr(node, "path"):
                p = node.path()
                if p:
                    product_path = list(p) if isinstance(p, (list, tuple)) else [str(p)]
        except Exception:
            product_path = None
        if isinstance(provider, EasyProvider):
            ctx = build_vp_ctx(
                graph, panel_name=panel_name, plot_index=plot_index,
                vp_path=provider._path, provider_name=provider.name,
                callback=provider._callback, graph_type=graph_type,
                product_path=product_path,
                knobs=knobs,
            )
            rich = GraphRichRefs(callback=provider._callback,
                                 knobs_model=provider._knobs_model,
                                 fetch_callback=fetch_callback)
            ctx = _with_reduce(ctx, fetch_callback)
            attach_context(graph, ctx, rich)
            _install_graph_context_ui(plot, graph)
            return
        if getattr(provider, "name", None) == "Speasy":
            speasy_id = ""
            if hasattr(node, "metadata"):
                speasy_id = node.metadata("speasy_id") or ""
            ctx = build_speasy_ctx(
                graph, panel_name=panel_name, plot_index=plot_index,
                speasy_id=speasy_id, graph_type=graph_type,
                product_path=product_path,
                knobs=knobs,
            )
            ctx = _with_reduce(ctx, fetch_callback)
            attach_context(graph, ctx, GraphRichRefs(fetch_callback=fetch_callback))
            _install_graph_context_ui(plot, graph)
            return
        ctx = build_provider_ctx(graph, panel_name=panel_name, plot_index=plot_index, provider=provider,
                                 graph_type=graph_type, product_path=product_path, knobs=knobs)
        ctx = _with_reduce(ctx, fetch_callback)
        attach_context(graph, ctx, GraphRichRefs(fetch_callback=fetch_callback))
        _install_graph_context_ui(plot, graph)
    except Exception:
        log.warning("attach_graph_context failed", exc_info=True)


def _apply_product_color_axis(r, target, provider, node) -> None:
    plot, graph = r if hasattr(r, '__iter__') else (target, r)
    # getattr: providers are duck-typed; plugins may not subclass DataProvider.
    color_axis = getattr(provider, "color_axis", None)
    apply_color_axis(plot, graph, color_axis(node) if color_axis else None)


def _owning_time_sync_panel(widget) -> Optional["TimeSyncPanel"]:
    # Duck-typed: panel.plots() hands out SciQLopPlotInterfacePtr, not a QWidget.
    while widget is not None and not isinstance(widget, TimeSyncPanel):
        parent_widget = getattr(widget, "parentWidget", None)
        widget = parent_widget() if callable(parent_widget) else None
    return widget


def plot_product(p: Union[SciQLopPlot, SciQLopMultiPlotPanel, SciQLopNDProjectionPlot], product: List[str], **kwargs):
    from SciQLop.core.plot_kinds import plot_kind_for_product
    kind = plot_kind_for_product(product)
    return None if kind is None else kind.plot_product(p, product, kwargs)


def _plot_product(p: Union[SciQLopPlot, SciQLopMultiPlotPanel, SciQLopNDProjectionPlot], product: List[str], **kwargs):
    if not isinstance(product, list):
        return None
    node = ProductsModel.node(product)
    if node is None:
        log.debug(f"Product not found: {product}")
        return None
    provider = provider_of(node)
    log.debug(f"Provider: {provider}")
    if provider is None:
        return None
    # Parameter values for the product (knobs), never a SciQLopPlots kwarg.
    product_inputs = kwargs.pop("product_inputs", None)
    time_offset = kwargs.pop("time_offset", 0.0) or 0.0
    reduce = kwargs.pop("reduce", None) or None
    spectrogram = kwargs.pop("spectrogram", None)
    product_path_str = "//".join(product)
    from SciQLop.components.plotting.backend.remote.registry import remote_registry
    if remote_registry().is_remote(product):
        if time_offset:
            # simplify: apply the offset where plot_remote builds its request when remote comparisons are needed.
            log.error(f"time_offset is not supported for remote product {product}")
            return None
        if reduce:
            # simplify: the remote worker sends arrays, not variables; reduce there when a remote reduction is needed.
            log.warning(f"'reduce' is not applied to the remote product {product}: plotted unreduced")
        from SciQLop.components.plotting.backend.remote.plot_remote import plot_remote
        from SciQLopPlots import PlotType
        target, _ = _resolve_plot_target(p, kwargs)
        plot_type = kwargs.get("plot_type", PlotType.TimeSeries)
        r = plot_remote(target, node, provider, product, plot_type=plot_type,
                        error_reporter=_PlotErrorReporter(node.display_name()))
        # Only arrays come back from the worker, so the post-fetch refinement
        # (plot_hints_from_variable) can't run; the static hints still apply.
        _register_graph_hints(provider, node, r, target)
        graph = _graph_from_result(r)
        channel = getattr(graph, "_remote_channel", None) if graph is not None else None
        if channel is not None:
            _attach_error_reporter(channel, r, target)
            _attach_remote_knob_state(provider, node, channel, r, target)
            _seed_product_inputs(graph, node, product_inputs)
        if graph is not None:
            _set_product_path(r, product_path_str)
        return r
    target, existing_plot = _resolve_plot_target(p, kwargs)
    kind = product_kind_of(node)
    log.debug(f"Product kind: {kind.id if kind else None}")
    arity = _arity(kind, spectrogram)
    if arity == 2:
        callback = _plot_product_callback(provider, node, time_offset=time_offset, reduce=reduce)
        labels = listify(provider.labels(node))
        log.debug(f"Building plot for {node.name()} with labels: {labels}, kwargs: {kwargs}")
        from SciQLopPlots import PlotType as _SQPPlotType
        components = None
        if kwargs.get("plot_type") == _SQPPlotType.Projections:
            callback = _projection_shaped_callback(callback)
            components = _projection_labels(labels)
            labels = _projection_legend(node.display_name(), components)
        r = target.plot(callback, labels=labels, **kwargs)
        if components is not None:
            _label_projection_axes(r, components)
        _graph_from_result(r).set_name(shifted_name(node.display_name(), time_offset))
        _apply_product_color_axis(r, target, provider, node)
        return _post_plot(r, provider, node, callback, target, product_path_str, existing_plot,
                          product_inputs=product_inputs, time_offset=time_offset, reduce=reduce)
    if arity == 3:
        callback = _specgram_callback(provider, node, time_offset=time_offset, reduce=reduce)
        log.debug(f"Building spectrogram plot for {node.name()} with kwargs: {kwargs}")
        r = target.plot(callback, name=shifted_name(node.display_name(), time_offset), graph_type=GraphType.ColorMap,
                        y_log_scale=True, z_log_scale=True, **kwargs)
        return _post_plot(r, provider, node, callback, target, product_path_str, existing_plot,
                          product_inputs=product_inputs, time_offset=time_offset, reduce=reduce)
    return None


def _arity(kind, spectrogram: Optional[bool]) -> Optional[int]:
    """2 for lines, 3 for a spectrogram. A reduced product says which (``spectrogram``): its node's kind
    describes the data before reduction, a 3D distribution for an energy spectrogram."""
    if spectrogram is not None:
        return 3 if spectrogram else 2
    return kind.arity if kind is not None else None


def _pixel_at_key(plot, t: float) -> float | None:
    """Inverse of plot.key_at_pixel for the time axis, which is linear: two samples give the line."""
    k0, k1 = plot.key_at_pixel(0), plot.key_at_pixel(plot.width())
    if not math.isfinite(k1 - k0) or k1 == k0:
        return None
    return (t - k0) * plot.width() / (k1 - k0)


def _event_menu_point(plot, event) -> QPoint:
    """Where the keyboard opens an event's menu: its span's centre, half-way down *plot*;
    the plot's left edge when the span is off screen."""
    x = _pixel_at_key(plot, (event.start.timestamp() + event.stop.timestamp()) / 2)
    x = 0 if x is None else min(max(round(x), 0), plot.width() - 1)
    return QPoint(x, plot.height() // 2)


def plot_static_data(p: Union[SciQLopPlot, SciQLopMultiPlotPanel, SciQLopNDProjectionPlot], x, y, z=None, **kwargs):
    target, existing_plot = _resolve_plot_target(p, kwargs)
    from SciQLopPlots import PlotType as _SQPPlotType
    if z is not None:
        r = target.plot(x, y, z, **kwargs)
    elif kwargs.get("plot_type") == _SQPPlotType.Projections:
        components = _projection_labels(kwargs.get("labels") or [])
        kwargs["labels"] = _projection_legend(kwargs.pop("name", None), components)
        r = target.plot(_projection_buffers(x, y), **kwargs)
        _label_projection_axes(r, components)
    else:
        r = target.plot(x, y, **kwargs)
    if not hasattr(r, '__iter__') and existing_plot is not None:
        r = (existing_plot, r)
    try:
        plot, graph = r
        panel_name = target.windowTitle() if hasattr(target, "windowTitle") else ""
        plots = target.plots() if hasattr(target, "plots") else []
        plot_index = next((i for i, _p in enumerate(plots)
                           if _p.objectName() == plot.objectName()), -1)
        ctx = build_static_ctx(graph, panel_name=panel_name,
                               plot_index=plot_index,
                               graph_type=type(graph).__name__)
        attach_context(graph, ctx)
        _install_graph_context_ui(plot, graph)
    except Exception:
        log.warning("attach_context for static data failed", exc_info=True)
    return r


class _PlotMessages(QObject):
    """What each product of one plot currently has to say, shown together on the plot's single
    overlay: one line per product, at the level of the most serious one."""

    def __init__(self, plot):
        super().__init__(plot)
        self._plot = plot
        self._messages: dict = {}

    @staticmethod
    def of(plot) -> "_PlotMessages":
        return plot.findChild(_PlotMessages) or _PlotMessages(plot)

    def say(self, source, text: str, level) -> None:
        self._messages[source] = (text, level)
        self._render()

    def withdraw(self, source) -> None:
        if self._messages.pop(source, None) is not None:
            self._render()

    def _render(self) -> None:
        overlay = overlay_of(self._plot)
        if not self._messages:
            overlay.clear_message()
            return
        texts, levels = zip(*self._messages.values())
        overlay.show_message("\n".join(texts), max(levels, key=_SERIOUSNESS.index),
                             OverlaySizeMode.FitContent, OverlayPosition.Top)


_SERIOUSNESS = [OverlayLevel.Info, OverlayLevel.Warning, OverlayLevel.Error]
_NO_DATA_LEVEL = OverlayLevel.Warning
_NO_DATA_NOTE_MS = 6000


class _PlotErrorReporter(QObject):
    """Shows a data callback's errors on its plot's in-canvas overlay. Without
    it an error is only a console traceback, and the plot stays empty with no
    explanation.

    report() and clear() run on the fetch worker thread; the overlay is only
    touched on the main thread, through queued signals. An error raised before
    the plot exists is held until attach().

    Several products on one plot share its overlay through _PlotMessages.
    """

    _error = Signal(str, object)
    _success = Signal()

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self._lock = threading.Lock()
        self._plot = None
        self._pending: Optional[tuple] = None
        self._shown = False
        self._no_data_note_done = False
        self._hide_timer = QTimer(self, singleShot=True, interval=_NO_DATA_NOTE_MS)
        self._hide_timer.timeout.connect(self._hide_no_data_note)
        self._error.connect(self._show)
        self._success.connect(self._data_came)

    def attach(self, plot, graph=None) -> None:
        self.setParent(plot)
        if graph is not None:
            graph.destroyed.connect(self._graph_removed)
        with self._lock:
            self._plot = plot
            pending = self._pending
        if pending is not None:
            self._show(*pending)

    def report(self, message: str, level=OverlayLevel.Error) -> None:
        with self._lock:
            held = self._plot is None
            if held:
                self._pending = (message, level)
        if not held and shiboken6.isValid(self):  # a fetch can finish after its plot closed
            self._error.emit(message, level)

    def report_no_data(self) -> None:
        self.report(no_data_message(self.name), _NO_DATA_LEVEL)

    def clear(self) -> None:
        with self._lock:
            self._pending = None
        if shiboken6.isValid(self):  # also when nothing is shown: it re-arms the no-data note
            self._success.emit()

    def _show(self, message: str, level=OverlayLevel.Error) -> None:
        self._pending = None
        if level == _NO_DATA_LEVEL and not self._wants_no_data_note():
            self._clear()
            return
        self._shown = True
        if self._plot is not None:
            text = f"{self.name}: {message}" if level == OverlayLevel.Error else message
            _PlotMessages.of(self._plot).say(self, text, level)

    def _wants_no_data_note(self) -> bool:
        """The note is shown once per gap: after it hid itself it stays away until data came back."""
        how_long = PlotBackendSettings().no_data_notice
        if how_long == "Off" or self._no_data_note_done:
            return False
        if how_long == "A few seconds" and not self._hide_timer.isActive():
            self._hide_timer.start()
        return True

    def _hide_no_data_note(self) -> None:
        self._no_data_note_done = True
        self._clear()

    def _graph_removed(self) -> None:
        # Never touch the plot from a child's destroyed signal (docs/qt-lifetime-patterns.md): if the
        # plot itself is going, this reporter goes with it and the timer never fires.
        QTimer.singleShot(0, self, self._clear)

    def _data_came(self) -> None:
        self._no_data_note_done = False
        self._hide_timer.stop()
        self._clear()

    def _clear(self) -> None:
        if self._shown and self._plot is not None:
            self._shown = False
            _PlotMessages.of(self._plot).withdraw(self)


def _said_for_the_user(e: Exception) -> str:
    """A ValueError's message is written for whoever caused it; any other error needs its type to be understood."""
    return str(e) if isinstance(e, ValueError) and str(e) else f"{type(e).__name__}: {e}"


class _CallbackErrorOverlay(_PlotErrorReporter):
    """A plot-function callback that reports its exceptions on its plot."""

    def __init__(self, f):
        super().__init__(getattr(f, "__name__", "function"))
        self._f = f
        self.__name__ = self.name

    def __call__(self, *args, **kwargs):
        try:
            result = self._f(*args, **kwargs)
        except Exception as e:
            log.error("plot function %r failed", self.__name__, exc_info=True)
            self.report(_said_for_the_user(e))
            return None
        self.clear()
        return result


def _is_plain_xy_plot(plot) -> bool:
    """A plain XY plot whose X axis carries data, not time.

    Excludes time-series plots (X axis already *is* the synced time axis, so
    callback graphs are time-driven by construction) and projection plots
    (own time machinery). Uses the C++ class name so it also works on
    ``SciQLopPlotInterfacePtr`` handles returned by the panel.
    """
    return plot.metaObject().className() not in (
        "SciQLopTimeSeriesPlot", "SciQLopNDProjectionPlot")


def _time_sync_callback_graph(plot, graph) -> None:
    """Re-point a callback graph in a plain XY plot to observe the panel's
    time axis instead of the plot's own (data) X axis, so ``f(start, stop)``
    is driven by the panel time window.

    ``observe()`` clears its previous observer connections first, so this
    replaces the default frequency-axis wiring rather than stacking on it.
    No-op for time-series / projection plots, and for graphs that are not
    callback graphs (``observe`` is only defined on function-graph types).
    """
    if not _is_plain_xy_plot(plot):
        return
    if not hasattr(graph, "observe"):
        return
    graph.observe(plot.time_axis())
    time_range = plot.time_axis().range()
    if math.isfinite(time_range.start()) and math.isfinite(time_range.stop()):
        graph.set_range(time_range)


def plot_function(p: Union[SciQLopPlot, SciQLopMultiPlotPanel, SciQLopNDProjectionPlot], f, **kwargs):
    target, existing_plot = _resolve_plot_target(p, kwargs)
    reporter = _CallbackErrorOverlay(f)
    r = target.plot(reporter, **kwargs)
    if not hasattr(r, '__iter__') and existing_plot is not None:
        r = (existing_plot, r)
    try:
        plot, graph = r
        reporter.attach(plot)
        _time_sync_callback_graph(plot, graph)
        panel_name = target.windowTitle() if hasattr(target, "windowTitle") else ""
        plots = target.plots() if hasattr(target, "plots") else []
        plot_index = next((i for i, _p in enumerate(plots)
                           if _p.objectName() == plot.objectName()), -1)
        ctx = build_function_ctx(graph, panel_name=panel_name,
                                  plot_index=plot_index,
                                  callback=f,
                                  graph_type=type(graph).__name__)
        attach_context(graph, ctx, GraphRichRefs(callback=f))
        _install_graph_context_ui(plot, graph)
    except Exception:
        log.warning("attach_context for function plot failed", exc_info=True)
    return r


def _trigger_layer_update_impl(renderer, plot):
    try:
        current_range = plot.x_axis().range()
        renderer.update(current_range.start(), current_range.stop())
    except Exception:
        log.debug("layer update failed", exc_info=True)


def _trigger_layer_update(renderer, plot):
    from SciQLop.user_api.threading import on_main_thread
    on_main_thread(_trigger_layer_update_impl)(renderer, plot)


def wire_layer_renderer(target, func, specs=None, initial_knobs=None,
                        panel=None, scope: str = "auto"):
    """Create a LayerRenderer, wire knobs + range listener, return the renderer.

    `scope` controls where spans render and where the inspector node lives:
    "panel" → spans on every plot in the panel + inspector node under panel,
    "plot"  → spans on `target` only + inspector node under that plot,
    "auto"  → "plot" if data-aware, "panel" otherwise."""
    from SciQLop.user_api.layers._renderer import LayerRenderer
    from SciQLop.user_api.layers._introspection import extract_data_type
    from SciQLop.user_api.knobs import extract_specs_from_callback
    from SciQLop.components.plotting.backend.graph_knobs import GraphKnobState
    from SciQLop.components.plotting.ui.knob_inspector import KnobInspectorExtension, LayerExtension

    data_type = extract_data_type(func)
    if scope == "auto":
        scope = "plot" if data_type is not None else "panel"
    if scope == "panel" and panel is None:
        from SciQLop.user_api.layers._renderer import _find_panel
        panel = _find_panel(target)
        if panel is None:
            scope = "plot"

    renderer = LayerRenderer(target, func, data_type=data_type,
                             scope=scope, panel=panel, parent=target)
    renderer._visual_knob_dispose = None
    title = getattr(func, "__name__", "Layer")
    knob_host = panel if scope == "panel" and panel is not None else target
    ext = None

    if specs is None:
        specs = extract_specs_from_callback(func)
    if specs:
        from SciQLop.components.plotting.ui.knob_inspector.plot_items import create_plot_items
        state = GraphKnobState(specs, parent=renderer)
        renderer._knob_state = state
        renderer._knobs_slot = lambda *_: _trigger_layer_update(renderer, target)
        state.knobs_changed.connect(renderer._knobs_slot)
        if hasattr(knob_host, "add_inspector_extension"):
            ext = KnobInspectorExtension(state, parent=renderer, title=title)
            renderer._knob_inspector_ext = ext
            knob_host.add_inspector_extension(ext)
        renderer._visual_knob_dispose = create_plot_items(target, state)
        if initial_knobs:  # after the lines are drawn: a new line writes its own default to the state
            state.set_all(state.values | initial_knobs)
    else:
        if hasattr(knob_host, "add_inspector_extension"):
            ext = LayerExtension(parent=renderer, title=title)
            renderer._layer_ext = ext
            knob_host.add_inspector_extension(ext)

    if renderer.data_aware:
        renderer.setup_data_binding()
    # Data-aware layers too: panning over already-loaded data brings no new
    # data, but changes which samples are on screen.
    renderer._range_slot = lambda new_range: renderer.update(new_range.start(), new_range.stop())
    # Cache the x_axis QObject here, while the plot is alive. During
    # the panel-destroy cascade `target.x_axis()` would go through
    # the Shiboken wrapper that calls QWidget::sharedPainter() on a
    # half-destructed plot and segfaults — see LayerRenderer.dispose.
    renderer._x_axis = target.x_axis()
    renderer._x_axis.range_changed.connect(renderer._range_slot)

    if not hasattr(target, "_layer_renderers"):
        target._layer_renderers = []
    target._layer_renderers.append(renderer)

    if ext is not None:
        ext.destroyed.connect(lambda *_: _dispose_layer(renderer, target))

    try:
        current_range = target.x_axis().range()
        renderer.update(current_range.start(), current_range.stop())
    except Exception:
        log.debug("initial layer render skipped — no valid range yet")

    return renderer


def _dispose_layer(renderer, target):
    """Called when the layer's inspector extension is deleted.

    Tears down visual knob items, the renderer's spans/hlines/markers, and
    drops the renderer from the plot's bookkeeping list."""
    dispose = getattr(renderer, "_visual_knob_dispose", None)
    if dispose is not None:
        dispose()
    renderer._visual_knob_dispose = None
    renderers = getattr(target, "_layer_renderers", None)
    if renderers is not None and renderer in renderers:
        renderers.remove(renderer)
    try:
        renderer.dispose()
    except RuntimeError:
        pass


def attach_layer(plot, product: list[str], panel=None):
    from SciQLop.user_api.layers._provider import LAYERS

    node = ProductsModel.node(product)
    if node is None:
        return None
    matches = LAYERS.list(name=node.provider())
    if not matches:
        return None
    provider = matches[0]

    return wire_layer_renderer(plot, provider.callback,
                                specs=provider.get_knobs(), panel=panel,
                                scope=provider.resolve_scope())


class TimeSyncPanel(SciQLopMultiPlotPanel):

    def __init__(self, name: str, parent=None, time_range: Optional[TimeRange] = None,
                 show_search_overlay: bool = True, read_only: bool = False):
        super().__init__(parent, synchronize_x=False, synchronize_time=True)
        self.setObjectName(name)
        self.setWindowTitle(name)
        self._parent_node = None
        self._template_source_path: str | None = None
        self._read_only = read_only
        if read_only:
            self.setAcceptDrops(False)
        else:
            accept_drop_rules(self)
        self.set_color_palette(make_color_list(Palette()))
        self.update_theme()
        if time_range is not None:
            self.time_range = time_range

        from SciQLop.components.catalogs.backend.panel_manager import PanelCatalogManager
        self._catalog_manager = PanelCatalogManager(self)
        self.plot_added.connect(self._route_canvas_context_menus)
        self._install_event_menu_keys()
        from SciQLop.components.plotting.backend.autoscale_percentile import (
            apply_defaults_to_plot,
        )
        self.plot_added.connect(apply_defaults_to_plot)
        attach_sections(self, PANEL_TARGET)
        self.plot_added.connect(_attach_plot_sections)

        self._search_overlay = None
        if show_search_overlay and not read_only:
            self._search_overlay = ProductSearchOverlay(self.viewport())
            self._search_overlay.product_selected.connect(self._on_overlay_product_selected)
            self._search_overlay.proxy_config_pasted.connect(self._on_overlay_proxy_config)
            self.plot_added.connect(self._dismiss_search_overlay)
            self.panel_added.connect(self._dismiss_search_overlay)
            self._search_overlay.raise_()
            self._search_overlay.focus_search()

    @property
    def search_overlay(self) -> ProductSearchOverlay | None:
        return self._search_overlay

    def _on_overlay_product_selected(self, product_path: list[str]):
        from SciQLopPlots import PlotType
        plot_product(self, product_path, plot_type=PlotType.TimeSeries)

    def _on_overlay_proxy_config(self, config: dict):
        from SciQLop.components.plotting.ui.proxy_share import apply_proxy_config
        skipped = apply_proxy_config(self, config)
        if skipped and self._search_overlay is not None:
            self._search_overlay.show_message(
                "Not found in the product tree: " + ", ".join(skipped))

    def _dismiss_search_overlay(self, _plot=None):
        if self._search_overlay is not None:
            self._search_overlay.hide()
            self._search_overlay.deleteLater()
            self._search_overlay = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._search_overlay is not None:
            self._search_overlay.setGeometry(self.viewport().geometry())

    def update_theme(self):
        from SciQLop.components.theming.palette import SCIQLOP_PALETTE
        self.set_theme(_theme_from_palette(SCIQLOP_PALETTE, self))

    @property
    def catalog_manager(self):
        return self._catalog_manager

    def _route_canvas_context_menus(self, plot):
        # NeoQCP canvases set WA_NoMousePropagation, so their right-clicks never bubble
        # up to contextMenuEvent below. Their customContextMenuRequested signal fires on
        # right-clicks only, unlike a Python eventFilter, which saw every event (GH #143).
        for canvas in plot.findChildren(QWidget):
            if canvas.testAttribute(Qt.WidgetAttribute.WA_NoMousePropagation):
                canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                canvas.customContextMenuRequested.connect(
                    lambda pos, c=canvas: self._show_context_menu(c.mapToGlobal(pos), c))

    def contextMenuEvent(self, event):
        # Unhandled right-clicks bubble up here from any plot child. A Python
        # eventFilter on every child instead took the GIL on each event (GH #143).
        source = QApplication.widgetAt(event.globalPos())
        self._show_context_menu(event.globalPos(), source)

    def _show_context_menu(self, global_pos, source=None, hit=None):
        self._build_context_menu(source, global_pos, hit).exec(global_pos)

    def _install_event_menu_keys(self):
        """The Menu key and Shift+F10 open the selected event's menu. They are enabled only while an
        event is selected, so they never take these keys from the panel's other widgets."""
        from SciQLop.components.shortcuts.registry import add_shortcut
        self._event_menu_keys = [add_shortcut(self, sid, self._show_selected_event_menu)
                                 for sid in ("panel.event_menu", "panel.event_menu_alt")]
        self._catalog_manager.event_selection_changed.connect(self._update_event_menu_keys)
        self._update_event_menu_keys()

    def _update_event_menu_keys(self):
        selected = self._catalog_manager.selected_event() is not None
        for key in self._event_menu_keys:
            key.setEnabled(selected)

    def _show_selected_event_menu(self):
        hit = self._catalog_manager.selected_event()
        focused = self._plot_containing(QApplication.focusWidget())
        plot = next((p for p in (focused, *self.plots()) if p is not None and p.x_axis() is not None), None)
        if hit is None or plot is None:
            return
        self._show_context_menu(self._event_menu_position(plot, hit), plot, hit)

    def _event_menu_position(self, plot, hit):
        """At the mouse when it is over the event, as it usually is right after clicking it; else at the span."""
        from PySide6.QtGui import QCursor
        cursor = QCursor.pos()
        under = self._event_under(QApplication.widgetAt(cursor), cursor)
        if under is not None and under[1] is hit[1]:
            return cursor
        return plot.mapToGlobal(_event_menu_point(plot, hit[1]))

    def _build_context_menu(self, source=None, global_pos=None, hit=None):
        """*hit*: the (overlay, event) whose entries come first; by default the one under *global_pos*."""
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        self._add_event_section(menu, hit or self._event_under(source, global_pos))
        self._catalog_manager.build_catalogs_menu(menu)
        self._add_crosshair_action(menu)
        self._add_layout_actions(menu, source)
        self._add_selection_actions(menu, source)
        if not self._read_only:
            self._add_property_menus(menu, source, global_pos)
        menu.addSeparator()
        if not self._read_only:
            self._build_export_share_menu(menu, self._plot_containing(source))
            self._build_templates_menu(menu)
        self._add_plugin_menus(menu)
        if not self._read_only:
            add_menu_entries(menu, PANEL, self._menu_context(source))
            self._append_knob_reset_actions(menu)
        return menu

    def _menu_context(self, source=None) -> dict:
        plot = self._plot_containing(source)
        return {"panel": self.objectName(), **({"plot": str(self.plots().index(plot))} if plot is not None else {})}

    def _event_under(self, source, global_pos):
        plot = self._plot_containing(source)
        if plot is None or global_pos is None:
            return None
        return self._catalog_manager.event_at(plot, plot.mapFromGlobal(global_pos).x())

    def _add_event_section(self, menu, hit):
        if hit is not None:
            from SciQLop.components.catalogs.ui.event_menu import add_event_section
            add_event_section(menu, self, *hit)

    def _add_property_menus(self, menu, source, global_pos):
        from PySide6.QtGui import QCursor
        from SciQLop.components.plotting.ui.property_menus import add_property_menus
        plot = self._plot_containing(source)
        if plot is not None:
            add_property_menus(menu, plot, self, global_pos or QCursor.pos(), self._pane_containing(source))

    def _add_plugin_menus(self, menu):
        from SciQLop.components.plotting.backend.panel_menus import add_plugin_menus
        add_plugin_menus(menu, self)

    def _plot_containing(self, obj):
        """The panel's plot *obj* is in: for a pane of a projection, the projection."""
        plots = self.plots()
        while obj is not None and obj is not self:
            if obj in plots:
                return obj
            obj = obj.parentWidget()
        return None

    def _pane_containing(self, obj):
        """What holds the axes and curves under *obj*: a pane of a projection, else the plot itself."""
        while obj is not None and obj is not self:
            if hasattr(obj, "rescale_axes"):
                return obj
            obj = obj.parentWidget()
        return None

    def _add_layout_actions(self, menu, source):
        from PySide6.QtWidgets import QMenu
        from SciQLop.components.shortcuts import shortcut_text
        plots = self.plots()
        if not plots:
            return
        sub = QMenu("Autoscale && Layout", menu)
        sub.setToolTipsVisible(True)
        menu.addMenu(sub)
        sub.menuAction().setToolTip(
            "Auto-fit or reset the size of the plots in this panel.")

        plot_under_cursor = self._plot_containing(source)
        if plot_under_cursor is not None:
            action = sub.addAction(
                "Autoscale &this plot\t" + shortcut_text("plot.autoscale"),
                plot_under_cursor.rescale_axes)
            action.setToolTip(
                "Auto-fit this plot's axes to the currently visible data.\n"
                "Same key as hovering the plot and pressing M, which is\n"
                "more precise: it targets just the axis under the cursor\n"
                "and skips any axis you've frozen.")

        autoscale_all = sub.addAction(
            "Autoscale &all plots\t" + shortcut_text("panel.autoscale_all"),
            self._autoscale_all_plots)
        autoscale_all.setToolTip(
            "Auto-fit every plot in this panel to the currently visible data.")

        if len(plots) >= 2:
            equalize = sub.addAction(
                "&Equalize plot heights\t" + shortcut_text("panel.equalize_heights"),
                self._equalize_plot_heights)
            equalize.setToolTip(
                "Reset all plots in this panel to the same height.")

    def _autoscale_all_plots(self):
        for plot in self.plots():
            plot.rescale_axes()

    def _equalize_plot_heights(self):
        self.organize_plots()

    def _selected_axis(self, plot):
        for axis in (plot.x_axis(), plot.y_axis(), plot.y2_axis(),
                     plot.time_axis(), plot.z_axis()):
            if axis is not None and axis.selected():
                return axis
        return None

    def _selected_graph(self, plot):
        for graph in plot.plottables():
            if graph.selected():
                return graph
        return None

    def _add_selection_actions(self, menu, source):
        from PySide6.QtWidgets import QMenu
        from SciQLop.components.shortcuts import shortcut_text
        plot = self._pane_containing(source)
        if plot is None:
            return
        axis = self._selected_axis(plot)
        graph = self._selected_graph(plot)
        if axis is None and graph is None:
            return

        sub = QMenu("Selection", menu)
        sub.setToolTipsVisible(True)
        menu.addMenu(sub)
        sub.menuAction().setToolTip(
            "Act on the axis or graph you've selected in this plot.")

        if axis is not None:
            action = sub.addAction(
                "&Toggle log scale\t" + shortcut_text("plot.toggle_log"))
            action.setCheckable(True)
            action.setChecked(axis.log())
            action.setToolTip(
                "Switch the selected axis between linear and log scale.")
            action.toggled.connect(axis.set_log)

        if graph is not None:
            from SciQLop.core.graph_context import graph_name

            def _toggle_visible():
                graph.set_visible(not graph.visible())
                plot.replot()

            label = "&Hide" if graph.visible() else "&Show"
            action = sub.addAction(
                label + "\t" + shortcut_text("plot.toggle_selection_visibility"), _toggle_visible)
            action.setToolTip(f"Toggle visibility of “{graph_name(graph)}”.")

    def _add_crosshair_action(self, menu):
        from SciQLop.components.shortcuts import shortcut_text
        toggle = getattr(self, "_crosshair_toggle", None)
        if toggle is None:
            return
        shortcut = shortcut_text("panel.toggle_crosshair")
        action = menu.addAction("Crosshair\t" + shortcut)
        action.setCheckable(True)
        action.setChecked(toggle.isChecked())
        action.setToolTip(
            "Show a crosshair and value read-out as you move over plots.")
        action.toggled.connect(toggle.setChecked)

    def _build_export_share_menu(self, menu, plot=None):
        from PySide6.QtWidgets import QMenu
        sub = QMenu("Export", menu)
        sub.setToolTipsVisible(True)
        menu.addMenu(sub)
        sub.menuAction().setToolTip(
            "Save this panel as an image, share it, or copy its Python code.")
        for target in _targets_in_menu_order():
            action = sub.addAction(f"Export as {target.label}\u2026", lambda t=target: self._export_to(t))
            action.setToolTip(f"Save this panel as {target.label} ({', '.join(target.suffixes)}).")
        add_graph_context_actions(sub, self, plot)
        add_menu_entries(sub, PANEL_EXPORT, self._menu_context())

    def _build_templates_menu(self, menu):
        from PySide6.QtWidgets import QMenu
        sub = QMenu("Panel templates", menu)
        sub.setToolTipsVisible(True)
        menu.addMenu(sub)
        template_tooltip = (
            "A panel template stores the plots, products, styling and time "
            "range of this panel \u2014 not the workspace.")
        sub.menuAction().setToolTip(template_tooltip)
        if self._template_source_path:
            update = sub.addAction("Update template", self._update_template)
            update.setToolTip(template_tooltip)
        save = sub.addAction(
            "Save as template\u2026", self._quick_save_template)
        save.setToolTip(template_tooltip)
        export = sub.addAction("Export template\u2026", self._export_template)
        export.setToolTip(template_tooltip)

    def _append_knob_reset_actions(self, menu):
        actions = []
        from SciQLop.components.plotting.panel_introspection import plot_graphs
        for plot in self.plots():
            for child in plot_graphs(plot):
                state = getattr(child, "_knob_state", None)
                if state is not None and state.specs:
                    label = graph_name(child)
                    a = _build_knob_reset_action(state, parent=menu)
                    a.setText(f"Reset inputs: {label}")
                    a.setToolTip(
                        "Restore this curve's adjustable inputs to their "
                        "defaults.")
                    actions.append(a)
        if actions:
            menu.addSeparator()
            for a in actions:
                menu.addAction(a)

    def _export_to(self, target):
        from SciQLop.components.plotting.export import export_panel
        from SciQLop.core.ui.failure_dialog import show_failure
        from SciQLop.user_api.plot import PlotPanel
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export as {target.label}", f"{self.objectName()}{target.suffixes[0]}",
            f"{target.label} ({' '.join('*' + s for s in target.suffixes)})")
        if not path:
            return
        if not path.lower().endswith(tuple(target.suffixes)):
            path += target.suffixes[0]
        try:
            export_panel(PlotPanel(self), path)
        except Exception as e:
            log.error(f"export to {path} failed: {e}", exc_info=True)
            show_failure(self, "Export failed", f"Could not export the panel to {path}.", e)

    def _update_template(self):
        self._save_template_with_preview(self._template_source_path)

    def _save_template_with_preview(self, path, name=None):
        from SciQLop.components.plotting.panel_template import PanelTemplate, save_preview
        t = PanelTemplate.from_panel(self)
        if name:
            t.name = name
        t.to_file(path)
        save_preview(self, path)

    def _quick_save_template(self):
        from PySide6.QtWidgets import QInputDialog
        from SciQLop.components.plotting.panel_template import templates_dir
        name, ok = QInputDialog.getText(
            self, "Save as template", "Template name:",
            text=self.windowTitle(),
        )
        if ok and name.strip():
            from SciQLop.core.ui.failure_dialog import confirm_replace
            path = str(templates_dir() / f"{name.strip()}.json")
            if not confirm_replace(self, path, "template"):
                return
            self._save_template_with_preview(path, name.strip())
            self._template_source_path = path

    def _export_template(self):
        from PySide6.QtWidgets import QFileDialog
        from SciQLop.components.plotting.template_formats import formats_dialog_filter
        path, _ = QFileDialog.getSaveFileName(
            self, "Export panel template",
            f"{self.windowTitle()}.json",
            formats_dialog_filter(),
        )
        if path:
            self._save_template_with_preview(path)

    @SciQLopProperty(TimeRange)
    def time_range(self) -> TimeRange:
        return self.time_axis_range()

    @time_range.setter
    def time_range(self, time_range: TimeRange):
        self.set_time_axis_range(time_range)

    def __repr__(self):
        return f"TimeSyncPanel: {self.objectName()}"

    @SciQLopProperty(str)
    def icon(self) -> str:
        return "QCP"
