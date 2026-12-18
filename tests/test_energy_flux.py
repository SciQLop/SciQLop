"""A reduced particle distribution shown as an energy flux, so it looks like the instrument's omni spectrogram:
phase space density f times 2E²/m² for a chosen particle, or times E² alone when the particle is not chosen.
Offered only when the data's unit is a phase space density and the kept axis is an energy."""
import numpy as np
import pytest

from .fixtures import *  # noqa: F401,F403
from .test_reduce_editor import _product_graphs, _reduce_windows, _editor_in
from .test_template_reduce import ENERGY

# MMS FPI ions, 2025-12-23: omni DEF / (angle-averaged f * E²) measured 1.84e24 at low energies
PROTON_CGS_EV = 1.8346e24


def psd(start=0.0, stop=100.0, unit="s^3/cm^6", energy_unit="eV"):
    """f over (time, energy, phi): 1 everywhere."""
    from speasy.core.data_containers import DataContainer, VariableAxis, VariableTimeAxis
    from speasy.products import SpeasyVariable
    t = np.linspace(start, stop, 5)
    axes = [VariableTimeAxis(values=(t * 1e9).astype("datetime64[ns]")),
            VariableAxis(name="energy", values=ENERGY, meta={"UNITS": energy_unit}),
            VariableAxis(name="phi", values=np.arange(4.0), meta={"UNITS": "deg"})]
    values = np.ones((len(t), len(ENERGY), 4), dtype=np.float32)
    return SpeasyVariable(axes=axes, values=DataContainer(values=values, name="psd", meta={"UNITS": unit}))


MEAN_PHI = [{"op": "mean", "axis": "phi"}]


def test_only_a_phase_space_density_along_an_energy_axis_can_be_shown_as_an_energy_flux():
    from SciQLop.components.plotting.backend.axes_reduction import axes_of
    assert [a.energy_flux for a in axes_of(psd())] == [True, False]
    assert [a.energy_flux for a in axes_of(psd(unit="s^3/km^6", energy_unit="keV"))] == [True, False]
    assert [a.energy_flux for a in axes_of(psd(unit="counts"))] == [False, False]


def test_protons_in_cgs_and_ev_give_the_mms_omni_factor(qapp):
    from SciQLop.components.plotting.backend.data_provider import reduced
    flux = reduced(psd(), MEAN_PHI + [{"op": "energy_flux", "species": "proton"}], "psd")
    assert np.allclose(flux.values[0], PROTON_CGS_EV * ENERGY ** 2, rtol=1e-3)
    assert flux.unit == "keV/(cm^2 s sr keV)"


def test_units_are_converted_and_electrons_are_lighter(qapp):
    from SciQLop.components.plotting.backend.data_provider import reduced
    flux = reduced(psd(unit="s^3/km^6", energy_unit="keV"), MEAN_PHI + [{"op": "energy_flux", "species": "electron"}],
                   "psd")
    proton_to_electron = (1.67262192e-27 / 9.1093837e-31) ** 2
    assert np.allclose(flux.values[0], PROTON_CGS_EV * 1e-30 * 1e6 * proton_to_electron * ENERGY ** 2, rtol=1e-3)


def test_without_a_particle_it_is_f_times_e_squared_in_the_data_s_units(qapp):
    from SciQLop.components.plotting.backend.data_provider import reduced
    flux = reduced(psd(), MEAN_PHI + [{"op": "energy_flux"}], "psd")
    assert np.allclose(flux.values[0], ENERGY ** 2) and flux.unit == "s^3/cm^6 × eV^2"


def test_an_energy_flux_needs_the_energy_axis_kept(qapp):
    from SciQLop.components.plotting.backend.data_provider import reduced
    with pytest.raises(ValueError, match="energy"):
        reduced(psd(), [{"op": "mean", "axis": "phi"}, {"op": "mean", "axis": "energy"}, {"op": "energy_flux"}],
                "psd")


def test_the_editor_offers_it_only_when_the_kept_axis_allows_it(qtbot):
    from SciQLop.components.plotting.backend.axes_reduction import axes_of
    from SciQLop.components.plotting.ui.reduce_editor import ReduceEditor
    applied = []
    editor = ReduceEditor(axes_of(psd()), None, lambda ops, spectrogram: applied.append(ops))
    qtbot.addWidget(editor)
    assert editor.show_as.isEnabled()
    editor.show_as.setCurrentIndex(editor.show_as.findData("proton"))
    editor.apply_button.click()
    assert applied == [MEAN_PHI + [{"op": "energy_flux", "species": "proton"}]]
    energy, phi = editor.rows
    phi.mode.setCurrentIndex(phi.mode.findData("keep"))
    energy.mode.setCurrentIndex(energy.mode.findData("sum"))
    assert not editor.show_as.isEnabled()
    editor.apply_button.click()
    assert applied[-1] == [{"op": "sum", "axis": "energy"}]


def test_the_editor_reads_the_particle_back():
    from SciQLop.components.plotting.backend.axes_reduction import axes_of, choices_from, show_as_from
    ops = MEAN_PHI + [{"op": "energy_flux", "species": "electron"}]
    assert show_as_from(ops) == "electron" and show_as_from(MEAN_PHI + [{"op": "energy_flux"}]) == "e2"
    assert show_as_from(MEAN_PHI) is None
    assert choices_from(axes_of(psd()), ops) is not None


def test_the_notebook_converts_it_too():
    from SciQLop.core.graph_context import GraphContext
    from SciQLop.plugins.speasy_provider.speasy_provider import _speasy_notebook_part
    ctx = GraphContext(kind="speasy", graph_id="g0", panel_name="P", plot_index=0, graph_type="SciQLopColorMap",
                       speasy_id="cda/x/dist", provider_name="Speasy",
                       reduce=MEAN_PHI + [{"op": "energy_flux", "species": "proton"}])
    part = _speasy_notebook_part([ctx])
    assert f'energy_flux(apply_operations(spz.get_data("cda/x/dist", start, stop), {MEAN_PHI!r}), \'proton\')' \
        in "\n".join(part.lines)
    assert any("import energy_flux" in line for line in part.imports)


def test_a_dropped_distribution_can_be_drawn_as_an_energy_flux(qtbot, main_window):
    from SciQLop.components.plotting.ui.time_sync_panel import plot_product
    from SciQLop.core import TimeRange
    from SciQLop.user_api.virtual_products import VirtualProductType, create_virtual_product
    create_virtual_product("energy_flux/psd", lambda start, stop: psd(start, stop), VirtualProductType.Spectrogram,
                           labels=["psd"])
    panel = main_window.new_plot_panel()
    panel.time_range = TimeRange(1744416000.0, 1744419600.0)
    plot_product(panel, ["energy_flux", "psd"])
    qtbot.waitUntil(lambda: len(_reduce_windows()) == 1, timeout=5000)
    editor = _editor_in(_reduce_windows()[0])
    editor.show_as.setCurrentIndex(editor.show_as.findData("proton"))
    editor.apply_button.click()
    qtbot.waitUntil(lambda: [bool(g.property("sqp_reduce")) for g in _product_graphs(panel)] == [True],
                    timeout=5000)
    [graph] = _product_graphs(panel)
    assert '"energy_flux"' in graph.property("sqp_reduce")
    panel.close()
