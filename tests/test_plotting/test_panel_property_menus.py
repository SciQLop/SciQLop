"""Right-click 'Properties' and 'Inputs' submenus: they open the inspector's own editors
for the plot, an axis, a curve component or a curve's inputs, in a small window at the mouse."""
import numpy as np
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from tests.test_plotting._menu_test_helpers import submenu, submenu_titles, leaf_labels, find_action


def _panel_with_plot(qtbot, read_only=False):
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel, plot_static_data
    panel = TimeSyncPanel("property-menus", show_search_overlay=False, read_only=read_only)
    qtbot.addWidget(panel)
    plot, graph = plot_static_data(panel, np.array([0.0, 1.0, 2.0]),
                                   np.array([[0.0, 1.0, 0.0], [1.0, 2.0, 3.0]]).T, labels=["Bx", "By"])
    graph.set_name("B")
    return panel, plot, graph


def _with_knobs(graph):
    from SciQLop.user_api.knobs import IntKnob
    from SciQLop.components.plotting.backend.graph_knobs import GraphKnobState
    graph._knob_state = GraphKnobState([IntKnob(name="fft", default=256, min=64, max=4096)])
    return graph._knob_state


def _open_popups():
    from SciQLop.components.plotting.ui.property_menus import EditorWindow
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, EditorWindow) and w.isVisible()]


def _close_popups():
    for p in _open_popups():
        p.close()


@pytest.fixture(autouse=True)
def _no_popup_left():
    yield
    _close_popups()


def _properties(panel, plot):
    return submenu(panel._build_context_menu(source=plot, global_pos=QPoint(10, 10)), "Properties")


def test_properties_lists_the_plot_its_visible_axes_then_one_submenu_per_curve(qtbot):
    panel, plot, _graph = _panel_with_plot(qtbot)
    sub = _properties(panel, plot)
    assert leaf_labels(sub) == ["This plot", "X axis", "Y axis"]
    assert submenu_titles(sub) == ["B"]
    assert leaf_labels(submenu(sub, "B")) == ["Bx", "By"]


def test_a_curve_of_one_component_is_one_entry_named_after_the_curve(qtbot):
    from SciQLop.components.plotting.ui.time_sync_panel import plot_static_data
    panel, plot, _graph = _panel_with_plot(qtbot)
    plot_static_data(plot, np.array([0.0, 1.0]), np.array([1.0, 2.0]), name="plain")
    sub = _properties(panel, plot)
    assert leaf_labels(sub) == ["This plot", "X axis", "Y axis", "plain"]
    assert submenu_titles(sub) == ["B"]


def test_no_properties_without_a_plot_under_the_mouse(qtbot):
    panel, _plot, _graph = _panel_with_plot(qtbot)
    assert "Properties" not in submenu_titles(panel._build_context_menu())


def test_read_only_panels_have_no_editors(qtbot):
    panel, plot, graph = _panel_with_plot(qtbot, read_only=True)
    _with_knobs(graph)
    titles = submenu_titles(panel._build_context_menu(source=plot, global_pos=QPoint(10, 10)))
    assert "Properties" not in titles and "Inputs" not in titles


@pytest.mark.parametrize("path", [("This plot",), ("Y axis",), ("B", "By")])
def test_a_properties_entry_opens_the_inspector_editor(qtbot, path):
    from SciQLopPlots import PropertyDelegateBase
    panel, plot, _graph = _panel_with_plot(qtbot)
    assert _open_editor(qtbot, panel, plot, *path).findChildren(PropertyDelegateBase)


def test_a_component_s_editor_names_its_curve(qtbot):
    panel, plot, _graph = _panel_with_plot(qtbot)
    assert _open_editor(qtbot, panel, plot, "B", "By").windowTitle() == "B › By"


def test_the_y_axis_editor_edits_this_plots_y_axis(qtbot):
    import shiboken6
    panel, plot, _graph = _panel_with_plot(qtbot)
    sub = submenu(panel._build_context_menu(source=plot, global_pos=QPoint(10, 10)), "Properties")
    find_action(sub, "Y axis").trigger()
    qtbot.waitUntil(lambda: len(_open_popups()) == 1)
    assert shiboken6.getCppPointer(_open_popups()[0].target)[0] == shiboken6.getCppPointer(plot.y_axis())[0]


def test_inputs_lists_only_curves_with_inputs(qtbot):
    from SciQLop.components.plotting.ui.time_sync_panel import plot_static_data
    panel, plot, graph = _panel_with_plot(qtbot)
    plot_static_data(plot, np.array([0.0, 1.0]), np.array([1.0, 2.0]), name="plain")
    _with_knobs(graph)
    sub = submenu(panel._build_context_menu(source=plot, global_pos=QPoint(10, 10)), "Inputs")
    assert leaf_labels(sub) == ["B"]


def test_no_inputs_when_no_curve_has_any(qtbot):
    panel, plot, _graph = _panel_with_plot(qtbot)
    assert "Inputs" not in submenu_titles(panel._build_context_menu(source=plot, global_pos=QPoint(10, 10)))


def test_an_input_typed_just_before_closing_is_kept(qtbot):
    from SciQLop.components.plotting.ui.knob_inspector.section import KnobsSection
    panel, plot, graph = _panel_with_plot(qtbot)
    state = _with_knobs(graph)
    sub = submenu(panel._build_context_menu(source=plot, global_pos=QPoint(10, 10)), "Inputs")
    find_action(sub, "B").trigger()
    qtbot.waitUntil(lambda: len(_open_popups()) == 1)
    popup = _open_popups()[0]
    widget = popup.findChild(KnobsSection).widget_for("fft")
    widget.set_value(1024)
    widget.value_changed.emit(1024)
    popup.close()
    assert state.values == {"fft": 1024}


def test_hiding_the_inputs_box_commits_what_was_typed(qtbot):
    from SciQLop.components.plotting.backend.graph_knobs import GraphKnobState
    from SciQLop.components.plotting.ui.knob_inspector.section import KnobsSection
    from SciQLop.user_api.knobs import IntKnob
    state = GraphKnobState([IntKnob(name="fft", default=256, min=64, max=4096)])
    section = KnobsSection(state, debounce_ms=10_000)
    qtbot.addWidget(section)
    section.show()
    section.widget_for("fft").value_changed.emit(512)
    section.hide()
    assert state.values == {"fft": 512}


def _open_editor(qtbot, panel, plot, *path):
    sub = _properties(panel, plot)
    for title in path[:-1]:
        sub = submenu(sub, title)
    find_action(sub, path[-1]).trigger()
    qtbot.waitUntil(lambda: len(_open_popups()) == 1)
    return _open_popups()[0]


@pytest.fixture
def qt_dialogs(qapp):
    """Qt's own dialogs instead of the system's: a macOS one can stay out of a test's reach."""
    from PySide6.QtCore import Qt
    qapp.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True)
    yield
    qapp.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, False)


def test_the_colour_dialog_does_not_close_the_editor(qtbot, qt_dialogs):
    import shiboken6
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QColorDialog, QPushButton
    panel, plot, _graph = _panel_with_plot(qtbot)
    window = _open_editor(qtbot, panel, plot, "B", "By")
    seen = {}

    def answer_the_dialog():
        dialogs = [w for w in QApplication.topLevelWidgets() if isinstance(w, QColorDialog) and w.isVisible()]
        if dialogs:
            seen["editor alive while the dialog is open"] = shiboken6.isValid(window) and window.isVisible()
        for d in dialogs:
            d.reject()

    looking = QTimer()  # again and again: a slow machine opens the dialog late, and it blocks until answered
    looking.timeout.connect(answer_the_dialog)
    looking.start(100)
    colour_button = next(b for b in window.findChildren(QPushButton) if b.isVisible())
    colour_button.click()
    looking.stop()
    assert seen == {"editor alive while the dialog is open": True}


def test_escape_closes_the_editor(qtbot):
    from PySide6.QtCore import Qt
    panel, plot, _graph = _panel_with_plot(qtbot)
    window = _open_editor(qtbot, panel, plot, "Y axis")
    qtbot.keyClick(window, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not _open_popups())


def test_the_editor_closes_when_its_curve_is_removed(qtbot):
    panel, plot, graph = _panel_with_plot(qtbot)
    _open_editor(qtbot, panel, plot, "B", "By")
    graph.deleteLater()
    qtbot.waitUntil(lambda: not _open_popups())
