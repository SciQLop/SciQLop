"""The conflicts window only collects choices: one group per conflict, nothing lost by default for two
catalogues of one name, and the account's version by default for one catalogue changed on both sides."""
from datetime import datetime, timezone

from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QRadioButton

from SciQLop.plugins.sciqlop_cocat.conflicts_dialog import ConflictsDialog
from SciQLop.plugins.sciqlop_cocat.merging import Choice, Conflict, Decision, Kind, Version

WHEN = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)


def conflict(kind: Kind, uuid: str, name: str = "Shocks") -> Conflict:
    return Conflict(kind, ("MMS",), Version(uuid, name, 3, 1, 1, WHEN),
                    Version("t" + uuid, f"{name}, checked", 4, 2, 1, WHEN, changed_exact=True),
                    frozenset({name, f"{name}, checked", "Waves"}))


def make(qtbot, *conflicts) -> ConflictsDialog:
    dialog = ConflictsDialog(list(conflicts), "this computer", "My catalogues", "from this computer", None)
    qtbot.addWidget(dialog)
    return dialog


def buttons(dialog, starting: str) -> list[QRadioButton]:
    return [b for b in dialog.findChildren(QRadioButton) if b.text().startswith(starting)]


def test_the_defaults_keep_the_account_s_version_and_both_of_one_name(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_UUID, "a"), conflict(Kind.SAME_NAME, "b"))
    assert dialog.decisions() == {"a": Decision(Choice.TARGET),
                                  "b": Decision(Choice.BOTH, "Shocks (from this computer)")}


def test_the_choices_are_what_the_person_picked(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_UUID, "a"), conflict(Kind.SAME_NAME, "b"))
    buttons(dialog, "Keep the version from this computer")[0].click()
    buttons(dialog, "Keep only the one in My catalogues")[0].click()
    assert dialog.decisions() == {"a": Decision(Choice.SOURCE), "b": Decision(Choice.TARGET)}


def test_each_side_is_summarised(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_UUID, "a"))
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert "<b>this computer</b>: Shocks" in texts and "<b>My catalogues</b>: Shocks, checked" in texts
    assert ["3", "4", "1", "2"] == [t for t in texts if t in {"1", "2", "3", "4"}][:4]
    assert any(t.endswith("(newest item)") for t in texts)  # this computer has no history to ask


def bring_in(dialog):
    return next(b for b in dialog.findChildren(QPushButton) if b.text() == "Bring in")


def problems(dialog) -> list[str]:
    return [label.text() for label in dialog.findChildren(QLabel) if label.isVisibleTo(dialog) and label.text()
            and ("already" in label.text() or "Type" in label.text() or "typed" in label.text())]


def test_keeping_both_proposes_a_name_the_person_can_change(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_NAME, "b"))
    [name] = dialog.findChildren(QLineEdit)
    assert name.text() == "Shocks (from this computer)" and name.isEnabled()

    name.setText("Shocks, laptop")

    assert dialog.decisions() == {"b": Decision(Choice.BOTH, "Shocks, laptop")} and bring_in(dialog).isEnabled()


def test_the_name_is_only_for_keeping_both(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_UUID, "a"))
    [name] = dialog.findChildren(QLineEdit)
    assert not name.isEnabled()
    buttons(dialog, "Keep both")[0].click()
    assert name.isEnabled()


def test_a_name_that_can_t_be_used_is_said_and_blocks_bring_in(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_NAME, "b"), conflict(Kind.SAME_NAME, "c", "Shocks 2"))
    first, second = dialog.findChildren(QLineEdit)

    for typed, said in (("", "Type a name."), ("Waves", "'Waves' is already a catalogue in this folder."),
                        ("Shocks 2 (from this computer)", "typed for another")):
        first.setText(typed)
        assert not bring_in(dialog).isEnabled() and any(said in p for p in problems(dialog))

    buttons(dialog, "Keep only the one in My catalogues")[1].click()
    assert bring_in(dialog).isEnabled() and problems(dialog) == []
