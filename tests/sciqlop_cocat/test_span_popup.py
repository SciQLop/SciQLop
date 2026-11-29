"""SciQLop's 'Edit attributes…' editor (the plot panel's span menu) on cocat-rs catalogues."""
import cocat_rs
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from SciQLop.components.catalogs import CatalogEvent
from .conftest import HOUR, T0
from .test_provider_rooms import FakeSession, make_provider, opened, run  # noqa: F401

event_editor = pytest.importorskip("SciQLop.components.catalogs.ui.event_editor")

PROJECTS = [cocat_rs.ProjectInfo("a", "Mine", "owner", personal=True),
            cocat_rs.ProjectInfo("b", "Team", "viewer")]


@pytest.fixture
def provider(make_provider):
    p = make_provider(FakeSession(rooms=PROJECTS))
    run(p.connect())
    return p


@pytest.fixture
def host(qtbot):
    widget = QWidget()
    qtbot.addWidget(widget)
    return widget


def editor_for(host, catalog, event):
    editor = event_editor.EventEditor(catalog, event, parent=host)  # deletes itself on close: the host owns it
    editor.show()
    return editor


def an_event(p, project):
    catalog = p.create_catalog("shocks", [project])
    p.add_event(catalog, CatalogEvent(uuid="e1", start=T0, stop=T0 + HOUR, meta={"label": "shock", "tags": ["s"]}))
    return catalog, p.events(catalog)[0]


def save(qtbot, editor):
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)


def test_an_edit_in_the_editor_is_stored_in_the_project(qtbot, provider, opened, host):
    catalog, event = an_event(provider, "a")
    editor = editor_for(host, catalog, event)
    editor.label_edit.setText("bow shock")
    save(qtbot, editor)
    assert opened["a"].event("e1").attributes["label"] == "bow shock"


def test_an_added_attribute_is_stored_in_the_project(qtbot, provider, opened, host):
    catalog, event = an_event(provider, "a")
    editor = editor_for(host, catalog, event)
    editor.new_name.setText("spacecraft")
    qtbot.mouseClick(editor.add_button, Qt.MouseButton.LeftButton)
    editor.value_editor("spacecraft").set_value("MMS1")
    save(qtbot, editor)
    assert opened["a"].event("e1").attributes["spacecraft"] == "MMS1"


def test_a_removed_attribute_and_cleared_tags_are_stored_in_the_project(qtbot, provider, opened, host):
    catalog, event = an_event(provider, "a")
    provider.set_event_meta(catalog, event, "region", "magnetosheath")
    editor = editor_for(host, catalog, event)
    for name in ("region", "tags"):
        qtbot.mouseClick(editor.remove_button(name), Qt.MouseButton.LeftButton)
    save(qtbot, editor)
    stored = opened["a"].event("e1")
    assert "region" not in stored.attributes and not stored.tags
    assert set(provider.events(catalog)[0].meta) == {"label"}


def test_the_editor_is_read_only_in_a_viewer_project(qtbot, provider, opened, host):
    catalog, event = an_event(provider, "a")
    opened["a"].role = "viewer"  # as when an owner demotes the person
    provider.room_status_changed("a", "synced")
    editor = editor_for(host, catalog, event)
    assert not editor.label_edit.isEnabled() and not editor.save_button.isVisible()
    assert editor.note.text() == "This catalogue can't be edited."


def test_the_editor_is_read_only_for_a_smart_catalogue(qtbot, provider, opened, host):
    an_event(provider, "a")
    smart = opened["a"].create_catalogue(name="all", author="me")
    smart.rule = {"filter": {"all": True}, "where": {"contains": ["tags", "s"]}}
    provider._rewrap_room("a")
    catalog = next(c for c in provider.catalogs() if c.uuid == smart.uuid)
    from .conftest import loaded
    [event] = loaded(provider, catalog, qtbot)
    editor = editor_for(host, catalog, event)
    assert not editor.label_edit.isEnabled() and not editor.add_button.isVisible()


def test_a_new_start_in_the_editor_is_stored_in_the_project(qtbot, provider, opened, host):
    from PySide6.QtCore import QDateTime, QTimeZone
    catalog, event = an_event(provider, "a")
    editor = editor_for(host, catalog, event)
    later = T0 + HOUR / 2
    editor.start_edit.setDateTime(QDateTime.fromMSecsSinceEpoch(int(later.timestamp() * 1000), QTimeZone.UTC))
    save(qtbot, editor)
    provider.flush_ranges()  # the plugin batches range edits for 100 ms
    assert opened["a"].event("e1").range[0] == later
