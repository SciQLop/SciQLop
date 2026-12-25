""""Chat settings…" in the chat's ⋯ menu opens the settings on the chat's own section."""
import pytest

from .fixtures import *  # noqa: F401, F403
from tests.fixtures import destroy_main_window  # noqa: F401


@pytest.fixture
def settings_panel(main_window, qtbot):
    from SciQLop.components.settings.backend import SciQLopConfigEntry
    assert not SciQLopConfigEntry().show_advanced_settings
    main_window.show()
    panel = main_window.settings_panel
    dock_widget = main_window.dock_manager.findDockWidget(panel.windowTitle())
    yield panel
    panel._left_panel.filter.clear()
    dock_widget.toggleView(False)


@pytest.fixture
def chat(main_window, qtbot):
    from SciQLop.components.agents.chat_dock import AgentChatDock
    dock = AgentChatDock(main_window=None)
    qtbot.addWidget(dock)
    dock._main_window = main_window
    return dock


def _click_chat_settings(chat):
    [entry] = [a for a in chat._header.menu_button.menu().actions() if a.text() == "Chat settings…"]
    entry.trigger()


def _rows(panel):
    from SciQLop.components.settings.ui.setting_panel import SettingRow
    area = panel._category_view._stack.currentWidget().viewport()
    return {row.field_name for row in panel.findChildren(SettingRow)
            if row.isVisible() and area.rect().intersects(row.rect().translated(row.mapTo(area, row.rect().topLeft())))}


def test_the_entry_shows_the_settings_of_the_chat(chat, settings_panel, qtbot):
    _click_chat_settings(chat)
    qtbot.waitUntil(lambda: settings_panel.isVisible() and {"recent_sessions", "token"} <= _rows(settings_panel),
                    timeout=3000)


def test_it_shows_them_whatever_the_panel_showed_before(chat, settings_panel, main_window, qtbot):
    main_window.reveal(settings_panel)
    settings_panel._left_panel.filter.setText("plot")
    _click_chat_settings(chat)
    qtbot.waitUntil(lambda: "recent_sessions" in _rows(settings_panel), timeout=3000)
    assert settings_panel._left_panel.categories_list.currentIndex().data() == "application"
