import math as _math
import warnings as _warnings

from expression import Nothing, Option, Some
from .enums import PlotType, Orientation, GraphType, BinStrategy, GraphLineStyle
from .protocol import Plottable
from typing import Optional, Tuple, Union, List
from ..gui import get_main_window as _get_main_window
from .._annotations import experimental_api
from PySide6.QtCore import Qt as _Qt
from SciQLop.core import TimeRange, as_time_range
from SciQLop.core import tracing as _tracing
from SciQLopPlots import PlotType as _PlotType, GraphType as _GraphType, SciQLopMultiPlotPanel as _SciQLopMultiPlotPanel
from SciQLop.components.plotting.ui.time_sync_panel import (TimeSyncPanel as _ImplTimeSyncPanel,
                                                            plot_product as _plot_product,
                                                            plot_static_data as _plot_static_data,
                                                            plot_function as _plot_function)
from SciQLop.components.plotting.backend.palette import Palette as _Palette, make_color_list as _make_color_list
from ._plots import to_product_path, plot_product_or_raise, _once_its_product_is_loaded, ProjectionPlot, TimeSeriesPlot, XYPlot, to_plottable, is_time_series_plot, \
    is_projection_plot, is_xy_plot, to_plot, AnyProductType, is_product, _apply_line_style, \
    _apply_graph_options, _given
from ._timeline import Timeline
from ._graphs import (ensure_arrays_of_double, Histogram2D, Waterfall,
                      _create_histogram2d, _create_waterfall,
                      validate_histogram_bins as _validate_histogram_bins,
                      _UNSET, _with_explicit, _check_line_options)
from ._thread_safety import on_main_thread, GuardedImpl
import numpy as np
from speasy.products import SpeasyVariable as _SpeasyVariable
from speasy.core import datetime64_to_epoch as _datetime64_to_epoch
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from SciQLop.user_api.scenes import ScenePlot

def _in_days(seconds: float) -> str:
    days = seconds / 86400
    return f"{days:.3g} day{'' if days == 1 else 's'}"


# A graph's busy flag drops when the fetch ends, but its resampled data (and the
# axis rescale) lands ~20 ms later, and the legend's busy marker lingers for
# SciQLopTheme.busy_hide_delay_ms (500 ms by default). So "settled" means idle
# for this long, not idle once.
# simplify: a time window, not an event; upgrade if SciQLopPlots gains a
# "rendered" signal that covers the resampler and the legend marker.
SETTLE_QUIET_S = 0.6

__all__ = ['PlotPanel', 'plot_panel', 'create_plot_panel']

def _to_sqp_plot_type(plot_type: Union[PlotType, _PlotType]) -> _PlotType:
    if isinstance(plot_type, _PlotType):
        return plot_type
    if plot_type == PlotType.TimeSeries:
        return _PlotType.TimeSeries
    elif plot_type == PlotType.Projection:
        return _PlotType.Projections
    elif plot_type == PlotType.XY:
        return _PlotType.BasicXY
    else:
        raise ValueError(f"Unknown plot type {plot_type}")


def _to_sqp_graph_type(graph_type: Union[GraphType, _GraphType]) -> _GraphType:
    if isinstance(graph_type, _GraphType):
        return graph_type
    if graph_type == GraphType.Line:
        return _GraphType.Line
    elif graph_type == GraphType.Curve:
        return _GraphType.ParametricCurve
    elif graph_type == GraphType.ColorMap:
        return _GraphType.ColorMap
    elif graph_type == GraphType.Scatter:
        return _GraphType.Scatter
    elif graph_type == GraphType.Waterfall:
        return _GraphType.Waterfall
    else:
        raise ValueError(f"Unknown graph type {graph_type}")


def _to_sqp_orientation(orientation: Orientation) -> _Qt.Orientation:
    if orientation == Orientation.Horizontal:
        return _Qt.Orientation.Horizontal
    elif orientation == Orientation.Vertical:
        return _Qt.Orientation.Vertical
    else:
        raise ValueError(f"Unknown orientation {orientation}")


def _speasy_variable_to_arrays(v: _SpeasyVariable):
    """Extract (x, y) or (x, y, z) float64 arrays from a SpeasyVariable.

    ``ascontiguousarray(dtype=float64)`` only copies when the source is not
    already float64 and C-contiguous (same convention as
    ``ensure_arrays_of_double``)."""
    time = _datetime64_to_epoch(v.time)
    values = np.ascontiguousarray(v.values, dtype=np.float64)
    numeric_axes = [ax for ax in v.axes[1:] if np.issubdtype(ax.values.dtype, np.number)]
    if numeric_axes:
        return time, np.ascontiguousarray(numeric_axes[0].values, dtype=np.float64), values
    return time, values


def _maybe_product(*args, **kwargs) -> Option[List[str]]:
    if len(args) == 1 and is_product(args[0]):
        return Some(to_product_path(args[0]))
    if "product" in kwargs and is_product(kwargs["product"]):
        return Some(to_product_path(kwargs["product"]))
    return Nothing


def _maybe_callable(*args, **kwargs) -> Option[callable]:
    if len(args) == 1 and callable(args[0]):
        return Some(args[0])
    if "callback" in kwargs and callable(kwargs["callback"]):
        return Some(kwargs["callback"])
    return Nothing


def _normalize_plot_index(plot_index: int, n_plots: int) -> int:
    """Resolve Python-style negative indices and validate the range."""
    index = plot_index + n_plots if plot_index < 0 else plot_index
    if not 0 <= index < n_plots:
        raise IndexError(f"plot_index {plot_index} out of range (0..{n_plots - 1})")
    return index


def _normalize_plot_kwargs(kwargs: dict) -> dict:
    """Normalize panel-level plot kwargs: resolve plot_type, derive graph_type
    for non-time-series. Keeps the conversion consistent across plot_product
    / plot_data / plot_function.

    Note: ``plot_type`` is still forwarded to ``SciQLopMultiPlotPanel.plot``
    because the C++ side needs it to choose subplot type. The panel's
    internal dispatcher may forward it further into ``line()``/``colormap()``;
    that residual leak is a SciQLopPlots concern (the C++ panel should pop
    plot_type after consuming it).
    """
    kwargs["plot_type"] = _to_sqp_plot_type(kwargs.get("plot_type", PlotType.TimeSeries))
    if kwargs.get("graph_type") is not None:
        kwargs["graph_type"] = _to_sqp_graph_type(kwargs["graph_type"])
    elif kwargs["plot_type"] != _PlotType.TimeSeries:
        kwargs["graph_type"] = _GraphType.ParametricCurve
    return kwargs


def _follow_panel_time_range(panel_impl, function_graph) -> None:
    """Drive a callback graph on an XY plot from the panel's time range.

    The graph is fed the current range right away; otherwise it stays empty until
    the time range changes."""
    # SciQLopPlots wires a callback graph to its own plot's x axis. On an XY plot
    # that axis holds data values, not time, so panning it would call back with
    # them as (start, stop). observe() replaces that link; None leaves none.
    function_graph.observe(None)
    panel_impl.time_range_changed.connect(function_graph.set_range)
    current = panel_impl.time_axis_range()
    if not (_math.isnan(current.start()) or _math.isnan(current.stop())):
        function_graph.set_range(current)


def _wrap_plot(impl):
    """The user_api plot for a SciQLopPlots plot, or None for a plot kind it has no wrapper for."""
    if is_time_series_plot(impl):
        return TimeSeriesPlot(impl)
    if is_projection_plot(impl):
        return ProjectionPlot(impl)
    if is_xy_plot(impl):
        return XYPlot(impl)
    return None


class PlotPanel(GuardedImpl):
    """A class representing a plot panel in the SciQLop application.
    This class provides methods to create and manage plots within the panel.
    """

    def __init__(self, impl: _ImplTimeSyncPanel):
        self._impl: _ImplTimeSyncPanel = impl
        self._impl.destroyed.connect(self._on_destroyed)
        self._impl.set_color_palette(_make_color_list(_Palette()))

    def _on_destroyed(self):
        self._impl = None

    def _get_impl_or_raise(self) -> _ImplTimeSyncPanel:
        if self._impl is None:
            raise ValueError("The plot panel does not exist anymore.")
        return self._impl

    @property
    @experimental_api()
    @on_main_thread
    def name(self) -> str:
        """The panel's unique name. Renaming to a name already taken adds a
        number to keep it unique."""
        return self._get_impl_or_raise().objectName()

    @name.setter
    @on_main_thread
    def name(self, name: str) -> None:
        self._get_impl_or_raise().setObjectName(str(name))

    @experimental_api()
    @on_main_thread
    def add_sub_panel(self, orientation: Orientation = Orientation.Horizontal) -> "PlotPanel":
        _panel = _SciQLopMultiPlotPanel(self._impl, synchronize_x=False,
                                        synchronize_time=True, orientation=_to_sqp_orientation(orientation))
        self._impl.add_panel(_panel)
        return PlotPanel(_panel)

    @experimental_api()
    @on_main_thread
    def close(self) -> None:
        """Safely close and destroy this plot panel.

        The panel disappears immediately, even if one of its data callbacks is
        still running: a slow fetch cannot freeze the application.

        This is the public equivalent of
        ``SciQLopMainWindow.remove_panel(panel.name)``. Calling the internal
        ``CDockWidget.closeDockWidget()`` path directly can crash SciQLop
        because it skips Python-side cleanup of the PanelContainer and the
        destroyed-signal handlers.
        """
        impl = self._get_impl_or_raise()
        name = impl.objectName()
        _get_main_window().remove_panel(name)

    @experimental_api()
    @on_main_thread
    def is_busy(self) -> bool:
        """Return True if any graph in this panel is still fetching data."""
        impl = self._get_impl_or_raise()
        for plot in impl.plots() or []:
            for graph in plot.plottables() or []:
                if bool(graph.property("busy")):
                    return True
        return False

    @on_main_thread
    def settle(self, timeout: Optional[float] = None) -> None:
        """Block until the panel shows its data: fetched, drawn and rescaled.

        Call it after changing the time range and before ``save()``, so the
        export holds the new data. Qt events keep being processed meanwhile.

        Parameters
        ----------
        timeout : float, optional
            Seconds to wait at most. ``None`` waits as long as it takes.

        Raises
        ------
        TimeoutError
            If the panel is still loading after ``timeout`` seconds.
        """
        if not self._settle(timeout, poll_interval=0.01):
            raise TimeoutError(f"panel {self.name!r} still loading after {timeout} s")

    @experimental_api()
    @on_main_thread
    def wait_for_data(self, timeout: float = 10.0, poll_interval: float = 0.1) -> bool:
        """Like ``settle()``, but returns False on timeout instead of raising.

        Returns True if the panel settled before the timeout.
        """
        return self._settle(timeout, poll_interval)

    def _settle(self, timeout: Optional[float], poll_interval: float) -> bool:
        import time
        from PySide6.QtCore import QCoreApplication

        deadline = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        idle_since = None
        while deadline is None or time.monotonic() < deadline:
            QCoreApplication.processEvents()
            now = time.monotonic()
            idle_since = None if self.is_busy() else (idle_since or now)
            if idle_since is not None and now - idle_since >= SETTLE_QUIET_S:
                return True
            time.sleep(max(0.001, float(poll_interval)))
        return False

    @_once_its_product_is_loaded
    @on_main_thread
    @_tracing.traced("PlotPanel.plot_product", cat="plot")
    def plot_product(self, product: AnyProductType, plot_index=-1, *,
                     plot_type=_UNSET, graph_type=_UNSET, product_inputs=_UNSET,
                     time_offset=_UNSET, **kwargs) -> Tuple[ProjectionPlot | TimeSeriesPlot, Plottable]:
        """Plot a product in the panel.

        Parameters
        ----------
        product : AnyProductType
            A product path: ``str``, list of ``str``, or a ``VirtualProduct``.
        plot_index : int
            Existing subplot to draw into. -1 (or out of range) appends a new one.
        plot_type : PlotType, optional
            TimeSeries (default), Projection or XY.
        graph_type : GraphType, optional
            Line (default), Curve, ColorMap or Scatter.
        product_inputs : dict, optional
            Initial values for the product's parameters (the knobs shown in
            the inspector), e.g. ``{"coordinate_system": "gsm"}`` for an SSC
            trajectory or AMDA template parameters. Unknown names are ignored.
        time_offset : float, optional
            Seconds; data is fetched ``time_offset`` later and drawn at the panel's
            time, e.g. 27 days to overlay the next solar rotation. The legend shows the shift
            (``B (+27 days, 0:00:00)``) and saved templates keep it.
        **kwargs
            Forwarded to SciQLopPlots. Note: component labels, the graph name
            and log scales are supplied by the product's provider, so passing
            them here is unsupported for products.

        Returns
        -------
        Tuple[ProjectionPlot | TimeSeriesPlot, Plottable]
        """
        kwargs = _with_explicit(kwargs, plot_type=plot_type, graph_type=graph_type,
                                product_inputs=product_inputs, time_offset=time_offset)
        kwargs = _normalize_plot_kwargs(kwargs)
        _p, _g = plot_product_or_raise(self._get_impl_or_raise(), product, index=plot_index, **kwargs)
        wrapped_plot = to_plot(_p)
        return wrapped_plot, to_plottable(_g, plot=wrapped_plot)

    @on_main_thread
    @_tracing.traced("PlotPanel.plot_data", cat="plot")
    def plot_data(self, x, y=None, z=None, plot_index=-1, *, labels=_UNSET,
                  name=_UNSET, plot_type=_UNSET, graph_type=_UNSET, colors=_UNSET,
                  y_log_scale=_UNSET, z_log_scale=_UNSET, line_style=_UNSET,
                  line_shape=_UNSET, gap_threshold=_UNSET,
                  **kwargs) -> Tuple[
            ProjectionPlot | TimeSeriesPlot, Plottable]:
        """Plot static data or a SpeasyVariable in the panel.

        Parameters
        ----------
        x : array-like or SpeasyVariable
            X data, or a SpeasyVariable (time + values extracted automatically).
        y : array-like, optional
            Y data. Not needed if ``x`` is a SpeasyVariable. A 2-D ``y`` draws
            one line per column.
        z : array-like, optional
            2-D Z data ``[len(x), len(y)]`` → builds a colormap.
        plot_index : int
            Existing subplot to draw into. -1 (or out of range) appends a new one.
        labels : list[str], optional
            Per-component legend names.
        name : str, optional
            Graph name.
        plot_type : PlotType, optional
            TimeSeries (default), Projection or XY.
        graph_type : GraphType, optional
            Line (default), Curve, ColorMap or Scatter.
        colors : list, optional
            Per-component colors; defaults to the panel palette.
        y_log_scale, z_log_scale : bool, optional
            Use a logarithmic Y / Z scale.
        line_style : GraphLineStyle, optional
            Line style for the created graph. Defaults to upstream style.
        line_shape : LineShape, optional
            Straight segments (default) or steps (``LineShape.StepLeft`` ...).
        gap_threshold : float, optional
            Line graphs only: break the line where a step is more than this many
            times its neighbours'. ``0`` never breaks it, for step or state data.
        **kwargs
            Forwarded to SciQLopPlots.

        Returns
        -------
        Tuple[ProjectionPlot | TimeSeriesPlot, Plottable]
        """
        # `name` is deliberately NOT forwarded through `kwargs` to
        # `_plot_static_data`: the SciQLopPlots `line()`/`scatter()`/
        # `parametric_curve()` bindings reject an upfront `name=` keyword
        # (only `colormap()` accepts it) — verified directly against
        # SciQLopPlots 0.29.2 — and `plot_data`'s 1-D/2-D `y` path always
        # goes through `line()`. Applying it via `set_name()` on the created
        # graph works uniformly across every graph type (same pattern as
        # `plot_function`), so that is the only path used here.
        _check_line_options(_given(line_shape), _given(gap_threshold))
        kwargs = _with_explicit(kwargs, labels=labels,
                                plot_type=plot_type, graph_type=graph_type,
                                colors=colors, y_log_scale=y_log_scale,
                                z_log_scale=z_log_scale)
        if isinstance(x, _SpeasyVariable):
            arrays = _speasy_variable_to_arrays(x)
            x, y = arrays[0], arrays[1]
            z = arrays[2] if len(arrays) == 3 else None
        elif y is None:
            raise ValueError(
                "y data is required unless x is a SpeasyVariable")

        kwargs = _normalize_plot_kwargs(kwargs)
        if kwargs["plot_type"] == _PlotType.Projections and name is not _UNSET:
            kwargs["name"] = name  # set_name() can't rename a projection's pane legends
        _p, _g = _plot_static_data(self._get_impl_or_raise(), *ensure_arrays_of_double(x, y, z), index=plot_index,
                                   **kwargs)
        if name is not _UNSET:
            _g.set_name(name)
        _apply_graph_options(_g, line_style, line_shape, gap_threshold)
        wrapped_plot = to_plot(_p)
        return wrapped_plot, to_plottable(_g, plot=wrapped_plot)

    @on_main_thread
    def plot_scene(self, scene) -> "ScenePlot":
        """Plot a planetary scene (a registered name or a Scene): the body, its boundaries
        summarised over the panel's time range, all in the scene's frame and unit.
        Add spacecraft with ``add_trajectory``."""
        from SciQLop.components.scenes.model import resolve
        from SciQLop.components.scenes.scene_plot import create_scene_plot
        from SciQLop.user_api.scenes import ScenePlot
        resolved = resolve(scene)
        sp = ScenePlot(create_scene_plot(self._get_impl_or_raise(), resolved), resolved)
        for kind, model in resolved.boundaries.items():
            sp.set_boundary(kind, model)
        return sp

    @on_main_thread
    def add(self, kind: str, **config):
        """Add a plot of a registered plot kind, built from its config — the same path templates and plugins use.

        ``panel.add("sciqlop.timeseries", product="speasy/amda/imf")`` (or ``products=[path, ...]``),
        ``panel.add("sciqlop.scenes.projection", scene="Earth environment", trajectories=["MMS1"])``,
        ``panel.add("vdf.slice_plot", product="vdf//mms1/dis", plane="XY")``. Returns what the plot kind builds
        (a TimeSeriesPlot, a ScenePlot, or the plugin's own object). Unknown config keys of a time-series plot
        raise ValueError."""
        from SciQLop.core.plot_kinds import PLOT_KINDS
        plot_kind = PLOT_KINDS.get(kind)
        if plot_kind.from_config is None:
            raise ValueError(f"plot kind {kind!r} cannot be built from a config")
        return plot_kind.from_config(self._get_impl_or_raise(), config)

    @on_main_thread
    @_tracing.traced("PlotPanel.plot_function", cat="plot")
    def plot_function(self, f, plot_index=-1, *, labels=_UNSET, name=_UNSET,
                      plot_type=_UNSET, graph_type=_UNSET, colors=_UNSET,
                      y_log_scale=_UNSET, z_log_scale=_UNSET, **kwargs) -> Tuple[
            ProjectionPlot | TimeSeriesPlot, Plottable]:
        """Plot a callback ``f(start, stop) -> (x, y[, z])`` that is re-evaluated
        whenever the panel's time range changes.

        Parameters
        ----------
        f : callable
            ``f(start, stop)`` returning ``(x, y)`` for a line/scatter/curve or
            ``(x, y, z)`` for a colormap. ``start``/``stop`` are epoch seconds.
        plot_index : int
            Existing subplot to draw into. -1 (or out of range) appends a new one.
        labels : list[str], optional
            Per-component names shown in the legend. For callbacks the *number*
            of lines is detected from the data, so labels are cosmetic; if
            omitted, components are auto-named from the callback's name.
        name : str, optional
            Graph name. Defaults to ``f.__name__`` (used as the base for
            auto-generated component names) unless ``f`` is a lambda.
        plot_type : PlotType, optional
            TimeSeries (default), Projection or XY.
        graph_type : GraphType, optional
            Line (default), Curve, ColorMap or Scatter.
        colors : list, optional
            Per-component colors; defaults to the panel palette.
        y_log_scale, z_log_scale : bool, optional
            Use a logarithmic Y / Z (colormap) scale.
        **kwargs
            Forwarded to SciQLopPlots (e.g. ``gradient`` for colormaps).

        Returns
        -------
        Tuple[ProjectionPlot | TimeSeriesPlot, Plottable]
        """
        # `name` is deliberately NOT forwarded through `kwargs` to
        # `_plot_function`: the SciQLopPlots `line()`/`scatter()`/
        # `parametric_curve()` bindings reject an upfront `name=` keyword
        # (only `colormap()` accepts it) — verified directly against
        # SciQLopPlots 0.29.2. Applying it via `set_name()` on the created
        # graph works uniformly across every graph type, so that is the only
        # path used here.
        resolved_name = name
        if resolved_name is _UNSET and labels is _UNSET:
            hint = getattr(f, "__name__", None)
            if hint and hint != "<lambda>":
                resolved_name = hint
        kwargs = _with_explicit(kwargs, labels=labels,
                                plot_type=plot_type, graph_type=graph_type,
                                colors=colors, y_log_scale=y_log_scale,
                                z_log_scale=z_log_scale)
        kwargs = _normalize_plot_kwargs(kwargs)
        _p, _g = _plot_function(self._get_impl_or_raise(), f, index=plot_index, **kwargs)
        if resolved_name is not _UNSET:
            _g.set_name(resolved_name)
        wrapped_plot = to_plot(_p)
        return wrapped_plot, to_plottable(_g, plot=wrapped_plot)

    @experimental_api()
    @on_main_thread
    def add_timeline(self, *, lane_height: Optional[int] = None,
                     plot_index: int = -1) -> Tuple[TimeSeriesPlot, Timeline]:
        """Add a compact plot of interval lanes, synced with the panel's time axis.

        Parameters
        ----------
        lane_height : int, optional
            Minimum height of one lane in pixels. None keeps SciQLopPlots' default.
        plot_index : int
            Index in the panel where the plot is created. -1 = append.

        Returns
        -------
        Tuple[TimeSeriesPlot, Timeline]
            The new plot and the timeline to feed with :meth:`Timeline.set_intervals`.

        Examples
        --------
        >>> plot, tl = panel.add_timeline()
        >>> tl.set_intervals(["2026-01-01T00:00", "2026-01-01T02:00"],
        ...                  ["2026-01-01T01:00", "2026-01-01T03:00"],
        ...                  lane=["MAG", "MAG"], category=["survey", "burst"])
        """
        impl = self._get_impl_or_raise()
        plot_impl, timeline_impl = (impl.add_timeline(index=int(plot_index)) if lane_height is None
                                    else impl.add_timeline(int(lane_height), int(plot_index)))
        return TimeSeriesPlot(plot_impl), Timeline(timeline_impl)

    @experimental_api()
    @on_main_thread
    def histogram2d(self, *args, name: str = "histogram",
                    x_bins: Union[int, np.ndarray] = 100,
                    y_bins: Union[int, np.ndarray] = 100,
                    x_bin_strategy: BinStrategy = BinStrategy.Linear,
                    y_bin_strategy: BinStrategy = BinStrategy.Linear,
                    z_log_scale: bool = False, gradient=None,
                    plot_index: int = -1):
        """Add a 2D density histogram in a new plot.

        Parameters
        ----------
        *args : callable or (x, y)
            Either a callback ``f(start, stop) -> (x, y)`` that is
            called automatically when the time range changes, or two
            array-like arguments ``(x, y)`` with static scatter data.
            Both paths create an XY plot.
        name : str
            Histogram label (shown in legend).
        x_bins, y_bins : int
            Number of bins along each axis. Explicit bin edges are not
            supported yet (NotImplementedError).
        x_bin_strategy, y_bin_strategy : BinStrategy
            ``Linear`` or ``Log`` bin spacing. ``SymLog`` is not supported
            yet (NotImplementedError).
        z_log_scale : bool
            Use a logarithmic color scale.
        gradient
            Color gradient for the density map. None keeps the default.
        plot_index : int
            Index in the panel where the new plot is created. -1 = append.

        Returns
        -------
        Tuple[XYPlot, Histogram2D]
            The newly created plot and the histogram plottable.

        Examples
        --------
        >>> import numpy as np
        >>> panel = create_plot_panel()
        >>> x = np.random.randn(1000)
        >>> y = np.random.randn(1000)
        >>> plot, hist = panel.histogram2d(x, y, x_bins=50, y_bins=50, name="density")
        """
        _validate_histogram_bins(x_bins, y_bins)
        impl = self._get_impl_or_raise()
        plot_impl = impl.create_plot(plot_index, _PlotType.BasicXY)
        hist = _create_histogram2d(plot_impl, *args, name=name,
                                   x_bins=x_bins, y_bins=y_bins,
                                   x_bin_strategy=x_bin_strategy,
                                   y_bin_strategy=y_bin_strategy,
                                   z_log_scale=z_log_scale, gradient=gradient)
        if len(args) == 1 and callable(args[0]):
            _follow_panel_time_range(impl, hist._impl)
        return XYPlot(plot_impl), hist

    @experimental_api()
    @on_main_thread
    def waterfall(self, x, y, z, *, plot_index: int = -1, name=None,
                  offsets=None, gain=1.0, normalize=False,
                  color=None) -> Waterfall:
        """Add a waterfall graph in a new or existing plot.

        Parameters
        ----------
        x : array-like, shape (N,)
            Shared x-axis values.
        y : array-like, shape (M,)
            Per-line y-axis values (used for shape validation only).
        z : array-like, shape (M, N)
            Data matrix: one row per line, one column per x value.
        plot_index : int, optional
            Existing subplot to draw into. -1 appends a new TimeSeries plot.
        name : str, optional
            Graph name.
        offsets : float or array-like, optional
            Vertical spacing between lines.
        gain : float, optional
            Amplitude scaling factor. Defaults to 1.0.
        normalize : bool, optional
            Normalize each line independently. Defaults to False.
        color : str, QColor or sequence, optional
            Line color(s).

        Returns
        -------
        Waterfall
            The waterfall plottable.

        Examples
        --------
        >>> import numpy as np
        >>> panel = create_plot_panel()
        >>> x = np.linspace(0, 10, 100)
        >>> y = np.linspace(0, 5, 20)
        >>> z = np.sin(x) * np.exp(-y[:, None])
        >>> wf = panel.waterfall(x, y, z, name="spectrogram stack")
        """
        impl = self._get_impl_or_raise()
        plot_impl = impl.create_plot(plot_index, _PlotType.TimeSeries)
        return _create_waterfall(plot_impl, x, y, z,
                                 name=name, offsets=offsets,
                                 gain=gain, normalize=normalize,
                                 color=color)

    @experimental_api()
    @on_main_thread
    def add_layer(self, func, plot_index: int = 0, scope: str = "auto",
                  **initial_knobs):
        """Attach an annotation layer to an existing plot in this panel.

        Parameters
        ----------
        func : callable
            A function ``f(start, stop, **knobs) -> list[Marker|Span|HLine]``.
        plot_index : int
            Index of the subplot to attach the layer to. Defaults to 0 (first plot).
        scope : {"auto", "panel", "plot"}, optional
            Where the layer's spans render and where its inspector node lives.
            "panel" → spans on every plot in the panel; "plot" → spans on the
            target plot only; "auto" → "plot" for data-aware layers,
            "panel" for range-only layers.
        **initial_knobs
            Initial values for the layer's knob parameters.
        """
        from SciQLop.components.plotting.ui.time_sync_panel import wire_layer_renderer
        from SciQLopPlots import SciQLopPlot

        if scope not in ("auto", "panel", "plot"):
            raise ValueError(
                f"invalid layer scope {scope!r}: expected 'auto', 'panel' or 'plot'")
        impl = self._get_impl_or_raise()
        plots = impl.plots()
        plot_index = _normalize_plot_index(plot_index, len(plots))

        target = plots[plot_index]
        name = target.objectName()
        for child in impl.findChildren(SciQLopPlot):
            if child.objectName() == name:
                target = child
                break

        return wire_layer_renderer(target, func,
                                    initial_knobs=initial_knobs or None,
                                    panel=impl, scope=scope)

    @experimental_api()
    @on_main_thread
    def add_catalog_overlay(self, catalog_path: str, *, override_color=None, show_spans: bool = True):
        """Attach a catalog overlay to this panel.

        Parameters
        ----------
        catalog_path : str
            Fully-qualified catalog path, e.g. ``"Catalogs (cocat-rs)//events"``.
        override_color : str, optional
            Display color for the overlay spans.
        show_spans : bool, optional
            ``False`` attaches the catalog without drawing its events: the
            panel's Jump mode still jumps to them.

        Returns
        -------
        CatalogOverlay
            Handle for the attached overlay.
        """
        from SciQLop.user_api.catalogs._overlay import add_catalog_overlay
        return add_catalog_overlay(self, catalog_path,
                                   override_color=override_color, show_spans=show_spans)

    @experimental_api()
    @on_main_thread
    def remove_catalog_overlay(self, overlay) -> None:
        """Detach a catalog overlay from this panel.

        Parameters
        ----------
        overlay : CatalogOverlay
            Overlay handle returned by :meth:`add_catalog_overlay`.
        """
        from SciQLop.user_api.catalogs._overlay import remove_catalog_overlay
        remove_catalog_overlay(self, overlay)

    @property
    @on_main_thread
    def catalog_mode(self) -> str:
        """How the panel's catalog overlays react: ``"view"`` (clicking an
        event selects it), ``"jump"`` (picking an event in the catalog browser
        moves the panel to it) or ``"edit"`` (Shift+click draws a new event;
        spans of editable catalogs can be moved). The same as the panel's mode
        combo and Ctrl+Shift+M."""
        return self._get_impl_or_raise().catalog_manager.mode.value

    @catalog_mode.setter
    @on_main_thread
    def catalog_mode(self, mode: str) -> None:
        from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
        try:
            value = InteractionMode(str(mode).lower())
        except ValueError:
            choices = ", ".join(m.value for m in InteractionMode)
            raise ValueError(f"unknown catalog mode {mode!r}: expected one of {choices}") from None
        self._get_impl_or_raise().catalog_manager.mode = value

    @_once_its_product_is_loaded
    @on_main_thread
    def plot(self, *args, plot_index=-1, **kwargs) -> Tuple[ProjectionPlot | TimeSeriesPlot, Plottable] | None:
        """Omnibus plotting entry point — dispatches on argument type.

        Accepts, and forwards ``**kwargs`` to the matching typed method:

        - ``plot(speasy_variable, ...)``         → :meth:`plot_data`
        - ``plot(product, ...)``                 → :meth:`plot_product`
          (``str`` / list of ``str`` / ``VirtualProduct``)
        - ``plot(callable, ...)``                → :meth:`plot_function`
        - ``plot(x, y[, z], ...)``               → :meth:`plot_data`
        - ``plot(x, y, z, graph_type=Waterfall)`` → :meth:`waterfall`

        For documented, discoverable options (``labels``, ``name``,
        ``plot_type``, ``graph_type``, ``colors``, ``y_log_scale``,
        ``z_log_scale``) prefer the typed methods — they list these in their
        signatures. Any of them may also be passed here as keyword arguments
        and are forwarded unchanged to ``plot_data``/``plot_function``. For
        products, only ``plot_type``/``graph_type`` are supported this way:
        component labels, the graph name and log scales are supplied by the
        product's provider, so passing them here is unsupported for products.

        Returns
        -------
        Tuple[Plot, Plottable] or None
        """
        if len(args) == 1 and isinstance(args[0], _SpeasyVariable):
            return self.plot_data(args[0], plot_index=plot_index, **kwargs)
        if len(args) <= 1:  # product or callable
            product = _maybe_product(*args, **kwargs)
            if product is not Nothing:
                kwargs.pop("product", None)
                return self.plot_product(product.value, plot_index, **kwargs)
            callback = _maybe_callable(*args, **kwargs)
            if callback is not Nothing:
                kwargs.pop("callback", None)
                return self.plot_function(callback.value, plot_index, **kwargs)
            raise ValueError(
                "plot() could not interpret its arguments: expected a product "
                "path (str, list of str or VirtualProduct), a callable "
                "f(start, stop), a SpeasyVariable, or data arrays (x, y[, z])")
        # static data plot (x, y, [z])
        graph_type = kwargs.get("graph_type")
        if graph_type in (GraphType.Waterfall, _GraphType.Waterfall):
            x, y, z = args
            wf_kwargs = {k: kwargs.pop(k) for k in
                         ("name", "offsets", "gain", "normalize", "color")
                         if k in kwargs}
            wf = self.waterfall(x, y, z, plot_index=plot_index, **wf_kwargs)
            return self.plots[-1], wf
        return self.plot_data(*args, plot_index=plot_index, **kwargs)

    @on_main_thread
    def remove_plot(self, plot_index: int) -> None:
        """Remove the plot at ``plot_index`` from the panel.

        Python-style negative indices are supported (``-1`` removes the last
        plot). Note that remaining plots slide down: removing index 0 twice
        removes the first *two* plots.
        """
        impl = self._get_impl_or_raise()
        plots = impl.plots()
        impl.remove_plot(plots[_normalize_plot_index(plot_index, len(plots))])

    @property
    @on_main_thread
    def time_range(self) -> TimeRange:
        return self._get_impl_or_raise().time_axis_range()

    @time_range.setter
    def time_range(self, time_range: Union[TimeRange, tuple, list]):
        self._set_time_range(time_range)
        cut = self._cut_by_zoom_limit(as_time_range(time_range))
        if cut:
            _warnings.warn(cut, stacklevel=2)

    @on_main_thread
    def _cut_by_zoom_limit(self, asked: TimeRange) -> str:
        """What to tell whoever asked for more than this panel shows; "" when all of it fits."""
        limit, span = self.zoom_limit_seconds, abs(asked.stop() - asked.start())
        if not limit or span <= limit * (1 + 1e-9):
            return ""
        return (f"{_in_days(span)} asked, but this panel's zoom limit is {_in_days(limit)}: it shows the middle of "
                "that range. Set panel.zoom_limit_seconds = 0 first to see it all.")

    @on_main_thread
    def _set_time_range(self, time_range: Union[TimeRange, tuple, list]):
        impl = self._get_impl_or_raise()
        plots = impl.plots()
        time_range = as_time_range(time_range)
        t0, t1 = float(time_range.start()), float(time_range.stop())
        if not (_math.isfinite(t0) and _math.isfinite(t1)):
            raise ValueError(
                f"time range bounds must be finite (got start={t0}, stop={t1})")
        if t0 == t1:
            raise ValueError(f"zero-width time range ({t0} == {t1})")
        with _tracing.zone("panel.set_time_range", cat="panel",
                           n_plots=len(plots), t0=t0, t1=t1, dt=t1 - t0):
            with _tracing.zone("panel.set_time_axis_range", cat="panel", t0=t0, t1=t1):
                impl.set_time_axis_range(time_range)
            for plot in plots:
                if hasattr(plot, 'set_time_range'):
                    with _tracing.zone("plot.set_time_range", cat="panel", t0=t0, t1=t1):
                        plot.set_time_range(time_range)

    def _get_time_range_bar(self):
        return getattr(self._get_impl_or_raise(), '_time_range_bar', None)

    @property
    @on_main_thread
    def duration(self) -> str:
        bar = self._get_time_range_bar()
        return bar.duration_text if bar else ""

    @duration.setter
    @on_main_thread
    def duration(self, value: str):
        bar = self._get_time_range_bar()
        if bar:
            bar.duration_text = value

    @property
    @on_main_thread
    def zoom_limit_seconds(self) -> float:
        """Maximum allowed time-axis span, in seconds. 0 means unlimited.

        Time-axis ranges larger than this are centered-and-clipped to this
        size by SciQLopPlots. Plugins pushing fixed-window data (CDF files,
        archival records, …) should bump this before setting
        ``panel.time_range`` so a multi-day variable isn't collapsed to the
        default 1-day window; ``panel.time_range`` warns when it cuts a range.
        """
        bar = self._get_time_range_bar()
        return float(bar.max_range_seconds) if bar else 0.0

    @zoom_limit_seconds.setter
    @on_main_thread
    def zoom_limit_seconds(self, value: float):
        value = float(value)
        if value < 0:
            raise ValueError(
                f"zoom_limit_seconds must be >= 0 (0 = unlimited), got {value}")
        bar = self._get_time_range_bar()
        if bar:
            bar.max_range_seconds = value

    @on_main_thread
    def step_forward(self, n: int = 1):
        bar = self._get_time_range_bar()
        if bar:
            bar.step(n)

    @on_main_thread
    def step_backward(self, n: int = 1):
        bar = self._get_time_range_bar()
        if bar:
            bar.step(-n)

    @on_main_thread
    def move_plot(self, from_index: int, to_index: int) -> None:
        """Move the plot at ``from_index`` so that it ends up at ``to_index``.

        Both indices are 0-based from the top; negative indices count from the
        end. The other plots keep their relative order.
        """
        impl = self._get_impl_or_raise()
        n_plots = len(impl.plots())
        impl.move_plot(_normalize_plot_index(from_index, n_plots),
                       _normalize_plot_index(to_index, n_plots))

    @property
    @on_main_thread
    def plots(self):
        return list(filter(lambda p: p is not None, map(_wrap_plot, self._get_impl_or_raise().plots())))

    @on_main_thread
    def save(self, path: str, *, width: int = 0, height: int = 0,
             scale: Optional[float] = None) -> None:
        """Save the panel as an image or document.

        The format comes from the file extension: .png, .pdf, .jpg, .jpeg, .bmp,
        plus any format a loaded plugin adds.

        Parameters
        ----------
        path : str
            Destination file path. Extension picks the format (see above)
        width, height : int
            Image size in pixels (points for PDF). 0 keeps the panel's size.
        scale : float, optional
            Multiplies the panel's size for raster formats, e.g. 2 for a
            high-resolution PNG. Ignored along an axis given explicitly.
            Defaults to the screen's pixel ratio, so the image matches what
            is on screen (2 on a HiDPI display).

        Examples
        --------
        >>> panel.save("quicklook.png", width=1600, height=900)
        """
        from SciQLop.components.plotting.export import export_panel
        export_panel(self, path, width=width, height=height, scale=scale)

    @on_main_thread
    def save_template(self, name_or_path: str) -> None:
        from SciQLop.components.plotting.panel_template import PanelTemplate, templates_dir, save_preview
        impl = self._get_impl_or_raise()
        t = PanelTemplate.from_panel(impl)
        from SciQLop.components.plotting.template_formats import template_suffixes
        if '/' not in name_or_path and '\\' not in name_or_path:
            suffix = next((s for s in template_suffixes() if name_or_path.endswith(s)), "")
            t.name = name_or_path.removesuffix(suffix) if suffix else name_or_path
            if not suffix:
                name_or_path = name_or_path + '.json'
            name_or_path = str(templates_dir() / name_or_path)
        t.to_file(name_or_path)
        save_preview(impl, name_or_path)

    def _repr_pretty_(self, p, cycle):
        if cycle:
            p.text("PlotPanel(...)")
        else:
            with p.group(4, "PlotPanel(", ")"):
                p.breakable()
                p.pretty(self.time_range)
                p.breakable()
                for i, plot in enumerate(self.plots):
                    if i > 0:
                        p.text(",")
                        p.breakable()
                    p.pretty(plot)


@on_main_thread
def plot_panel(name: str) -> Optional[PlotPanel]:
    """Get a plot panel by name.

    Args:
        name (str): The name of the plot panel.

    Returns:
        Optional[PlotPanel]: The plot panel if found, otherwise None.
    """
    if not isinstance(name, str):
        raise TypeError(f"panel name must be a str, got {type(name).__name__}")
    p = _get_main_window().plot_panel(name)
    if p is not None:
        return PlotPanel(p)
    return None


@on_main_thread
def create_plot_panel(name: Optional[str] = None) -> PlotPanel:
    """Create a new plot panel.

    Args:
        name (Optional[str]): The panel name. Made unique if already taken;
            defaults to an automatic "Panel" name.

    Returns:
        PlotPanel: The newly created plot panel.
    """
    if name is not None and not isinstance(name, str):
        raise TypeError(f"panel name must be a str, got {type(name).__name__}")
    return PlotPanel(_get_main_window().new_plot_panel(name=name))


@on_main_thread
def list_plot_panels() -> List[str]:
    """Names of every open plot panel; pass one to :func:`plot_panel` to get it."""
    return _get_main_window().plot_panels()
