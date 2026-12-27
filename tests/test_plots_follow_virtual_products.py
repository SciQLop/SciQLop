"""An open plot follows its virtual product: a new version replaces the old one, a removed one says so."""
import numpy as np
import pytest

from SciQLop.user_api.virtual_products import (VirtualProductType, create_virtual_product,
                                               remove_virtual_product)
from .fixtures import *  # noqa: F401,F403

T0 = 1_700_000_000.0
PATH = "follow/vp"


def _constant(level, columns=1):
    def callback(start: float, stop: float):
        values = np.full((50, columns), float(level))
        return np.linspace(start, stop, 50), values[:, 0] if columns == 1 else values
    return callback


def _scalar(level, **kwargs):
    return create_virtual_product(PATH, _constant(level), VirtualProductType.Scalar,
                                  **{"labels": ["a"], **kwargs})


CELL = """
def follow_vp(start: float, stop: float{inputs}) -> Scalar["{label}"]:
    import numpy as np
    return np.linspace(start, stop, 50), np.full(50, float({value}))
"""


def _run_cell(value, inputs="", label="a"):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl
    _vp_magic_impl(f"--path {PATH}", CELL.format(value=value, inputs=inputs, label=label))


def _graph(panel):
    return panel._get_impl_or_raise().plots()[0].plottables()[0]


def _level(panel):
    values = _graph(panel).data()[1]
    return None if values is None or not len(values) else float(np.asarray(values).flat[0])


def _moved_to(panel, start):
    return lambda: float(_graph(panel).data()[0][0]) == pytest.approx(start)


def _move(panel, start):
    from SciQLop.user_api.plot import TimeRange
    panel.time_range = TimeRange(start, start + 100.0)


def _message(panel):
    return panel._get_impl_or_raise().plots()[0].overlay().text()


@pytest.fixture
def plotted(plot_panel, qtbot):
    from SciQLop.components.plotting.ui.virtual_product_updates import follow_virtual_product_updates
    follow_virtual_product_updates()

    def plot(define, level=1.0):
        define()
        _move(plot_panel, T0)
        plot_panel.plot_product(PATH.replace("/", "//"))
        qtbot.waitUntil(lambda: _level(plot_panel) == level, timeout=5000)
        return plot_panel
    yield plot
    from SciQLop.user_api.virtual_products import list_virtual_products
    if "follow//vp" in list_virtual_products():
        remove_virtual_product(PATH)


@pytest.mark.parametrize("first, second", [
    pytest.param(lambda: _scalar(1), lambda: _scalar(2), id="created again"),
    pytest.param(lambda: _scalar(1), lambda: _run_cell(2), id="cell after create"),
    pytest.param(lambda: _run_cell(1), lambda: _run_cell(2, inputs=", gain: float = 1.0"), id="cell with a new input"),
    pytest.param(lambda: _run_cell(1), lambda: _run_cell(2, label="b"), id="cell with a new label"),
])
def test_an_open_plot_takes_the_new_version(plotted, qtbot, first, second):
    panel = plotted(first)
    second()
    qtbot.waitUntil(lambda: _level(panel) == 2.0, timeout=5000)
    _move(panel, T0 + 5000)
    qtbot.waitUntil(_moved_to(panel, T0 + 5000), timeout=5000)
    assert _level(panel) == 2.0


def test_the_new_labels_are_shown(plotted, qtbot):
    panel = plotted(lambda: _scalar(1))
    _scalar(2, labels=["b"])
    qtbot.waitUntil(lambda: _level(panel) == 2.0, timeout=5000)
    assert list(_graph(panel).labels()) == ["b"]


def test_the_plot_gets_the_inputs_of_the_new_version_and_keeps_the_values(plotted, qtbot):
    panel = plotted(lambda: _run_cell("gain", inputs=", gain: float = 1.0"))
    _graph(panel)._knob_state.set_value("gain", 3.0)
    qtbot.waitUntil(lambda: _level(panel) == 3.0, timeout=5000)
    _run_cell("gain + shift", inputs=", gain: float = 1.0, shift: float = 10.0")
    qtbot.waitUntil(lambda: _level(panel) == 13.0, timeout=5000)
    graph = _graph(panel)
    graph._knob_state.set_value("shift", 20.0)
    qtbot.waitUntil(lambda: _level(panel) == 23.0, timeout=5000)
    assert [e.section_title() for e in graph.inspector_extensions()].count("Adjustable inputs") == 1


def test_an_input_added_to_a_product_without_any_reaches_the_plot(plotted, qtbot):
    panel = plotted(lambda: _run_cell(1))
    _run_cell("gain", inputs=", gain: float = 2.0")
    qtbot.waitUntil(lambda: _level(panel) == 2.0, timeout=5000)
    _graph(panel)._knob_state.set_value("gain", 7.0)
    qtbot.waitUntil(lambda: _level(panel) == 7.0, timeout=5000)


def test_the_graph_knows_the_function_it_shows(plotted, qtbot):
    from SciQLop.core.graph_context import context_of, provider_for, rich_of
    from SciQLop.components.plotting.backend.easy_provider import VIRTUAL_PRODUCTS
    panel = plotted(lambda: _scalar(1))
    _scalar(2)
    current = VIRTUAL_PRODUCTS.get("follow//vp")
    assert provider_for(context_of(_graph(panel))) is current
    assert rich_of(_graph(panel)).callback is current._callback


def test_a_version_of_another_type_asks_to_plot_it_again(plotted, qtbot):
    panel = plotted(lambda: _scalar(1))
    create_virtual_product(PATH, _constant(2, columns=3), VirtualProductType.Vector, labels=["x", "y", "z"])
    qtbot.waitUntil(lambda: "plot it again" in _message(panel), timeout=5000)
    _move(panel, T0 + 5000)
    qtbot.wait(300)
    assert "plot it again" in _message(panel)
    assert _level(panel) == 1.0


def test_a_removed_product_says_so_and_the_plot_keeps_its_data(plotted, qtbot, caplog):
    panel = plotted(lambda: _scalar(1))
    remove_virtual_product(PATH)
    qtbot.waitUntil(lambda: "removed" in _message(panel), timeout=5000)
    _move(panel, T0 + 5000)
    qtbot.wait(300)
    assert "removed" in _message(panel) and "C++" not in _message(panel)
    assert _level(panel) == 1.0
    assert "Traceback" not in caplog.text


def test_a_product_made_again_after_its_removal_comes_back(plotted, qtbot):
    panel = plotted(lambda: _scalar(1))
    remove_virtual_product(PATH)
    qtbot.waitUntil(lambda: "removed" in _message(panel), timeout=5000)
    _scalar(2)
    qtbot.waitUntil(lambda: _level(panel) == 2.0, timeout=5000)
    qtbot.waitUntil(lambda: _message(panel) == "", timeout=5000)


def test_a_version_that_is_no_longer_cachable_fetches_only_what_is_shown(plotted, qtbot):
    panel = plotted(lambda: _scalar(1, cachable=True))
    assert _graph(panel).prefetch_margin() > 0
    _scalar(2)
    qtbot.waitUntil(lambda: _level(panel) == 2.0, timeout=5000)
    assert _graph(panel).prefetch_margin() == 0
