"""The editor of one catalog event, opened from its menu on a plot: label, start and stop, then its
attributes as name/value rows, one more added or one removed. Nothing is written until "Save event";
then it writes through the provider like the catalog browser's event table. Cancel and Escape leave
the event as it was, and ask first when something was changed."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from PySide6.QtCore import QDateTime, Qt, QTimeZone
from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from SciQLop.components.settings.ui.settings_delegates import SettingDelegate, StrDelegate
from SciQLop.components.theming.icons import get_icon
from SciQLop.core.knobs import DatetimeKnob, KnobSpec, StringListKnob
from SciQLop.core.ui import Metrics, fit_combo_to_content
from SciQLop.core.ui.tooltips import rich_tooltip

from ..backend.provider import Capability
from .add_attribute_dialog import _TYPE_OPTIONS, _name_problem, spec_for
from .event_table_delegate import (
    _DELEGATE_FOR_TYPE, _editor_from_spec, _infer_column_type, _iso_from_qdatetime, _qdatetime_from_iso,
    _utc_datetime_edit,
)

_ERROR_COLOR = "#c0392b"  # the settings fields' invalid border, readable on both themes
_LABEL = "label"


def _utc(when: datetime) -> QDateTime:
    return QDateTime.fromMSecsSinceEpoch(round(when.timestamp() * 1000), QTimeZone.UTC)


def _from_utc(qdt: QDateTime) -> datetime:
    return datetime.fromtimestamp(qdt.toMSecsSinceEpoch() / 1000, tz=timezone.utc)


class _IsoDatetimeEditor(SettingDelegate):
    """A DatetimeKnob attribute: an ISO 8601 string, edited as a UTC date and time."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._edit = _utc_datetime_edit(self)
        layout.addWidget(self._edit)

    def get_value(self) -> str:
        return _iso_from_qdatetime(self._edit.dateTime())

    def set_value(self, value: Any) -> None:
        self._edit.setDateTime(_qdatetime_from_iso(value) or QDateTime.currentDateTimeUtc())


def _empty_value(spec: KnobSpec | None, value_type: type) -> Any:
    default = getattr(spec, "default", None)
    if default is not None:
        return list(default) if isinstance(spec, StringListKnob) else default
    return {bool: False, int: 0, float: 0.0, list: []}.get(value_type, "")


def _value_editor(spec: KnobSpec | None, value: Any, parent: QWidget) -> SettingDelegate:
    """The event table's editor for this attribute (its spec first, else the value's type)."""
    value_type = _infer_column_type([value])
    if isinstance(spec, DatetimeKnob):
        editor = _IsoDatetimeEditor(parent)
    else:
        editor = (_editor_from_spec(spec, parent) if spec is not None else None) \
            or _DELEGATE_FOR_TYPE.get(value_type, StrDelegate)(parent)
    editor.set_value(_empty_value(spec, value_type) if value is None or value == "" else value)
    return editor


@dataclass
class _Row:
    name: str
    editor: SettingDelegate
    widgets: list[QWidget]
    remove: QToolButton
    baseline: Any  # the editor's own value once filled: an untouched row is never written
    spec: KnobSpec | None = None  # only for an added attribute, declared on the catalogue on save
    removed: bool = False

    @property
    def is_new(self) -> bool:
        return self.spec is not None

    @property
    def changed(self) -> bool:
        return self.is_new or self.editor.get_value() != self.baseline


@dataclass
class _Changes:
    range: tuple[datetime, datetime] | None = None
    removed: list[str] = field(default_factory=list)
    specs: dict[str, KnobSpec] = field(default_factory=dict)
    values: dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.range or self.removed or self.specs or self.values)


class EventEditor(QDialog):
    """Opened from a panel not in Edit mode (editable=False), or on a catalogue the provider
    can't edit, it only shows, and says why: the same rule as dragging or deleting the event there."""

    def __init__(self, catalog, event, parent=None, editable: bool = True):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._catalog, self._event = catalog, event
        self._provider = catalog.provider
        self._rows: list[_Row] = []
        can_edit = Capability.EDIT_EVENTS in self._provider.capabilities(catalog)
        self._editable = editable and can_edit
        self.setWindowTitle(f"{catalog.name}: {event.meta.get(_LABEL) or 'event'}")
        layout = QVBoxLayout(self)
        layout.setSpacing(Metrics.spacing(0.75))
        self.note = _muted_label(_read_only_reason(editable, can_edit), self)
        self.note.setVisible(not self._editable)
        layout.addWidget(self.note)
        self._grid = QGridLayout()  # one grid: the fixed fields' and the attributes' values line up
        self._grid.setColumnStretch(1, 1)
        layout.addLayout(self._grid)
        self._add_fixed_fields()
        self._grid.addWidget(_section_title("Attributes", self), self._grid.rowCount(), 0, 1, 3)
        self.empty_note = _muted_label("No attributes yet.", self)
        self._grid.addWidget(self.empty_note, self._grid.rowCount(), 0, 1, 3)
        for name, value in event.meta.items():
            if name != _LABEL:
                self._add_row(name, value, self._provider.attribute_spec(catalog, name))
        layout.addLayout(self._build_add_row())
        self.save_error = _error_label(self)
        layout.addWidget(self.save_error)
        layout.addWidget(self._build_buttons())
        self._set_editable(self._editable)
        self._refresh_empty_note()
        self.setMinimumWidth(Metrics.em(26))

    def _add_fixed_fields(self) -> None:
        self.label_edit = QLineEdit(str(self._event.meta.get(_LABEL, "")), self)
        self.label_edit.setPlaceholderText("No label")
        self.start_edit = _utc_datetime_edit(self)
        self.start_edit.setDateTime(_utc(self._event.start))
        self.stop_edit = _utc_datetime_edit(self)
        self.stop_edit.setDateTime(_utc(self._event.stop))
        self._baseline = (self.label_edit.text(), self.start_edit.dateTime(), self.stop_edit.dateTime())
        self.range_error = _error_label(self)
        for edit in (self.start_edit, self.stop_edit):
            edit.dateTimeChanged.connect(lambda *_: self.range_error.setVisible(False))
        for title, widget in (("Label", self.label_edit), ("Start (UTC)", self.start_edit),
                              ("Stop (UTC)", self.stop_edit)):
            line = self._grid.rowCount()
            self._grid.addWidget(QLabel(title, self), line, 0)
            self._grid.addWidget(widget, line, 1, 1, 2)
        self._grid.addWidget(self.range_error, self._grid.rowCount(), 1, 1, 2)

    def _build_add_row(self) -> QVBoxLayout:
        box = QVBoxLayout()
        row = QHBoxLayout()
        self.new_name = QLineEdit(self)
        self.new_name.setPlaceholderText("New attribute name")
        self.new_name.textChanged.connect(lambda *_: self.name_error.setVisible(False))
        self.new_name.returnPressed.connect(self._on_add_clicked)
        self.new_type = QComboBox(self)
        for label, _ in _TYPE_OPTIONS:
            self.new_type.addItem(label)
        fit_combo_to_content(self.new_type)
        self.new_type.setToolTip(rich_tooltip("Type", "The kind of value the new attribute holds."))
        self.add_button = QPushButton(get_icon("add"), "Add attribute", self)
        self.add_button.setAutoDefault(False)
        self.add_button.clicked.connect(self._on_add_clicked)
        for widget in (self.new_name, self.new_type, self.add_button):
            row.addWidget(widget)
        row.setStretch(0, 1)
        self.name_error = _error_label(self)
        box.addLayout(row)
        box.addWidget(self.name_error)
        return box

    def _build_buttons(self) -> QDialogButtonBox:
        buttons = QDialogButtonBox(self)
        self.save_button = buttons.addButton("Save event", QDialogButtonBox.ButtonRole.AcceptRole)
        self.save_button.setDefault(True)
        self.cancel_button = buttons.addButton("Cancel" if self._editable else "Close",
                                               QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        return buttons

    def _set_editable(self, editable: bool) -> None:
        for widget in (self.label_edit, self.start_edit, self.stop_edit, *(r.editor for r in self._rows)):
            widget.setEnabled(editable)
        for widget in (self.new_name, self.new_type, self.add_button, self.save_button,
                       *(r.remove for r in self._rows)):
            widget.setVisible(editable)

    def attribute_names(self) -> list[str]:
        return [r.name for r in self._rows if not r.removed]

    def value_editor(self, name: str) -> SettingDelegate:
        return self._shown_row(name).editor

    def remove_button(self, name: str) -> QToolButton:
        return self._shown_row(name).remove

    def _shown_row(self, name: str) -> _Row:
        return next(r for r in reversed(self._rows) if r.name == name and not r.removed)

    def _add_row(self, name: str, value: Any, spec: KnobSpec | None, new_spec: KnobSpec | None = None) -> None:
        line = self._grid.rowCount()
        title = QLabel(name, self)
        editor = _value_editor(spec, value, self)
        remove = QToolButton(self)
        remove.setIcon(get_icon("delete"))
        remove.setAutoRaise(True)
        remove.setToolTip(rich_tooltip(f"Remove {name}", "Removed from this event when you save it."))
        remove.setAccessibleName(f"Remove {name}")
        row = _Row(name, editor, [title, editor, remove], remove, editor.get_value(), new_spec)
        remove.clicked.connect(lambda *_: self._remove_row(row))
        for column, widget in enumerate(row.widgets):
            self._grid.addWidget(widget, line, column)
        self._rows.append(row)
        self._refresh_empty_note()

    def _remove_row(self, row: _Row) -> None:
        row.removed = True
        for widget in row.widgets:
            widget.hide()
        self._refresh_empty_note()

    def _refresh_empty_note(self) -> None:
        self.empty_note.setVisible(not self.attribute_names())

    def _on_add_clicked(self) -> None:
        name = self.new_name.text().strip()
        problem = self._new_name_problem(name)
        if problem:
            self.name_error.setText(problem)
            self.name_error.setVisible(True)
            self.new_name.setFocus()
            return
        spec = spec_for(name, _TYPE_OPTIONS[self.new_type.currentIndex()][1])
        self._add_row(name, None, spec, new_spec=spec)
        self.new_name.clear()
        self._shown_row(name).editor.setFocus()

    def _new_name_problem(self, name: str) -> str:
        if not name:
            return "Give the attribute a name."
        if problem := _name_problem(name):
            return problem
        if name == _LABEL or name in self.attribute_names():
            return f"This event already has an attribute named '{name}'."
        return ""

    def _changes(self) -> _Changes:
        label, start, stop = self._baseline
        changes = _Changes()
        if (self.start_edit.dateTime(), self.stop_edit.dateTime()) != (start, stop):
            changes.range = (_from_utc(self.start_edit.dateTime()), _from_utc(self.stop_edit.dateTime()))
        if self.label_edit.text() != label:
            if self.label_edit.text():
                changes.values[_LABEL] = self.label_edit.text()
            else:
                changes.removed.append(_LABEL)
        shown = [r for r in self._rows if not r.removed]
        changes.values.update({r.name: r.editor.get_value() for r in shown if r.changed})
        changes.specs = {r.name: r.spec for r in shown if r.is_new}
        kept = {r.name for r in shown}
        changes.removed += [r.name for r in self._rows if r.removed and not r.is_new and r.name not in kept]
        return changes

    def _save(self) -> None:
        if self.stop_edit.dateTime() < self.start_edit.dateTime():
            self.range_error.setText("Stop must be after start.")
            self.range_error.setVisible(True)
            self.stop_edit.setFocus()
            return
        try:
            self._apply(self._changes())
        except Exception as e:  # the provider's own words: a read-only project, a lost connection
            self.save_error.setText(f"Could not save the event: {e}")
            self.save_error.setVisible(True)
            return
        self.accept()

    def _apply(self, changes: _Changes) -> None:
        """simplify: one write per change, like the table; a failure half-way leaves the earlier ones."""
        if changes.range is not None:
            self._event.start, self._event.stop = changes.range
        for name in changes.removed:
            self._provider.remove_event_meta(self._catalog, self._event, name)
        for name, spec in changes.specs.items():
            self._provider.set_attribute_spec(self._catalog, name, spec)
        for name, value in changes.values.items():
            self._provider.set_event_meta(self._catalog, self._event, name, value)

    def reject(self) -> None:
        """Escape, Cancel and the window's close button: ask before dropping changes."""
        if self._editable and self._changes() and not self._confirm_discard():
            return
        super().reject()

    def _confirm_discard(self) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, "Discard changes?",
                          "Discard your changes to this event?", parent=self)
        discard = box.addButton("Discard changes", QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton("Keep editing", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.exec()
        return box.clickedButton() is discard


def _read_only_reason(editable: bool, can_edit: bool) -> str:
    if not can_edit:
        return "This catalogue can't be edited."
    return "" if editable else "Switch the panel to Edit mode to change this event."


def _muted_label(text: str, parent) -> QLabel:
    label = QLabel(text, parent)
    label.setWordWrap(True)
    label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    return label


def _error_label(parent) -> QLabel:
    label = QLabel(parent)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {_ERROR_COLOR};")
    label.setVisible(False)
    return label


def _section_title(text: str, parent) -> QLabel:
    label = QLabel(text, parent)
    font = QFont(label.font())
    font.setBold(True)
    label.setFont(font)
    return label
