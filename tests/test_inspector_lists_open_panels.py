"""Properties lists the panels SciQLop has open. Every plot panel adds itself to the list when it is made: one that
a plugin keeps in a window of its own showed there as "Panel", which nobody could find."""
import pytest
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .fixtures import *  # noqa: F401,F403


@pytest.fixture
def rows(main_window):
    from SciQLopPlots import PlotsModel, PlotsTreeView
    from PySide6.QtCore import QModelIndex
    tree = main_window.properties_panel.findChild(PlotsTreeView)

    def shown():
        model = tree.model()
        return [PlotsModel.object(model.index(row, 0)) for row in range(model.rowCount())
                if not tree.isRowHidden(row, QModelIndex())]
    return shown


@pytest.fixture
def embedded(qtbot):
    from SciQLopPlots import SciQLopMultiPlotPanel
    window = QWidget()
    qtbot.addWidget(window)
    panel = SciQLopMultiPlotPanel(synchronize_x=True, synchronize_time=False)
    QVBoxLayout(window).addWidget(panel)
    yield panel
    window.close()  # and keeps the window until here


@pytest.fixture
def opened(main_window, qtbot):
    panel = main_window.new_native_plot_panel()
    name = panel.objectName()
    yield panel
    if main_window.plot_panel(name) is not None:
        main_window.remove_panel(name)


def test_a_panel_inside_a_plugin_s_window_is_not_listed(qtbot, rows, embedded, opened):
    qtbot.waitUntil(lambda: opened in rows(), timeout=2000)
    assert embedded not in rows()
    qtbot.wait(50)
    assert embedded not in rows()


def test_a_panel_stays_listed_when_others_come_and_go(qtbot, main_window, rows, opened, embedded):
    other = main_window.new_native_plot_panel()
    qtbot.waitUntil(lambda: opened in rows() and other in rows(), timeout=2000)
    main_window.remove_panel(other.objectName())
    qtbot.wait(50)
    assert opened in rows() and embedded not in rows()


def test_the_debug_panel_of_a_virtual_product_is_listed(qtbot, main_window, rows):
    from SciQLop.user_api.virtual_products.debug import _create_debug_panel
    panel = _create_debug_panel("listed_in_properties")
    name = panel.objectName()
    try:
        qtbot.waitUntil(lambda: panel in rows(), timeout=2000)
    finally:
        main_window.remove_panel(name)
