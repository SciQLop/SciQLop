"""Every combobox must be wide enough for its widest item, even after repopulation."""
from PySide6.QtWidgets import QComboBox

from .fixtures import *


def _widest_text(combo: QComboBox) -> int:
    fm = combo.fontMetrics()
    return max((fm.horizontalAdvance(combo.itemText(i)) for i in range(combo.count())), default=0)


def _fits(combo: QComboBox) -> bool:
    return combo.count() == 0 or combo.minimumWidth() > _widest_text(combo)


def test_fit_combo_refits_when_items_change_later(qtbot):
    from SciQLop.core.ui import fit_combo_to_content
    combo = QComboBox()
    qtbot.addWidget(combo)
    combo.addItems(["a"])
    fit_combo_to_content(combo)
    combo.clear()
    combo.addItems(["a much much much longer item text than before"])
    qtbot.waitUntil(lambda: _fits(combo))


def test_add_attribute_dialog_type_combo_fits(qtbot, qapp):
    from SciQLop.components.catalogs.ui.add_attribute_dialog import AddAttributeDialog
    dialog = AddAttributeDialog()
    qtbot.addWidget(dialog)
    assert _fits(dialog._type)


def test_choice_knob_delegate_combo_fits(qtbot):
    from SciQLop.components.plotting.ui.knob_inspector.delegates import _ChoiceDelegate
    from SciQLop.core.knobs.specs import ChoiceKnob
    spec = ChoiceKnob(name="c", label="C", default="a",
                      choices=(("a", "a"), ("a considerably longer choice label", "b")))
    delegate = _ChoiceDelegate(spec)
    qtbot.addWidget(delegate)
    assert _fits(delegate._combo)


def test_every_combobox_fits_without_calling_the_helper(qtbot):
    """On macOS the popup is as wide as the widget: no combo may rely on remembering a helper call."""
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    host = QWidget()
    qtbot.addWidget(host)
    combo = QComboBox()
    combo.addItems(["a", "a fairly long item that would be clipped on macOS"])
    QVBoxLayout(host).addWidget(combo)
    host.show()
    qtbot.waitUntil(lambda: _fits(combo))
    combo.clear()
    combo.addItems(["an even longer item, added after the combo was shown and polished"])
    qtbot.waitUntil(lambda: _fits(combo))


def _shown_combo(qtbot):
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    host = QWidget()
    qtbot.addWidget(host)
    combo = QComboBox()
    QVBoxLayout(host).addWidget(combo)
    host.show()
    return host, combo


def test_filling_a_shown_combo_measures_its_items_once(qtbot, monkeypatch):
    """Item by item, a list of 1000 froze the window for 2 s: every new item measured all the others."""
    import SciQLop.core.ui as ui
    _host, combo = _shown_combo(qtbot)
    refits = []
    measure = ui._refit_combo
    monkeypatch.setattr(ui, "_refit_combo", lambda c: (refits.append(c), measure(c)))
    for i in range(50):
        combo.addItem(f"a fairly long item {i}")
    qtbot.waitUntil(lambda: _fits(combo))
    assert len(refits) == 1


def test_a_very_long_item_widens_the_popup_not_the_form(qtbot):
    from SciQLop.core.ui import Metrics
    _host, combo = _shown_combo(qtbot)
    combo.addItem("a long path " * 12)
    needed = _widest_text(combo)
    qtbot.waitUntil(lambda: combo.view().minimumWidth() >= needed)
    assert combo.minimumWidth() <= Metrics.em(40) < needed
    combo.clear()
    combo.addItem("short")
    qtbot.waitUntil(lambda: combo.view().minimumWidth() == 0)
    assert combo.minimumWidth() < Metrics.em(20)


def test_a_combo_told_to_stay_small_does(qtbot):
    _host, combo = _shown_combo(qtbot)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumWidth(0)
    combo.addItem("an item much longer than what the widget may take")
    qtbot.waitUntil(lambda: combo.view().minimumWidth() > _widest_text(combo))
    assert combo.minimumWidth() == 0
