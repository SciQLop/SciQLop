"""The one window where the person settles the catalogues found on both sides when catalogues are
brought into a project: a summary of both versions, three choices each, and the name of the one that
comes in when both are kept. It only collects the decisions; merging.bring_into applies them."""
from __future__ import annotations

from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QGridLayout, QGroupBox, QLabel,
                               QLineEdit, QRadioButton, QScrollArea, QVBoxLayout, QWidget)

from .merging import DEFAULT, Choice, Conflict, Decision, Kind, Version, name_problems

WHY = {Kind.SAME_UUID: "The same catalogue is in both, changed on one side or both.",
       Kind.SAME_NAME: "{there} has another catalogue of this name in this folder."}
OPTIONS = {
    Kind.SAME_UUID: {Choice.TARGET: "Keep the version in {there}: the one from {here} is not brought",
                     Choice.SOURCE: "Keep the version from {here}: it replaces the one in {there}",
                     Choice.BOTH: "Keep both: the one from {here} comes in under this name:"},
    Kind.SAME_NAME: {Choice.TARGET: "Keep only the one in {there}: the one from {here} is not brought",
                     Choice.SOURCE: "Keep only the one from {here}: the one in {there} goes to its trash",
                     Choice.BOTH: "Keep both: the one from {here} comes in under this name:"},
}
ROWS = (("Events", lambda v: str(v.events)),
        ("Only on this side", lambda v: str(v.only_here)),
        ("On both, but different", lambda v: str(v.differing)),
        ("Last change", lambda v: _when(v)))


def _when(version: Version) -> str:
    if version.changed is None:
        return "unknown"
    text = f"{version.changed.astimezone():%Y-%m-%d %H:%M}"
    return text if version.changed_exact else f"{text} (newest item)"


class ConflictsDialog(QDialog):
    def __init__(self, conflicts: list[Conflict], here: str, there: str, label: str, parent: QWidget | None):
        super().__init__(parent)
        self.setWindowTitle("Catalogues in both places")
        self._conflicts = conflicts
        self._groups: dict[str, QButtonGroup] = {}
        self._names: dict[str, QLineEdit] = {}
        self._problems: dict[str, QLabel] = {}
        layout = QVBoxLayout(self)
        intro = QLabel(f"Some catalogues from {here} are also in {there}. Choose what to keep for each. "
                       f"Nothing is written until you press Bring in; Cancel brings nothing in.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addWidget(self._scrolled([self._row(c, here, there, label) for c in conflicts]))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self._bring = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._bring.setText("Bring in")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._check()

    def decisions(self) -> dict[str, Decision]:
        names = self._typed_names()
        return {key: Decision(self._choice(key), names.get(key)) for key in self._groups}

    def _choice(self, key: str) -> Choice:
        return Choice(self._groups[key].checkedButton().property("choice"))

    def _typed_names(self) -> dict[str, str]:
        """The names typed for the catalogues kept both ways."""
        return {key: edit.text().strip() for key, edit in self._names.items() if self._choice(key) is Choice.BOTH}

    def _check(self) -> None:
        problems = name_problems(self._conflicts, self._typed_names())
        for key, label in self._problems.items():
            label.setText(problems.get(key, ""))
            label.setVisible(key in problems)
            self._names[key].setEnabled(self._choice(key) is Choice.BOTH)
        self._bring.setEnabled(not problems)

    @staticmethod
    def _scrolled(rows: list[QWidget]) -> QScrollArea:
        inside = QWidget()
        column = QVBoxLayout(inside)
        for row in rows:
            column.addWidget(row)
        column.addStretch()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inside)
        return area

    def _row(self, conflict: Conflict, here: str, there: str, label: str) -> QGroupBox:
        name = conflict.source.name
        folder = "/".join(conflict.folder)
        box = QGroupBox(f"{folder}/{name}" if folder else name)
        layout = QVBoxLayout(box)
        layout.addWidget(QLabel(WHY[conflict.kind].format(there=there)))
        layout.addLayout(self._summary(conflict, here, there))
        group = QButtonGroup(box)
        for choice, text in OPTIONS[conflict.kind].items():
            button = QRadioButton(text.format(here=here, there=there))
            button.setProperty("choice", choice.value)
            button.setChecked(choice is DEFAULT[conflict.kind])
            group.addButton(button)
            layout.addWidget(button)
        group.buttonToggled.connect(self._check)
        self._groups[conflict.key] = group
        layout.addWidget(self._name_edit(conflict, label))
        layout.addWidget(self._problem_label(conflict))
        return box

    def _name_edit(self, conflict: Conflict, label: str) -> QLineEdit:
        edit = QLineEdit(conflict.renamed(label))
        edit.setAccessibleName(f"New name for {conflict.source.name}")
        edit.textChanged.connect(self._check)
        self._names[conflict.key] = edit
        return edit

    def _problem_label(self, conflict: Conflict) -> QLabel:
        problem = QLabel()
        problem.setWordWrap(True)
        self._problems[conflict.key] = problem
        return problem

    @staticmethod
    def _summary(conflict: Conflict, here: str, there: str) -> QGridLayout:
        grid = QGridLayout()
        sides = (conflict.source, conflict.target)
        for column, (side, version) in enumerate(zip((here, there), sides), start=1):
            grid.addWidget(QLabel(f"<b>{side}</b>: {version.name}"), 0, column)
        for row, (title, value) in enumerate(ROWS, start=1):
            grid.addWidget(QLabel(title), row, 0)
            for column, version in enumerate(sides, start=1):
                grid.addWidget(QLabel(value(version)), row, column)
        return grid


def ask_conflicts(conflicts: list[Conflict], here: str, there: str, label: str,
                  parent: QWidget | None) -> dict[str, Decision] | None:
    """The person's decision for each conflict, by source catalogue uuid; None when cancelled."""
    dialog = ConflictsDialog(conflicts, here, there, label, parent)
    try:
        return dialog.decisions() if dialog.exec() == QDialog.DialogCode.Accepted else None
    finally:
        dialog.deleteLater()

