"""The Menu key, or Shift+F10, opens the menu of the catalog event selected on a plot, at its span:
the keyboard way to the menu a right-click on the span opens."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from .fixtures import *  # noqa: F401,F403
from .test_catalog_span_clicks import (short_event_scene, _plots, _canvas, _drawn_span_center,  # noqa: F401
                                       _window_press_release)

KEYS = {"Menu": (Qt.Key.Key_Menu, Qt.KeyboardModifier.NoModifier),
        "Shift+F10": (Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)}


@pytest.fixture
def opened_menus(monkeypatch, short_event_scene):
    """Each panel menu that would open: its entries and where. Built for real; exec() would block."""
    panel = short_event_scene[0]
    menus = []

    def build_only(self, global_pos, source=None, hit=None):
        menu = self._build_context_menu(source, global_pos, hit)
        menus.append(([a.text() for a in menu.actions() if not a.isSeparator()], global_pos))
    monkeypatch.setattr(type(panel), "_show_context_menu", build_only)
    return menus


@pytest.fixture
def plot_and_span(qtbot, short_event_scene):
    """The line plot's canvas, focused in an active window, and the span's centre found on screen."""
    panel, _, catalog, _ = short_event_scene
    canvas = _canvas(_plots(panel)[0])
    center = _drawn_span_center(qtbot, panel, catalog, canvas)  # before selecting: it redraws the spans
    panel.window().activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is panel.window(), timeout=2000)
    canvas.setFocus()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is canvas, timeout=1000)
    return canvas, center


def _select_by_click(qtbot, canvas, center, opened_menus):
    """A left-click selects the span and opens its menu; only the key's menu counts below."""
    _window_press_release(qtbot, canvas, center, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: len(opened_menus) == 1, timeout=1000)
    opened_menus.clear()


def _press(qtbot, canvas, key_name):
    key, modifiers = KEYS[key_name]
    QTest.keyClick(canvas.window().windowHandle(), key, modifiers)
    qtbot.wait(100)


@pytest.mark.parametrize("key_name", list(KEYS))
def test_the_key_opens_the_selected_events_menu_at_its_span(qtbot, short_event_scene, plot_and_span,
                                                            opened_menus, key_name):
    from PySide6.QtGui import QCursor
    canvas, center = plot_and_span
    _select_by_click(qtbot, canvas, center, opened_menus)
    QCursor.setPos(canvas.mapToGlobal(QPoint(-50, -50)))  # the mouse is elsewhere: the menu goes to the span
    qtbot.wait(100)
    _press(qtbot, canvas, key_name)
    assert len(opened_menus) == 1
    texts, pos = opened_menus[0]
    assert texts[0] == "Event: shock" and "Show attributes…" in texts
    at = canvas.mapFromGlobal(pos)
    assert abs(at.y() - canvas.height() // 2) <= 2
    assert abs(at.x() - center.x()) <= 2


def test_the_menu_opens_at_the_mouse_when_it_is_over_the_event(qtbot, short_event_scene, plot_and_span,
                                                               opened_menus):
    from PySide6.QtGui import QCursor
    canvas, center = plot_and_span
    _select_by_click(qtbot, canvas, center, opened_menus)
    QCursor.setPos(canvas.mapToGlobal(center + QPoint(3, 10)))
    qtbot.waitUntil(lambda: canvas.mapFromGlobal(QCursor.pos()) == center + QPoint(3, 10), timeout=1000)
    qtbot.wait(100)
    _press(qtbot, canvas, "Menu")
    assert len(opened_menus) == 1 and canvas.mapFromGlobal(opened_menus[0][1]) == center + QPoint(3, 10)


@pytest.mark.parametrize("key_name", list(KEYS))
def test_the_key_does_nothing_without_a_selected_event(qtbot, short_event_scene, plot_and_span,
                                                       opened_menus, key_name):
    canvas, _ = plot_and_span
    _press(qtbot, canvas, key_name)
    assert opened_menus == []


def test_the_key_does_nothing_once_the_event_is_deselected(qtbot, short_event_scene, plot_and_span, opened_menus):
    canvas, center = plot_and_span
    _select_by_click(qtbot, canvas, center, opened_menus)
    _window_press_release(qtbot, canvas, center - QPoint(200, 0), Qt.MouseButton.LeftButton)
    _press(qtbot, canvas, "Menu")
    assert opened_menus == []
