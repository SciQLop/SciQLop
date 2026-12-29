"""Reducing data with more than one axis besides time, from SciQLop's UI. A particle distribution dropped on a plot
is not drawn: an editor opens first, one row per axis, and its choices become the product's speasy ``reduce`` list.
Keeping one axis gives a spectrogram, keeping none a line. Right-click › Reduce opens it again."""
import json

import numpy as np
import pytest

from .fixtures import *  # noqa: F401,F403
from .test_template_reduce import ENERGY, _Provider, distribution

AXES_NAMES = ["energy", "phi", "theta"]


def _axes():
    from SciQLop.components.plotting.backend.axes_reduction import axes_of
    return axes_of(distribution(0.0, 100.0))


# ---- choices and the operations they make ----

def test_the_axes_besides_time_with_their_ranges():
    energy, phi, theta = _axes()
    assert [energy.name, phi.name, theta.name] == AXES_NAMES
    assert (energy.lo, energy.hi, energy.size) == (ENERGY[0], ENERGY[-1], len(ENERGY))
    assert (phi.lo, phi.hi, phi.size) == (0.0, 3.0, 4)


def test_choices_make_operations_from_the_last_axis_to_the_first():
    from SciQLop.components.plotting.backend.axes_reduction import AxisChoice, kept, operations
    choices = [AxisChoice("keep", range=(10.0, 100.0)), AxisChoice("value", value=2.0), AxisChoice("mean")]
    assert operations(_axes(), choices) == [
        {"op": "mean", "axis": "theta"},
        {"op": "sel", "axis": "phi", "value": 2.0, "method": "nearest"},
        {"op": "sel", "axis": "energy", "value": [10.0, 100.0]}]
    assert kept(choices) == 1


def test_an_unnamed_or_repeated_axis_is_named_by_its_dimension():
    from SciQLop.components.plotting.backend.axes_reduction import AxisChoice, AxisInfo, operations
    axes = [AxisInfo("a", "", 0, 1, 2), AxisInfo("a", "", 0, 1, 2), AxisInfo("", "", 0, 1, 2)]
    ops = operations(axes, [AxisChoice("sum"), AxisChoice("integrate"), AxisChoice("mean")])
    assert ops == [{"op": "mean", "axis": 3}, {"op": "integrate", "axis": 2}, {"op": "sum", "axis": 1}]


def test_the_editor_reads_back_the_choices_it_made_and_nothing_else():
    from SciQLop.components.plotting.backend.axes_reduction import AxisChoice, choices_from, operations
    choices = [AxisChoice("integrate", range=(10.0, 100.0)), AxisChoice("value", value=1.0), AxisChoice("keep")]
    assert choices_from(_axes(), operations(_axes(), choices)) == choices
    assert choices_from(_axes(), [{"op": "isel", "axis": "phi", "index": 1}]) is None
    assert choices_from(_axes(), [{"op": "mean", "axis": "theta", "weights": [1, 2, 1]}]) is None
    assert choices_from(_axes(), [{"op": "mean", "axis": "nope"}]) is None


# ---- the fetch says the data needs reducing ----

def _provider(variable):
    provider = _Provider.make(variable)
    provider._name, provider._owns_fetched_variables = "test", False
    return provider


def test_a_distribution_without_reduce_is_not_drawn_and_names_its_axes(qapp):
    from SciQLop.components.plotting.backend.axes_reduction import NeedsReduction
    from SciQLop.components.plotting.backend.data_provider import DataProvider
    with pytest.raises(NeedsReduction) as raised:
        DataProvider._get_data(_provider(distribution(0.0, 100.0)), "dist", 0.0, 100.0)
    assert [a.name for a in raised.value.axes] == AXES_NAMES
    assert "energy, phi, theta" in str(raised.value)


def test_a_reduction_that_leaves_two_axes_is_not_drawn_either(qapp):
    from SciQLop.components.plotting.backend.axes_reduction import NeedsReduction
    from SciQLop.components.plotting.backend.data_provider import DataProvider
    with pytest.raises(NeedsReduction) as raised:
        DataProvider._get_data(_provider(distribution(0.0, 100.0)), "dist", 0.0, 100.0,
                               reduce=[{"op": "mean", "axis": "phi"}])
    assert [a.name for a in raised.value.axes] == AXES_NAMES  # the source's axes: the editor starts over from them


def test_reduced_to_nothing_it_is_a_line_even_for_a_spectrogram_product(qapp):
    from SciQLop.components.plotting.backend.data_provider import DataProvider
    ops = [{"op": "mean", "axis": a} for a in reversed(AXES_NAMES)]
    time, values = DataProvider._get_data(_provider(distribution(0.0, 100.0)), "dist", 0.0, 100.0, reduce=ops)
    assert values.shape in ((len(time),), (len(time), 1)) and np.allclose(values, np.mean(np.arange(len(ENERGY))))


def test_reduced_to_one_axis_it_is_a_spectrogram_even_for_a_line_product(qapp):
    from SciQLop.components.plotting.backend.data_provider import DataProvider
    from SciQLopPlots import GraphType
    provider = _provider(distribution(0.0, 100.0))
    provider.graph_type = lambda node: GraphType.MultiLines
    time, energy, values = DataProvider._get_data(provider, "dist", 0.0, 100.0,
                                                  reduce=[{"op": "mean", "axis": "theta"},
                                                          {"op": "mean", "axis": "phi"}])
    assert list(energy) == list(ENERGY) and values.shape == (len(time), len(ENERGY))


def test_the_source_axes_are_told_on_every_fetch(qapp):
    from SciQLop.components.plotting.backend.data_provider import DataProvider
    told = []
    DataProvider._get_data(_provider(distribution(0.0, 100.0)), "dist", 0.0, 100.0, on_source_axes=told.append,
                           reduce=[{"op": "mean", "axis": "theta"}, {"op": "mean", "axis": "phi"}])
    assert [[a.name for a in axes] for axes in told] == [AXES_NAMES]


def test_the_callback_asks_for_a_reduction_once_and_logs_no_error(qtbot):
    from SciQLop.components.plotting.ui import time_sync_panel
    from SciQLop.components.plotting.ui.time_sync_panel import _specgram_callback
    callback = _specgram_callback(_provider(distribution(0.0, 100.0)), "dist")
    asked, logged = [], []
    callback.reduction_request.attach(asked.append)
    time_sync_panel.log.push_log.connect(logged.append)
    try:
        for _ in range(3):
            assert len(callback(0.0, 100.0)[0]) == 0
    finally:
        time_sync_panel.log.push_log.disconnect(logged.append)
    qtbot.waitUntil(lambda: len(asked) == 1)
    assert [a.name for a in asked[0]] == AXES_NAMES and [a.name for a in callback.source_axes] == AXES_NAMES
    assert "Reduce" in callback.last_error and not [line for line in logged if "Traceback" in line]


# ---- the editor ----

def _editor(choices=None, applied=None):
    from SciQLop.components.plotting.ui.reduce_editor import ReduceEditor
    return ReduceEditor(_axes(), choices, lambda ops, spectrogram: applied.append((ops, spectrogram))
                        if applied is not None else None)


def test_the_editor_starts_with_energy_kept_and_the_angles_averaged(qtbot):
    applied = []
    editor = _editor(applied=applied)
    qtbot.addWidget(editor)
    assert editor.status.text() == "Gives a spectrogram over energy." and editor.apply_button.isEnabled()
    editor.apply_button.click()
    assert applied == [([{"op": "mean", "axis": "theta"}, {"op": "mean", "axis": "phi"}], True)]


def test_two_kept_axes_or_a_bad_number_cannot_be_applied(qtbot):
    editor = _editor()
    qtbot.addWidget(editor)
    energy, phi, theta = editor.rows
    phi.mode.setCurrentIndex(phi.mode.findData("keep"))
    assert editor.status.text() == "Keep at most one axis." and not editor.apply_button.isEnabled()
    phi.mode.setCurrentIndex(phi.mode.findData("value"))
    assert phi.value.isVisibleTo(editor) and not phi.range.isVisibleTo(editor)
    phi.value.setText("abc")
    assert "phi" in editor.status.text() and not editor.apply_button.isEnabled()
    phi.value.setText("2")
    energy.mode.setCurrentIndex(energy.mode.findData("integrate"))
    energy.lo.setText("100")
    assert editor.status.text() == "Gives a line."
    assert editor.choices()[0].range == (100.0, ENERGY[-1])


# ---- dropped on a plot ----

def _reduce_windows():
    import shiboken6
    from PySide6.QtWidgets import QApplication
    from SciQLop.components.plotting.ui.reduce_editor import ReduceEditor
    return [w.window() for w in QApplication.allWidgets()
            if isinstance(w, ReduceEditor) and shiboken6.isValid(w) and w.window().isVisible()]


def _editor_in(window):
    from SciQLop.components.plotting.ui.reduce_editor import ReduceEditor
    return window.findChild(ReduceEditor)


def _apply(window):
    _editor_in(window).apply_button.click()


def _product_graphs(panel):
    from SciQLop.components.plotting.panel_introspection import plot_graphs
    return [g for plot in panel.plots() for g in plot_graphs(plot) if g.property("sqp_product_path")]


@pytest.fixture
def dropped_distribution(qtbot, main_window):
    from SciQLop.components.plotting.ui.time_sync_panel import plot_product
    from SciQLop.core import TimeRange
    from SciQLop.user_api.virtual_products import VirtualProductType, create_virtual_product
    create_virtual_product("reduce_editor/dist", lambda start, stop: distribution(start, stop),
                           VirtualProductType.Spectrogram, labels=["dist"])
    panel = main_window.new_plot_panel()
    panel.time_range = TimeRange(1744416000.0, 1744419600.0)
    plot_product(panel, ["reduce_editor", "dist"])
    qtbot.waitUntil(lambda: len(_reduce_windows()) == 1, timeout=5000)
    yield panel
    for window in _reduce_windows():
        window.close()
    panel.close()


def test_a_dropped_distribution_opens_the_editor_and_apply_draws_a_spectrogram(qtbot, dropped_distribution):
    [window] = _reduce_windows()
    _apply(window)
    qtbot.waitUntil(lambda: [("ColorMap" in type(g).__name__, bool(g.property("sqp_reduce")))
                             for g in _product_graphs(dropped_distribution)] == [(True, True)], timeout=5000)
    [graph] = _product_graphs(dropped_distribution)
    assert json.loads(graph.property("sqp_reduce")) == [{"op": "mean", "axis": "theta"}, {"op": "mean", "axis": "phi"}]
    qtbot.waitUntil(lambda: not _reduce_windows(), timeout=5000)


def test_reduce_from_the_right_click_menu_turns_it_into_a_line(qtbot, dropped_distribution):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QMenu
    from SciQLop.components.plotting.ui.property_menus import add_property_menus
    from SciQLop.components.plotting.ui.reduce_editor import reducible_graphs
    _apply(_reduce_windows()[0])
    qtbot.waitUntil(lambda: [bool(g.property("sqp_reduce")) for g in _product_graphs(dropped_distribution)] == [True],
                    timeout=5000)
    [plot] = dropped_distribution.plots()
    qtbot.waitUntil(lambda: bool(reducible_graphs(plot)), timeout=5000)
    menu = QMenu()
    add_property_menus(menu, plot, plot, QPoint(0, 0))
    [reduce_menu] = [a.menu() for a in menu.actions() if a.text() == "Reduce"]
    [entry] = reduce_menu.actions()
    entry.trigger()
    [window] = _reduce_windows()
    energy = _editor_in(window).rows[0]
    energy.mode.setCurrentIndex(energy.mode.findData("integrate"))
    _apply(window)
    qtbot.waitUntil(lambda: ["ColorMap" in type(g).__name__ for g in _product_graphs(dropped_distribution)] == [False],
                    timeout=5000)
    [graph] = _product_graphs(dropped_distribution)
    assert json.loads(graph.property("sqp_reduce"))[-1] == {"op": "integrate", "axis": "energy"}



def _reduce_to(plot, mode):
    from SciQLop.components.plotting.ui.reduce_editor import open_reduce_editor, reducible_graphs
    [(graph, axes)] = reducible_graphs(plot)
    window = open_reduce_editor(plot, graph, axes)
    [energy] = _editor_in(window).rows
    energy.mode.setCurrentIndex(energy.mode.findData(mode))
    _apply(window)


def test_a_summed_spectrogram_leaves_no_energy_axis_behind(qtbot, main_window):
    from SciQLop.components.plotting.backend.data_provider import reduced
    from SciQLop.components.plotting.ui.reduce_editor import reducible_graphs
    from SciQLop.components.plotting.ui.time_sync_panel import plot_product
    from SciQLop.core import TimeRange
    from SciQLop.user_api.virtual_products import VirtualProductType, create_virtual_product
    angles = [{"op": "mean", "axis": "theta"}, {"op": "mean", "axis": "phi"}]
    create_virtual_product("reduce_editor/spectrogram",
                           lambda start, stop: reduced(distribution(start, stop), angles, "spectrogram"),
                           VirtualProductType.Spectrogram, labels=["flux"])
    panel = main_window.new_plot_panel()
    panel.time_range = TimeRange(1744416000.0, 1744419600.0)
    plot_product(panel, ["reduce_editor", "spectrogram"])
    [plot] = panel.plots()
    for mode, spectrogram in (("sum", False), ("keep", True), ("mean", False)):
        qtbot.waitUntil(lambda: bool(reducible_graphs(plot)), timeout=5000)
        _reduce_to(plot, mode)
        qtbot.waitUntil(lambda: ["ColorMap" in type(g).__name__ for g in _product_graphs(panel)] == [spectrogram],
                        timeout=5000)
        assert (plot.y_axis().visible(), plot.y2_axis().visible()) == (not spectrogram, spectrogram)
    panel.close()


def test_the_curve_s_context_says_how_it_is_reduced(qtbot, dropped_distribution):
    from SciQLop.core.graph_context import context_of
    _apply(_reduce_windows()[0])
    qtbot.waitUntil(lambda: [bool(g.property("sqp_reduce")) for g in _product_graphs(dropped_distribution)] == [True],
                    timeout=5000)
    [graph] = _product_graphs(dropped_distribution)
    assert context_of(graph).reduce == [{"op": "mean", "axis": "theta"}, {"op": "mean", "axis": "phi"}]
