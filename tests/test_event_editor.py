"""The editor of one catalog event, opened from its menu on a plot: label, start and stop, then its
attributes. Nothing is written until "Save event"; Cancel and Escape leave the event as it was."""
from datetime import datetime, timedelta, timezone

import pytest
from PySide6.QtCore import QDateTime, Qt, QTimeZone
from PySide6.QtWidgets import QWidget

from .fixtures import *  # noqa: F401,F403

BASE = datetime(2020, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def setup(qtbot, qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("SciQLop.components.settings.backend.entry.SCIQLOP_CONFIG_DIR", str(tmp_path))
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.catalogs.backend.provider import CatalogEvent

    class Provider(DummyProvider):
        read_only = False
        fail = False

        def capabilities(self, catalog=None):
            return set() if self.read_only else super().capabilities(catalog)

        def set_event_meta(self, catalog, event, key, value):
            if self.fail:
                raise PermissionError("the project is read-only for you")
            super().set_event_meta(catalog, event, key, value)

    provider = Provider(num_catalogs=1, events_per_catalog=0, name="EditorProv")
    catalog = provider.catalogs()[0]
    event = CatalogEvent(uuid="ev-1", start=BASE + timedelta(hours=10), stop=BASE + timedelta(hours=14),
                         meta={"label": "shock", "quality": 3})
    provider.add_event(catalog, event)
    host = QWidget()
    qtbot.addWidget(host)
    return provider, catalog, event, host


def _editor(qtbot, setup, editable=True):
    from SciQLop.components.catalogs.ui.event_editor import EventEditor
    provider, catalog, event, host = setup
    editor = EventEditor(catalog, event, parent=host, editable=editable)  # the host owns it: it deletes on close
    editor.show()
    qtbot.waitExposed(editor)
    return editor


def _meta(setup):
    provider, catalog, *_ = setup
    return dict(provider.events(catalog)[0].meta)


def _range(setup):
    provider, catalog, *_ = setup
    e = provider.events(catalog)[0]
    return e.start, e.stop


def _utc(dt):
    return QDateTime.fromMSecsSinceEpoch(int(dt.timestamp() * 1000), QTimeZone.UTC)


def _add(qtbot, editor, name, type_label="Text"):
    editor.new_name.setText(name)
    editor.new_type.setCurrentText(type_label)
    qtbot.mouseClick(editor.add_button, Qt.MouseButton.LeftButton)


def test_label_start_and_stop_are_at_the_top_then_the_attributes(qtbot, setup):
    editor = _editor(qtbot, setup)
    assert editor.label_edit.text() == "shock"
    assert editor.start_edit.dateTime() == _utc(BASE + timedelta(hours=10))
    assert editor.stop_edit.dateTime() == _utc(BASE + timedelta(hours=14))
    assert editor.attribute_names() == ["quality"]
    assert editor.value_editor("quality").get_value() == 3


def test_nothing_is_written_before_save_then_save_writes_through_the_provider(qtbot, setup):
    editor = _editor(qtbot, setup)
    editor.label_edit.setText("bow shock")
    editor.value_editor("quality").set_value(5)
    assert _meta(setup) == {"label": "shock", "quality": 3}
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert _meta(setup) == {"label": "bow shock", "quality": 5}
    assert not editor.isVisible()


def test_save_moves_the_event_like_the_table(qtbot, setup):
    editor = _editor(qtbot, setup)
    editor.start_edit.setDateTime(_utc(BASE + timedelta(hours=9)))
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert _range(setup) == (BASE + timedelta(hours=9), BASE + timedelta(hours=14))


def test_an_unchanged_save_writes_nothing(qtbot, setup, monkeypatch):
    provider = setup[0]
    calls = []
    monkeypatch.setattr(provider, "set_event_meta", lambda *a: calls.append(a))
    editor = _editor(qtbot, setup)
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert calls == [] and not editor.isVisible()


def test_an_attribute_is_added_with_its_type_and_saved(qtbot, setup):
    from SciQLop.core.knobs import IntKnob
    provider, catalog, *_ = setup
    editor = _editor(qtbot, setup)
    _add(qtbot, editor, "orbit", "Integer")
    assert editor.attribute_names() == ["quality", "orbit"]
    editor.value_editor("orbit").set_value(42)
    assert "orbit" not in _meta(setup)
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert _meta(setup)["orbit"] == 42
    assert isinstance(provider.attribute_spec(catalog, "orbit"), IntKnob)  # like the browser's Add attribute


@pytest.mark.parametrize("name, problem", [
    ("", "Give the attribute a name."),
    ("2nd", "Letters, digits and underscores only, starting with a letter."),
    ("author", "'author' is a built-in event field; choose another name."),
    ("quality", "This event already has an attribute named 'quality'."),
    ("label", "This event already has an attribute named 'label'."),
])
def test_a_bad_name_is_refused_at_the_field(qtbot, setup, name, problem):
    editor = _editor(qtbot, setup)
    _add(qtbot, editor, name)
    assert editor.name_error.isVisible() and editor.name_error.text() == problem
    assert editor.attribute_names() == ["quality"]
    editor.new_name.setText("fixed")
    assert not editor.name_error.isVisible()  # typing removes the error


def test_an_attribute_is_removed_on_save(qtbot, setup):
    editor = _editor(qtbot, setup)
    qtbot.mouseClick(editor.remove_button("quality"), Qt.MouseButton.LeftButton)
    assert editor.attribute_names() == []
    assert "quality" in _meta(setup)
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert _meta(setup) == {"label": "shock"}


def test_a_removed_name_can_be_added_again(qtbot, setup):
    editor = _editor(qtbot, setup)
    qtbot.mouseClick(editor.remove_button("quality"), Qt.MouseButton.LeftButton)
    _add(qtbot, editor, "quality", "Text")
    editor.value_editor("quality").set_value("good")
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert _meta(setup) == {"label": "shock", "quality": "good"}


def test_cancel_after_changes_asks_then_leaves_the_event_untouched(qtbot, setup, monkeypatch):
    asked = []
    editor = _editor(qtbot, setup)
    monkeypatch.setattr(editor, "_confirm_discard", lambda: asked.append(True) or True)
    editor.label_edit.setText("changed")
    editor.start_edit.setDateTime(_utc(BASE))
    _add(qtbot, editor, "orbit")
    qtbot.mouseClick(editor.remove_button("quality"), Qt.MouseButton.LeftButton)
    qtbot.mouseClick(editor.cancel_button, Qt.MouseButton.LeftButton)
    assert asked == [True] and not editor.isVisible()
    assert _meta(setup) == {"label": "shock", "quality": 3}
    assert _range(setup) == (BASE + timedelta(hours=10), BASE + timedelta(hours=14))


def test_keep_editing_keeps_the_editor_and_its_input(qtbot, setup, monkeypatch):
    editor = _editor(qtbot, setup)
    monkeypatch.setattr(editor, "_confirm_discard", lambda: False)
    editor.label_edit.setText("changed")
    qtbot.keyClick(editor, Qt.Key.Key_Escape)
    assert editor.isVisible() and editor.label_edit.text() == "changed"


def test_escape_without_changes_closes_without_asking(qtbot, setup, monkeypatch):
    editor = _editor(qtbot, setup)
    monkeypatch.setattr(editor, "_confirm_discard", lambda: pytest.fail("asked without changes"))
    qtbot.keyClick(editor, Qt.Key.Key_Escape)
    assert not editor.isVisible()


def test_stop_before_start_is_refused_at_the_field(qtbot, setup):
    editor = _editor(qtbot, setup)
    editor.stop_edit.setDateTime(_utc(BASE + timedelta(hours=8)))
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert editor.isVisible() and editor.range_error.isVisible()
    assert editor.range_error.text() == "Stop must be after start."
    assert _range(setup) == (BASE + timedelta(hours=10), BASE + timedelta(hours=14))


def test_a_failed_save_says_why_and_keeps_the_input(qtbot, setup):
    provider = setup[0]
    editor = _editor(qtbot, setup)
    provider.fail = True
    editor.label_edit.setText("bow shock")
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert editor.isVisible() and editor.save_error.isVisible()
    assert "the project is read-only for you" in editor.save_error.text()
    assert editor.label_edit.text() == "bow shock"


@pytest.mark.parametrize("why, make_read_only", [
    ("Switch the panel to Edit mode to change this event.", lambda p: None),
    ("This catalogue can't be edited.", lambda p: setattr(p, "read_only", True)),
])
def test_read_only_shows_why_and_offers_no_change(qtbot, setup, why, make_read_only):
    make_read_only(setup[0])
    editor = _editor(qtbot, setup, editable=setup[0].read_only)
    assert editor.note.isVisible() and editor.note.text() == why
    assert not editor.label_edit.isEnabled() and not editor.start_edit.isEnabled()
    assert not editor.value_editor("quality").isEnabled()
    assert not editor.add_button.isVisible() and not editor.new_name.isVisible()
    assert not editor.remove_button("quality").isVisible()
    assert not editor.save_button.isVisible() and editor.cancel_button.text() == "Close"


def test_an_event_with_no_label_gets_none_unless_one_is_typed(qtbot, setup):
    provider, catalog, event, _ = setup
    provider.remove_event_meta(catalog, event, "label")
    editor = _editor(qtbot, setup)
    editor.value_editor("quality").set_value(4)
    qtbot.mouseClick(editor.save_button, Qt.MouseButton.LeftButton)
    assert _meta(setup) == {"quality": 4}


def test_no_attributes_says_so(qtbot, setup):
    provider, catalog, event, _ = setup
    provider.remove_event_meta(catalog, event, "quality")
    editor = _editor(qtbot, setup)
    assert editor.attribute_names() == [] and editor.empty_note.isVisible()
