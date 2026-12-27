# SciQLop/user_api/virtual_products/debug.py
"""Debug panel creation and overlay management for %%vp --debug."""
import traceback
from typing import Optional

from SciQLop.user_api.virtual_products.registry import RegistryEntry, _invoke_on_main_thread
from SciQLop.user_api.virtual_products.report import debug_report
from SciQLop.user_api.virtual_products.validation import validate_with_data, Diagnostic


def handle_debug(args, func, func_name: str, entry: RegistryEntry, type_info,
                 start: float, stop: float,
                 cached_data=None, eval_error=None, eval_elapsed: float = 0.0,
                 inputs=None):
    """Print a text report, then open/reuse a scratch pad panel showing the same
    findings in an overlay."""
    result = None
    if eval_error is None:
        result = validate_with_data(cached_data, type_info.product_type, type_info.labels,
                                    eval_elapsed, start=start, stop=stop)
    print(debug_report(func_name, start, stop, inputs or {}, data=cached_data,
                       diagnostics=result.diagnostics if result is not None else (),
                       error=eval_error, elapsed=eval_elapsed))

    def _do_debug_ui():
        from SciQLop.components.plotting.ui.diagnostic_overlay import DiagnosticOverlay
        from SciQLop.components.plotting.ui.time_sync_panel import fetching_callback

        panel = entry.panel
        if panel is None or not _panel_is_alive(panel):
            panel = _create_debug_panel(func_name)
            entry.panel = panel

        overlay = getattr(panel, '_vp_overlay', None)
        if overlay is None:
            overlay = DiagnosticOverlay(panel)
            panel._vp_overlay = overlay

        from SciQLop.core import TimeRange
        callback = _plot_on_debug_panel(panel, args.path or func_name)
        panel.time_range = TimeRange(start, stop)

        if eval_error is not None:
            tb = "".join(traceback.format_exception(eval_error))
            overlay.show_diagnostics([Diagnostic("error", tb)])
            return

        if result.data is not None and not any(d.level == "error" for d in result.diagnostics):
            _auto_scale_plots(panel)
            if result.diagnostics:
                overlay.show_diagnostics(result.diagnostics)
            else:
                n_pts, shape, dtype = _extract_data_info(result.data)
                overlay.show_success(n_pts, shape, dtype, eval_elapsed)
        else:
            overlay.show_diagnostics(result.diagnostics)

        def _on_data_fetched(data, elapsed, start=None, stop=None):
            if data is None or callback is None or fetching_callback() is not callback:
                return
            vr = validate_with_data(data, type_info.product_type, type_info.labels,
                                    elapsed, start=start, stop=stop)
            if vr.diagnostics:
                overlay.show_diagnostics(vr.diagnostics)
            else:
                n_pts, shape, dtype = _extract_data_info(data)
                overlay.show_success(n_pts, shape, dtype, elapsed)

        entry.wrapper.after_call = _on_data_fetched

    _invoke_on_main_thread(_do_debug_ui)


def _iter_knob_states(panel):
    seen = set()
    for plot in panel.plots():
        candidates = list(plot.plottables() or [])
        candidates.extend(plot.children())
        for obj in candidates:
            state = getattr(obj, "_knob_state", None)
            if state is not None and id(state) not in seen:
                seen.add(id(state))
                yield state


def _snapshot_knob_values(panel):
    snapshot = {}
    for state in _iter_knob_states(panel):
        snapshot.update(state.values)
    return snapshot


def _restore_knob_values(panel, snapshot):
    if not snapshot:
        return
    for state in _iter_knob_states(panel):
        state.set_all(snapshot)


def _plot_on_debug_panel(panel, func_name: str):
    """Clear and re-plot the virtual product on the debug panel. Returns the callback its graph fetches with."""
    from SciQLop.components.plotting.ui.time_sync_panel import plot_product, _graph_from_result
    from SciQLopPlots import PlotType
    snapshot = _snapshot_knob_values(panel)
    panel.clear()
    path = func_name.split('/')
    plotted = plot_product(panel, path, plot_type=PlotType.TimeSeries)
    _restore_knob_values(panel, snapshot)
    return getattr(_graph_from_result(plotted), "_product_callback_keepalive", None)


def _auto_scale_plots(panel):
    for plot in panel.plots():
        plot.rescale_axes()


def _extract_data_info(data):
    """Extract (n_points, shape, dtype) from callback return data."""
    from speasy.products import SpeasyVariable
    from SciQLop.user_api.data_types import Colored
    if isinstance(data, Colored):
        data = data.data
    if isinstance(data, SpeasyVariable):
        values = data.values
        return len(values), values.shape, str(values.dtype)
    if isinstance(data, (tuple, list)) and len(data) >= 2:
        y = data[1]
        if hasattr(y, 'shape'):
            return len(y), y.shape, str(y.dtype)
    return 0, '?', '?'


def _panel_is_alive(panel) -> bool:
    try:
        panel.objectName()
        return True
    except RuntimeError:
        return False


def _find_existing_debug_dock(mw):
    """Find an existing VP Debug dock widget to stack below."""
    import PySide6QtAds as QtAds
    # Keys are the docks' creation names, which survive a user rename; titles don't.
    for name, doc in mw.dock_manager.dockWidgetsMap().items():
        if name.startswith("VP Debug:") and not doc.isClosed():
            return doc
    return None


def _create_debug_panel(func_name: str):
    from SciQLop.user_api.gui import get_main_window
    from SciQLop.core.unique_names import auto_name
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    import PySide6QtAds as QtAds

    panel_name = f"VP Debug: {func_name}"
    mw = get_main_window()

    panel = TimeSyncPanel(parent=None, name=auto_name(base="Panel", name=panel_name),
                          show_search_overlay=False)

    doc = QtAds.CDockWidget(panel.windowTitle())
    doc.setWidget(panel)
    doc.setMinimumSizeHintMode(QtAds.CDockWidget.MinimumSizeHintFromContent)
    doc.setFeature(QtAds.CDockWidget.DockWidgetDeleteOnClose, True)
    mw._track_panel_dock(panel, doc)

    existing_debug = _find_existing_debug_dock(mw)
    if existing_debug is not None:
        area = existing_debug.dockAreaWidget()
        mw.dock_manager.addDockWidget(QtAds.DockWidgetArea.BottomDockWidgetArea, doc, area)
        splitter = area.parentSplitter()
        if splitter and splitter.count() >= 2:
            equal = splitter.height() // splitter.count()
            splitter.setSizes([equal] * splitter.count())
    else:
        mw.dock_manager.addDockWidget(QtAds.DockWidgetArea.RightDockWidgetArea, doc)

    root = mw.dock_manager.rootSplitter()
    if root and root.count() >= 2:
        total = root.width()
        sizes = [int(total * 0.6)] + [int(total * 0.4 / (root.count() - 1))] * (root.count() - 1)
        root.setSizes(sizes)

    mw.panel_added.emit(panel)
    mw._notify_panels_list_changed()
    panel.destroyed.connect(mw._notify_panels_list_changed)

    return panel
