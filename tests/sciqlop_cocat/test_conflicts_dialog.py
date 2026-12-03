"""The conflicts window only collects choices: one group per conflict, nothing lost by default for two
catalogues of one name, and the account's version by default for one catalogue changed on both sides."""
from datetime import datetime, timezone

from PySide6.QtWidgets import QRadioButton

from SciQLop.plugins.sciqlop_cocat.conflicts_dialog import ConflictsDialog
from SciQLop.plugins.sciqlop_cocat.merging import Choice, Conflict, Kind, Version

WHEN = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)


def conflict(kind: Kind, uuid: str, name: str = "Shocks") -> Conflict:
    return Conflict(kind, ("MMS",), Version(uuid, name, 3, 1, 1, WHEN),
                    Version("t" + uuid, f"{name}, checked", 4, 2, 1, WHEN, changed_exact=True))


def make(qtbot, *conflicts) -> ConflictsDialog:
    dialog = ConflictsDialog(list(conflicts), "this computer", "My catalogues", "from this computer", None)
    qtbot.addWidget(dialog)
    return dialog


def buttons(dialog, starting: str) -> list[QRadioButton]:
    return [b for b in dialog.findChildren(QRadioButton) if b.text().startswith(starting)]


def test_the_defaults_keep_the_account_s_version_and_both_of_one_name(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_UUID, "a"), conflict(Kind.SAME_NAME, "b"))
    assert dialog.choices() == {"a": Choice.TARGET, "b": Choice.BOTH}


def test_the_choices_are_what_the_person_picked(qtbot):
    dialog = make(qtbot, conflict(Kind.SAME_UUID, "a"), conflict(Kind.SAME_NAME, "b"))
    buttons(dialog, "Keep the version from this computer")[0].click()
    buttons(dialog, "Keep only the one in My catalogues")[0].click()
    assert dialog.choices() == {"a": Choice.SOURCE, "b": Choice.TARGET}


def test_each_side_is_summarised_and_the_renamed_copy_named(qtbot):
    from PySide6.QtWidgets import QLabel
    dialog = make(qtbot, conflict(Kind.SAME_UUID, "a"))
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert "<b>this computer</b>: Shocks" in texts and "<b>My catalogues</b>: Shocks, checked" in texts
    assert ["3", "4", "1", "2"] == [t for t in texts if t in {"1", "2", "3", "4"}][:4]
    assert any(t.endswith("(newest item)") for t in texts)  # this computer has no history to ask
    assert buttons(dialog, "Keep both")[0].text().endswith("'Shocks (from this computer)'")
