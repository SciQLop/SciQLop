from SciQLop.user_api.knobs import IntKnob, ChoiceKnob, FloatKnob
from SciQLop.components.plotting.backend.graph_knobs import GraphKnobState
from SciQLop.components.plotting.ui.knob_inspector.section import KnobsSection


SPECS = [
    IntKnob(name="fft", default=256, min=64, max=4096, step=64),
    ChoiceKnob(name="win", default="hann",
               choices=(("Hann", "hann"), ("Hamming", "hamming"))),
]


def test_section_renders_one_widget_per_spec(qtbot):
    state = GraphKnobState(SPECS)
    sec = KnobsSection(state)
    qtbot.addWidget(sec)
    assert sec.widget_for("fft") is not None
    assert sec.widget_for("win") is not None


def test_widget_change_debounces_into_state(qtbot, monkeypatch):
    state = GraphKnobState(SPECS)
    sec = KnobsSection(state, debounce_ms=10)
    qtbot.addWidget(sec)
    sec.widget_for("fft").set_value(1024)
    sec.widget_for("fft").value_changed.emit(1024)
    qtbot.waitUntil(lambda: state.values["fft"] == 1024, timeout=1000)


def test_state_change_resyncs_widget_without_loop(qtbot):
    state = GraphKnobState(SPECS)
    sec = KnobsSection(state, debounce_ms=10)
    qtbot.addWidget(sec)
    state.set_value("fft", 512)
    assert sec.widget_for("fft").get_value() == 512


def test_reset_button_restores_defaults(qtbot):
    state = GraphKnobState(SPECS)
    state.set_value("fft", 1024)
    sec = KnobsSection(state, debounce_ms=10)
    qtbot.addWidget(sec)
    sec.reset_to_defaults()
    qtbot.waitUntil(lambda: state.values["fft"] == 256, timeout=1000)


def test_manual_apply_knob_skips_debouncer(qtbot):
    spec_manual = IntKnob(name="fft", default=256, min=64, max=4096,
                          step=64, apply="manual")
    state = GraphKnobState([spec_manual])
    sec = KnobsSection(state, debounce_ms=2000)
    qtbot.addWidget(sec)
    sec.widget_for("fft").set_value(1024)
    sec.widget_for("fft").value_changed.emit(1024)
    assert state.values["fft"] == 256
    sec.apply_manual()
    assert state.values["fft"] == 1024


def test_the_names_of_the_inputs_stay_readable_in_a_narrow_pane(qtbot):
    """At the Properties pane's usual width the boxes took all the room: two numbers, no names."""
    from PySide6.QtWidgets import QLabel
    state = GraphKnobState([FloatKnob(name="period", default=1800.0), FloatKnob(name="amplitude", default=1.0)])
    sec = KnobsSection(state)
    qtbot.addWidget(sec)
    sec.setFixedSize(200, 200)
    sec.show()
    labels = {w.text(): w for w in sec.findChildren(QLabel)}
    for name in ("period", "amplitude"):
        assert labels[name].width() >= labels[name].fontMetrics().horizontalAdvance(name), name
    # The pane gives the section this height: asking for too little squeezed the text above it.
    assert sec.minimumSizeHint().height() >= sec.layout().minimumHeightForWidth(200)
