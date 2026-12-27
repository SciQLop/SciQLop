"""The right-click menu of a projection plot. Each pane is a plot of its own inside the projection:
the panel knows the projection only, and only the panes have axes."""
import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.fixtures import *  # noqa: F401,F403 — qapp/main_window/plot_panel fixtures
from tests.test_plotting._menu_test_helpers import submenu, submenu_titles, leaf_labels, find_action


@pytest.fixture
def orbit(plot_panel, qtbot):
    """(panel, projection) of a panel with a line plot, then a projection."""
    from SciQLop.user_api.plot import PlotType
    t = np.linspace(1.6e9, 1.6e9 + 86400, 100)
    plot_panel.plot_data(t, np.sin(t))
    plot_panel.plot_data(t, np.random.rand(100, 3), plot_type=PlotType.Projection, name="orbit",
                         labels=["X", "Y", "Z"])
    panel = plot_panel._get_impl_or_raise()
    projection = panel.plots()[1]
    qtbot.waitUntil(lambda: projection.isVisible() and projection.subplot(0).width() > 0, timeout=5000)
    return panel, projection


def _menu(panel, widget):
    return panel._build_context_menu(widget, widget.mapToGlobal(QPoint(50, 50)))


def test_a_right_click_on_each_pane_opens_the_menu(orbit, qtbot, monkeypatch):
    panel, projection = orbit
    built = []
    build = panel._build_context_menu
    monkeypatch.setattr(panel, "_show_context_menu", lambda pos, source=None, hit=None: built.append(build(source, pos)))
    for i in range(projection.subplot_count()):
        pane = projection.subplot(i)
        at = pane.mapTo(pane.window(), QPoint(pane.width() // 2, pane.height() // 2))
        QTest.mouseClick(pane.window().windowHandle(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, at)
        qtbot.waitUntil(lambda: len(built) == i + 1, timeout=2000)
        assert "Properties" in submenu_titles(built[i])


def test_properties_edit_the_projection_and_the_axes_and_curves_of_the_pane(orbit):
    panel, projection = orbit
    properties = submenu(_menu(panel, projection.subplot(1)), "Properties")
    assert leaf_labels(properties) == ["This plot", "X axis", "Y axis", "orbit"]


def test_the_properties_window_edits_the_pane_that_was_clicked(orbit):
    from PySide6.QtWidgets import QApplication
    from SciQLop.components.plotting.ui.property_menus import EditorWindow
    panel, projection = orbit
    pane = projection.subplot(1)
    for label, target in (("This plot", projection), ("X axis", pane.x_axis())):
        find_action(submenu(_menu(panel, pane), "Properties"), label).trigger()
        window = next(w for w in QApplication.topLevelWidgets() if isinstance(w, EditorWindow) and w.isVisible())
        assert window.target is target or window.target == target
        window.close()


def test_menu_entries_are_told_the_projection_s_place_in_the_panel(orbit):
    panel, projection = orbit
    assert panel._menu_context(projection.subplot(2)) == {"panel": panel.objectName(), "plot": "1"}


def test_the_menu_of_a_scene_opens(plot_panel):
    plot_panel.plot_scene("Earth environment")
    panel = plot_panel._get_impl_or_raise()
    properties = submenu(_menu(panel, panel.plots()[0].subplot(0)), "Properties")
    assert leaf_labels(properties)[:4] == ["This plot", "X axis", "Y axis", "Earth"]


def test_the_menu_key_finds_a_selected_event_while_a_projection_has_the_focus(orbit, monkeypatch):
    """The event is on the line plot: a projection has no time axis to place the menu on."""
    panel, projection = orbit
    monkeypatch.setattr("SciQLop.components.plotting.ui.time_sync_panel.QApplication.focusWidget",
                        staticmethod(lambda: projection.subplot(0)))
    hit, asked = (object(), object()), []
    monkeypatch.setattr(panel._catalog_manager, "selected_event", lambda: hit)
    monkeypatch.setattr(panel, "_event_menu_position", lambda plot, _hit: asked.append(plot))
    monkeypatch.setattr(panel, "_show_context_menu", lambda *_: None)
    panel._show_selected_event_menu()
    assert asked == [panel.plots()[0]]
