"""Real mouse clicks on a catalog event's span, sent through the window like a user's: a right-click
opens that event's menu, a left-click only selects it, and a click never moves the event by accident.
Where the span is comes from the screen (a framebuffer diff with the spans hidden), not from SciQLop
or SciQLopPlots geometry, so a wrong hit-test frame can't hide behind a matching wrong position."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from .fixtures import *  # noqa: F401,F403

BASE = datetime(2020, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def short_event_scene(qtbot, qapp, tmp_path, monkeypatch):
    """A line plot over a spectrogram, one day shown, one 10-minute event: a span ~20 px wide."""
    monkeypatch.setattr("SciQLop.components.settings.backend.entry.SCIQLOP_CONFIG_DIR", str(tmp_path))
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.catalogs.backend.provider import CatalogEvent
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel, plot_static_data
    from SciQLop.core import TimeRange
    provider = DummyProvider(num_catalogs=1, events_per_catalog=0, name="SpanClickProv")
    catalog = provider.catalogs()[0]
    event = CatalogEvent(uuid="ev-short", start=BASE + timedelta(hours=18),
                         stop=BASE + timedelta(hours=18, minutes=10), meta={"label": "shock"})
    provider.add_event(catalog, event)
    day = TimeRange(BASE.timestamp(), (BASE + timedelta(days=1)).timestamp())
    panel = TimeSyncPanel("span-click-panel", time_range=day)
    qtbot.addWidget(panel)
    panel.resize(1200, 600)
    panel.show()
    qtbot.waitExposed(panel)
    t = np.linspace(day.start(), day.stop(), 200)
    plot_static_data(panel, t, 1e4 * np.sin(t))
    plot_static_data(panel, t, np.arange(32, dtype=float), np.random.default_rng(0).random((200, 32)))
    panel.catalog_manager.add_catalog(catalog)
    qtbot.wait(300)
    return panel, provider, catalog, event


def _plots(panel):
    from SciQLopPlots import SciQLopPlot
    return panel.findChildren(SciQLopPlot)


def _canvas(plot):
    from PySide6.QtWidgets import QWidget
    canvases = [w for w in plot.findChildren(QWidget) if w.testAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)]
    return max(canvases, key=lambda w: w.width())


def _drawn_span_center(qtbot, panel, catalog, canvas) -> QPoint:
    overlay = panel.catalog_manager.overlay(catalog.uuid)

    def frame(with_spans):
        overlay.spans_visible = with_spans
        canvas.update()
        qtbot.wait(150)
        return canvas.grabFramebuffer()

    def compare():
        """The columns that change with the spans; none while the plot itself still changes (a curve is
        drawn in the background, late on a busy machine)."""
        shown, hidden, shown_again = frame(True), frame(False), frame(True)
        y = shown.height() // 2
        changed = [x for x in range(shown.width()) if shown.pixel(x, y) != hidden.pixel(x, y)]
        return shown, y, changed if shown == shown_again else []

    found = []
    qtbot.waitUntil(lambda: found.append(compare()) or bool(found[-1][2]), timeout=20000)
    shown, y, columns = found[-1]
    ratio = shown.devicePixelRatio()
    return QPoint(round((min(columns) + max(columns)) / 2 / ratio), round(y / ratio))


def _window_press_release(qtbot, canvas, local: QPoint, button, drag_px: int = 0):
    window = canvas.window().windowHandle()
    at = canvas.mapTo(canvas.window(), local)
    QTest.mouseMove(window, at + QPoint(-6, 0))
    qtbot.wait(40)
    QTest.mouseMove(window, at)
    qtbot.wait(40)
    QTest.mousePress(window, button, Qt.KeyboardModifier.NoModifier, at)
    qtbot.wait(20)
    if drag_px:
        QTest.mouseMove(window, at + QPoint(drag_px, 0))
        qtbot.wait(20)
    QTest.mouseRelease(window, button, Qt.KeyboardModifier.NoModifier, at + QPoint(drag_px, 0))
    qtbot.wait(150)


@pytest.fixture
def shown_menus(monkeypatch, short_event_scene):
    """What a right-click would show: the menu is built for real, its exec() is skipped."""
    panel = short_event_scene[0]
    menus = []

    def build_only(self, global_pos, source=None, hit=None):
        menu = self._build_context_menu(source, global_pos, hit)
        menus.append([a.text() for a in menu.actions() if not a.isSeparator()])
    monkeypatch.setattr(type(panel), "_show_context_menu", build_only)
    return menus


@pytest.mark.parametrize("plot_index", [0, 1], ids=["line plot", "spectrogram"])
def test_a_right_click_on_a_short_event_opens_its_menu(qtbot, short_event_scene, shown_menus, plot_index):
    panel, _, catalog, _ = short_event_scene
    canvas = _canvas(_plots(panel)[plot_index])
    _window_press_release(qtbot, canvas, _drawn_span_center(qtbot, panel, catalog, canvas),
                          Qt.MouseButton.RightButton)
    assert shown_menus and shown_menus[-1][0] == "Event: shock"


@pytest.mark.parametrize("plot_index", [0, 1], ids=["line plot", "spectrogram"])
@pytest.mark.parametrize("mode", ["VIEW", "EDIT"])
def test_a_left_click_on_a_short_event_selects_it_and_opens_no_menu(qtbot, short_event_scene, shown_menus,
                                                                     plot_index, mode):
    from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
    panel, _, catalog, event = short_event_scene
    panel.catalog_manager.mode = getattr(InteractionMode, mode)
    canvas = _canvas(_plots(panel)[plot_index])
    before = _range(event)
    _window_press_release(qtbot, canvas, _drawn_span_center(qtbot, panel, catalog, canvas),
                          Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: (panel.catalog_manager.selected_event() or (None, None))[1] is event, timeout=1000)
    qtbot.wait(150)
    assert shown_menus == []
    assert _range(event) == before


def test_a_left_click_beside_an_event_opens_no_menu(qtbot, short_event_scene, shown_menus):
    panel, _, catalog, _ = short_event_scene
    canvas = _canvas(_plots(panel)[0])
    beside = _drawn_span_center(qtbot, panel, catalog, canvas) - QPoint(40, 0)
    _window_press_release(qtbot, canvas, beside, Qt.MouseButton.LeftButton)
    qtbot.wait(150)
    assert shown_menus == []


def test_a_drag_in_edit_mode_opens_no_menu(qtbot, short_event_scene, shown_menus):
    from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
    panel, _, catalog, _ = short_event_scene
    panel.catalog_manager.mode = InteractionMode.EDIT
    canvas = _canvas(_plots(panel)[0])
    _window_press_release(qtbot, canvas, _drawn_span_center(qtbot, panel, catalog, canvas),
                          Qt.MouseButton.LeftButton, drag_px=40)
    qtbot.wait(150)
    assert shown_menus == []


def test_a_right_click_beside_a_short_event_has_no_event_section(qtbot, short_event_scene, shown_menus):
    panel, _, catalog, _ = short_event_scene
    canvas = _canvas(_plots(panel)[0])
    beside = _drawn_span_center(qtbot, panel, catalog, canvas) - QPoint(40, 0)
    _window_press_release(qtbot, canvas, beside, Qt.MouseButton.RightButton)
    assert shown_menus and not shown_menus[-1][0].startswith("Event:")


def _range(event):
    return event.start, event.stop


@pytest.mark.parametrize("mode", ["VIEW", "JUMP"])
@pytest.mark.parametrize("drag_px", [0, 2, 40])
def test_a_span_never_moves_outside_edit_mode(qtbot, short_event_scene, shown_menus, mode, drag_px):
    from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
    panel, _, catalog, event = short_event_scene
    panel.catalog_manager.mode = getattr(InteractionMode, mode)
    canvas = _canvas(_plots(panel)[0])
    before = _range(event)
    _window_press_release(qtbot, canvas, _drawn_span_center(qtbot, panel, catalog, canvas),
                          Qt.MouseButton.LeftButton, drag_px)
    qtbot.wait(150)
    assert _range(event) == before


def test_a_click_in_edit_mode_leaves_the_event_exactly_where_it_was(qtbot, short_event_scene, shown_menus):
    from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
    panel, _, catalog, event = short_event_scene
    panel.catalog_manager.mode = InteractionMode.EDIT
    canvas = _canvas(_plots(panel)[0])
    before = _range(event)
    _window_press_release(qtbot, canvas, _drawn_span_center(qtbot, panel, catalog, canvas), Qt.MouseButton.LeftButton)
    qtbot.wait(150)
    assert _range(event) == before


def test_a_click_that_jitters_two_pixels_in_edit_mode_does_not_move_the_event(qtbot, short_event_scene, shown_menus):
    from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
    panel, _, catalog, event = short_event_scene
    panel.catalog_manager.mode = InteractionMode.EDIT
    canvas = _canvas(_plots(panel)[0])
    before = _range(event)
    _window_press_release(qtbot, canvas, _drawn_span_center(qtbot, panel, catalog, canvas),
                          Qt.MouseButton.LeftButton, drag_px=2)
    qtbot.wait(150)
    assert _range(event) == before


def test_a_real_drag_in_edit_mode_still_changes_the_event(qtbot, short_event_scene, shown_menus):
    from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
    panel, _, catalog, event = short_event_scene
    panel.catalog_manager.mode = InteractionMode.EDIT
    canvas = _canvas(_plots(panel)[0])
    before = _range(event)
    _window_press_release(qtbot, canvas, _drawn_span_center(qtbot, panel, catalog, canvas),
                          Qt.MouseButton.LeftButton, drag_px=40)
    qtbot.waitUntil(lambda: _range(event) != before, timeout=1000)  # moved, or resized: the span is narrow


def _close_the_menu_when_it_opens(qtbot):
    """A real menu opens and blocks in exec(); this closes it, like Escape or a click elsewhere."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    seen = []

    def close_popup():
        popup = QApplication.activePopupWidget()
        if popup is not None:
            seen.append(popup)
            popup.close()
    timer = QTimer()
    timer.timeout.connect(close_popup)
    timer.start(50)
    return seen, timer


def test_hovering_after_the_event_menu_closes_leaves_the_event_where_it_was(qtbot, short_event_scene):
    from SciQLop.components.catalogs.backend.panel_manager import InteractionMode
    panel, _, catalog, event = short_event_scene
    panel.catalog_manager.mode = InteractionMode.EDIT
    canvas = _canvas(_plots(panel)[0])
    center = _drawn_span_center(qtbot, panel, catalog, canvas)
    before = _range(event)
    seen, timer = _close_the_menu_when_it_opens(qtbot)
    _window_press_release(qtbot, canvas, center, Qt.MouseButton.RightButton)
    qtbot.waitUntil(lambda: bool(seen), timeout=2000)
    timer.stop()
    window = canvas.window().windowHandle()
    for dx in range(-60, 61, 6):
        QTest.mouseMove(window, canvas.mapTo(canvas.window(), center + QPoint(dx, 0)))
        qtbot.wait(10)
    qtbot.wait(150)
    assert _range(event) == before
