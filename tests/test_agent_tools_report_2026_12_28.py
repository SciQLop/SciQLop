"""What an agent met while it checked SciQLop 0.15 (its report of 2026-12-28)."""
import itertools
import json

import numpy as np
import pytest

from .fixtures import *  # noqa: F401,F403
from .test_agent_panel_tools import _call

_ids = itertools.count()


def _spectrum(start: float, stop: float):
    return np.linspace(start, stop, 60), np.logspace(1, 4, 32), np.random.rand(60, 32) * 1e5 + 1.0


def _density(start: float, stop: float):
    t = np.linspace(start, stop, 60)
    return t, 10 + np.sin(t)


@pytest.fixture
def vp():
    from SciQLop.user_api.virtual_products import VirtualProductType, create_virtual_product, remove_virtual_product
    made = []

    def make(callback, kind, labels=None):
        made.append(f"agent_report//{callback.__name__}{next(_ids)}")
        create_virtual_product(made[-1], callback, getattr(VirtualProductType, kind), labels=labels)
        return made[-1]
    yield make
    for path in made:
        remove_virtual_product(path)


@pytest.fixture
def build(main_window):
    names = []

    def _build(**spec):
        layout = json.loads(_call(main_window, "sciqlop_build_panel", **spec))
        names.append(layout["name"])
        return layout
    yield _build
    for name in names:
        main_window.remove_panel(name)


def _axes(name):
    from SciQLop.user_api.plot import plot_panel
    impl = plot_panel(name).plots[0]._impl
    return impl.y_axis(), impl.y2_axis(), impl.z_axis()


def test_a_built_spectrogram_has_the_log_colours_of_a_plotted_one(build, vp):
    _, energy, colours = _axes(build(plots=[{"products": [vp(_spectrum, "Spectrogram")]}])["name"])
    assert colours.log() and energy.log()


def test_y_log_is_the_energy_axis_of_a_built_spectrogram(build, vp):
    _, energy, _ = _axes(build(plots=[{"products": [vp(_spectrum, "Spectrogram")], "y_log": False}])["name"])
    assert not energy.log()


def test_a_template_without_a_colour_scale_leaves_it_as_it_is(main_window, vp):
    from SciQLop.components.plotting.panel_template import PanelTemplate, PlotModel, ProductModel
    template = PanelTemplate(name="old", plots=[PlotModel(products=[ProductModel(path=vp(_spectrum, "Spectrogram"))])])
    panel = template.create_panel(main_window)
    try:
        assert panel.plots()[0].z_axis().log()
    finally:
        main_window.remove_panel(panel)


def test_describe_panel_gives_the_axis_each_curve_is_drawn_on(main_window, build, vp, qtbot):
    name = build(plots=[{"products": [vp(_spectrum, "Spectrogram")]}, {"products": [vp(_density, "Scalar", ["n"])]}])["name"]

    def plots():
        return json.loads(_call(main_window, "sciqlop_describe_panel", name=name))["plots"]
    qtbot.waitUntil(lambda: plots()[0].get("y2_axis", {}).get("range") == [10., 10000.], timeout=5000)
    spectrogram, line = plots()
    assert spectrogram["graphs"][0]["y_axis"] == "y2" and "y_axis" not in spectrogram
    assert line["graphs"][0]["y_axis"] == "y" and "y2_axis" not in line


def test_a_built_panel_takes_the_name_asked(build, vp):
    assert build(name="Shock overview", plots=[{"products": [vp(_density, "Scalar", ["n"])]}])["name"] == "Shock overview"


def test_a_created_panel_takes_the_name_asked(main_window):
    from SciQLop.user_api.plot import plot_panel
    assert "`Solar wind`" in _call(main_window, "sciqlop_create_panel", name="Solar wind")
    plot_panel("Solar wind").close()


def test_a_panel_opened_from_a_template_has_its_name(main_window):
    from SciQLop.components.plotting.panel_template import PanelTemplate
    panels = [PanelTemplate(name="Magnetopause", plots=[]).create_panel(main_window) for _ in range(2)]
    try:
        assert [p.objectName() for p in panels] == ["Magnetopause", "Magnetopause_1"]
    finally:
        for panel in panels:
            main_window.remove_panel(panel)


def test_without_an_active_panel_the_tool_says_so_and_lists_the_open_ones(main_window, monkeypatch):
    from SciQLop.components.agents.tools import context
    monkeypatch.setattr(context, "_active_panel_name", lambda _w: None)
    monkeypatch.setattr(context, "_panel_names", lambda: ["A", "B"])
    answer = json.loads(_call(main_window, "sciqlop_active_panel"))
    assert answer["active_panel"] is None and answer["open_panels"] == ["A", "B"] and "name" in answer["why"]


def test_virtual_products_are_listed_by_a_part_of_their_path(main_window, vp):
    path, _ = vp(_density, "Scalar", ["n"]), vp(_spectrum, "Spectrogram")
    assert json.loads(_call(main_window, "sciqlop_list_virtual_products", contains=path.upper())) == [path]


def test_the_products_tree_is_searched_by_words(main_window, vp):
    path = vp(_density, "Scalar", ["n"])
    found = _call(main_window, "sciqlop_products_tree", search=path.split("//")[1])
    assert next(line for line in found.splitlines() if line.startswith("- ")) == f"- 📊 `{path}`"


def test_the_products_tree_search_uses_smart_search_when_it_is_on(main_window, monkeypatch, vp):
    from SciQLop.components import smart_search
    close, wanted = vp(_density, "Scalar", ["n"]), vp(_spectrum, "Spectrogram")
    monkeypatch.setattr(smart_search, "query", lambda domain, text: {  # its keys are the paths joined by spaces
        " ".join(["root", *close.split("//")]): 0.2, " ".join(["root", *wanted.split("//")]): 0.9})
    found = _call(main_window, "sciqlop_products_tree", search=close.split("//")[1])
    assert [line for line in found.splitlines() if line.startswith("- ")][0] == f"- 📊 `{wanted}`"


def test_fetch_says_which_product_each_name_is(qtbot):
    from SciQLop.components.agents.tools.fetch import fetch_products
    from .test_agent_fetch_tool import FakeVar, _times
    out = fetch_products(["amda//b_gse"], 0., 4., "X", {}, cadence=None, overwrite=False,
                         fetch_one=lambda *_: [FakeVar("imf", [1., 2.], _times(2))], grid_interpolate=None)
    [line] = [row for row in out["content"][0]["text"].splitlines() if row.startswith("- `imf`")]
    assert "amda//b_gse" in line


def test_a_transform_has_its_last_time_as_an_ephemeris_does(qtbot, monkeypatch):
    import speasy
    from SciQLop.components.agents.tools.orbits import fetch_transform
    from .test_agent_orbits_tool import _speasy_matrices
    asked = []
    monkeypatch.setattr(speasy, "get_data", lambda product, start, stop, **kw:
                        asked.append(stop) or _speasy_matrices("GSE", "HEEQ"))
    fetch_transform("GSE", "HEEQ", 0., 3600., 3600, "R", {})
    assert np.datetime64(3600, "s") < asked[0] <= np.datetime64(3601, "s")  # Speasy leaves the stop out


def test_the_debug_report_describes_the_values_of_a_spectrogram_not_its_energies():
    from SciQLop.user_api.virtual_products.report import describe
    t, energies, values = _spectrum(0., 60.)
    said = describe((t, energies, values))
    assert "(60, 32)" in said and "32 channels" in said
