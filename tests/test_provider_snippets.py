from unittest.mock import MagicMock, patch

from SciQLop.components.plotting.backend.data_provider import DataProvider, DataOrder
from SciQLop.core.graph_context import GraphContext


def test_data_provider_default_snippets_empty():
    p = DataProvider("test", DataOrder.X_FIRST)
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="x/y", provider_name="test")
    assert p.python_snippets(ctx) == {}


def test_data_provider_default_extended_metadata_empty():
    p = DataProvider("test", DataOrder.X_FIRST)
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="x/y", provider_name="test")
    assert p.extended_metadata(ctx) == {}


def test_speasy_python_snippets_has_two_variants():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="amda/imf", provider_name="Speasy")
    snippets = p.python_snippets(ctx)
    assert set(snippets.keys()) == {"Reproduce in SciQLop", "Notebook (matplotlib)"}


def test_speasy_sciqlop_snippet_uses_create_plot_panel():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="amda/imf", provider_name="Speasy",
                       product_path=["speasy", "amda", "imf"])
    s = p.python_snippets(ctx)["Reproduce in SciQLop"]
    assert "from SciQLop.user_api.plot import create_plot_panel" in s
    assert "create_plot_panel()" in s
    assert "panel.time_range = TimeRange" in s
    assert "panel.plot_product" in s
    # Either the speasy_id or the tree path appears
    assert "amda" in s


def test_speasy_matplotlib_snippet_imports_pyplot_and_plots():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="amda/imf", provider_name="Speasy")
    s = p.python_snippets(ctx)["Notebook (matplotlib)"]
    assert "import speasy as spz" in s
    assert "import matplotlib.pyplot as plt" in s
    assert "spz.get_data" in s
    assert "v.plot(ax=ax)" in s
    assert "plt.show()" in s


def test_speasy_notebook_part_draws_every_curve_on_the_given_axes():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctxs = [GraphContext(kind="speasy", graph_id=f"g{i}", panel_name="P", plot_index=0, graph_type="Line",
                         speasy_id=sid, provider_name="Speasy")
            for i, sid in enumerate(["amda/imf", "amda/imf_gsm"])]
    part = p.python_notebook_part(ctxs)
    body = "\n".join(part.lines)
    assert part.imports == ["import speasy as spz"]
    assert 'spz.get_data("amda/imf", start, stop)' in body
    assert 'spz.get_data("amda/imf_gsm", start, stop)' in body
    assert "ax=ax" in body and "subplots" not in body


def test_speasy_notebook_part_skips_curves_it_does_not_own():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    vp = GraphContext(kind="vp", graph_id="g", panel_name="P", plot_index=0, graph_type="Line",
                      vp_path="root/x", provider_name="x-1")
    assert p.python_notebook_part([vp]) is None


def test_speasy_sciqlop_snippet_includes_knobs_when_set():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="cda/mms", provider_name="Speasy",
                       knobs={"resolution": "high"})
    s = p.python_snippets(ctx)["Reproduce in SciQLop"]
    assert "product_inputs={'resolution': 'high'}" in s


def test_speasy_snippets_uses_iso_now_minus_1d_to_now_when_no_graph():
    """Without a live graph, the snippet should include ISO timestamps for
    roughly the last 24h, not a hardcoded 2020 placeholder."""
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    from datetime import datetime, timezone
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="amda/imf", provider_name="Speasy")
    s = p.python_snippets(ctx)["Notebook (matplotlib)"]
    this_year = str(datetime.now(timezone.utc).year)
    assert this_year in s, f"snippet should reflect the current year ({this_year}); got: {s[:200]}"


def test_speasy_snippets_empty_for_non_speasy_kind():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="vp", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       vp_path="x", provider_name="vp-1")
    assert p.python_snippets(ctx) == {}


def test_speasy_extended_metadata_unknown_id():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="bogus/id", provider_name="Speasy")
    with patch.object(p, "_resolve_index", return_value=None):
        assert p.extended_metadata(ctx) == {}


def test_speasy_extended_metadata_known_id():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="amda/imf", provider_name="Speasy")
    fake_index = MagicMock()
    fake_index.parameter_type = "Vector"
    with patch.object(p, "_resolve_index", return_value=fake_index):
        out = p.extended_metadata(ctx)
    assert out["speasy_id"] == "amda/imf"
    assert out["parameter_type"] == "Vector"
    assert "inventory" in out


def test_speasy_extended_metadata_merges_data_stream_meta():
    """data_meta captured post-fetch surfaces under 'data', alongside inventory."""
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="amda/imf", provider_name="Speasy",
                       data_meta={"UNITS": "nT", "FILLVAL": -1e31})
    fake_index = MagicMock()
    fake_index.parameter_type = "Vector"
    with patch.object(p, "_resolve_index", return_value=fake_index):
        out = p.extended_metadata(ctx)
    assert out["data"] == {"UNITS": "nT", "FILLVAL": -1e31}
    assert "inventory" in out


def test_speasy_extended_metadata_data_meta_without_inventory():
    """Even when inventory resolution fails, captured data_meta is still shown."""
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="bogus/id", provider_name="Speasy",
                       data_meta={"UNITS": "nT"})
    with patch.object(p, "_resolve_index", return_value=None):
        out = p.extended_metadata(ctx)
    assert out == {"speasy_id": "bogus/id", "data": {"UNITS": "nT"}}


# Module-level callback for the importable case
def _tested_module_level_vp_callback(start, stop, knobs=None):
    return None


def test_easy_provider_snippets_module_level_callback(qtbot):
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    p = EasyProvider.__new__(EasyProvider)
    p._path = ["root", "my_vp"]
    p._callback = _tested_module_level_vp_callback
    p._knobs_kwarg_name = "knobs"
    ctx = GraphContext(kind="vp", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       vp_path="root/my_vp", provider_name="my_vp-1",
                       callback_qualname=_tested_module_level_vp_callback.__qualname__,
                       callback_module=_tested_module_level_vp_callback.__module__,
                       product_path=["root", "my_vp"],
                       knobs={"k": 0.5})
    out = p.python_snippets(ctx)
    assert "Reproduce in SciQLop" in out
    s = out["Reproduce in SciQLop"]
    assert "from SciQLop.user_api.plot import create_plot_panel" in s
    assert f"from {_tested_module_level_vp_callback.__module__} import" in s
    assert _tested_module_level_vp_callback.__qualname__ in s
    assert "knobs={'k': 0.5}" in s


def test_easy_provider_snippets_lambda_returns_stub(qtbot):
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    p = EasyProvider.__new__(EasyProvider)
    p._path = ["root", "my_vp"]
    p._callback = lambda s, e: None
    p._knobs_kwarg_name = "knobs"
    ctx = GraphContext(kind="vp", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       vp_path="root/my_vp", provider_name="my_vp-1",
                       callback_qualname=p._callback.__qualname__,
                       callback_module=p._callback.__module__)
    out = p.python_snippets(ctx)
    s = out["Reproduce in SciQLop"]
    assert "not importable" in s
    assert "my_vp" in s


def test_easy_provider_snippets_empty_for_non_vp_kind(qtbot):
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    p = EasyProvider.__new__(EasyProvider)
    p._callback = _tested_module_level_vp_callback
    p._path = ["x"]
    p._knobs_kwarg_name = "knobs"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       speasy_id="x/y", provider_name="Speasy")
    assert p.python_snippets(ctx) == {}


def test_easy_provider_extended_metadata_with_model(qtbot):
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    from pydantic import BaseModel

    class Knobs(BaseModel):
        k: float = 0.0

    p = EasyProvider.__new__(EasyProvider)
    p._path = ["root", "x"]
    p._callback = _tested_module_level_vp_callback
    p._knobs_model = Knobs
    p._knob_specs = []
    p._dependency_specs = []

    ctx = GraphContext(kind="vp", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       vp_path="root/x", provider_name="x-1")
    out = p.extended_metadata(ctx)
    assert out["vp_path"] == "root/x"
    assert out["callback"]["qualname"] == _tested_module_level_vp_callback.__qualname__
    assert "k" in out["knobs_schema"]["properties"]
    assert out["knob_specs"] == []


def test_easy_provider_extended_metadata_without_model(qtbot):
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    p = EasyProvider.__new__(EasyProvider)
    p._path = ["root", "y"]
    p._callback = _tested_module_level_vp_callback
    p._knobs_model = None
    p._knob_specs = []
    p._dependency_specs = []

    ctx = GraphContext(kind="vp", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       vp_path="root/y", provider_name="y-1")
    out = p.extended_metadata(ctx)
    assert out["knobs_schema"] is None

def test_speasy_notebook_uses_string_path_no_root_via_template(qtbot):
    """The matplotlib notebook snippet must use the slash-joined product
    path (no list literal, no ``root`` prefix). Regression: emitting
    ``ctx.product_path`` via ``repr`` produced ['root', 'speasy', ...].
    """
    from SciQLop.core.graph_context import build_speasy_ctx
    from SciQLop.plugins.speasy_provider.speasy_provider import (
        _speasy_matplotlib_snippet,
    )
    from PySide6.QtCore import QObject

    class _G(QObject):
        def __init__(self): super().__init__(); self.setObjectName("g")

    ctx = build_speasy_ctx(
        _G(), panel_name="P", plot_index=0,
        speasy_id="amda/ACE/b_gsm", graph_type="Line",
        product_path=["root", "speasy", "amda", "ACE", "b_gsm"],
    )
    out = _speasy_matplotlib_snippet([ctx], graph=None)
    assert "[\x27root\x27" not in out, "list-literal product path leaked"
    assert "\x22amda/ACE/b_gsm\x22" in out, f"expected slash form; got: {out!r}"


def test_speasy_sciqlop_reproducer_emits_slash_path_no_root():
    from SciQLop.core.graph_context import build_speasy_ctx
    from SciQLop.plugins.speasy_provider.speasy_provider import (
        _speasy_sciqlop_snippet,
    )
    from PySide6.QtCore import QObject

    class _G(QObject):
        def __init__(self): super().__init__(); self.setObjectName("g")

    ctx = build_speasy_ctx(
        _G(), panel_name="P", plot_index=0,
        speasy_id="amda/ACE/b_gsm", graph_type="Line",
        product_path=["root", "speasy", "amda", "ACE", "b_gsm"],
    )
    out = _speasy_sciqlop_snippet(ctx, graph=None)
    assert "[\x27root\x27" not in out
    assert 'panel.plot_product("speasy//amda//ACE//b_gsm")' in out


def test_easy_provider_snippet_uses_slash_path(qtbot):
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    p = EasyProvider.__new__(EasyProvider)
    p._path = ["root", "my_vp"]
    p._callback = _tested_module_level_vp_callback
    p._knobs_kwarg_name = "knobs"
    ctx = GraphContext(kind="vp", graph_id="g", panel_name="P",
                       plot_index=0, graph_type="Line",
                       vp_path="root/my_vp", provider_name="my_vp-1",
                       callback_qualname=_tested_module_level_vp_callback.__qualname__,
                       callback_module=_tested_module_level_vp_callback.__module__,
                       product_path=["root", "my_vp"])
    s = p.python_snippets(ctx)["Reproduce in SciQLop"]
    assert "[\x27root\x27" not in s, f"list literal leaked: {s!r}"
    assert 'panel.plot_product("my_vp")' in s, f"expected slash form; got: {s!r}"



def test_context_product_path_is_slash_joined_without_root():
    """Unit-level: ``context_product_path`` returns a ``//``-joined path
    (no list literal, no implicit ``root`` prefix), "" when not reproducible."""
    from SciQLop.components.plotting.panel_template import (
        context_product_path as _product_path_arg,
    )
    speasy_ctx = GraphContext(
        kind="speasy", graph_id="g", panel_name="P", plot_index=0,
        graph_type="Line", speasy_id="amda/ACE/b_gsm",
        provider_name="Speasy",
        product_path=["root", "speasy", "amda", "ACE", "b_gsm"],
    )
    assert _product_path_arg(speasy_ctx) == 'speasy//amda//ACE//b_gsm'

    vp_ctx = GraphContext(
        kind="vp", graph_id="g", panel_name="P", plot_index=0,
        graph_type="Line", vp_path="custom/my_vp",
        provider_name="custom",
        product_path=["root", "custom", "my_vp"],
    )
    assert _product_path_arg(vp_ctx) == 'custom//my_vp'

    static_ctx = GraphContext(
        kind="static", graph_id="g", panel_name="P", plot_index=0,
        graph_type="Line",
    )
    assert _product_path_arg(static_ctx) == ""



def test_a_reduced_curve_is_reduced_in_the_notebook_as_sciqlop_does():
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ops = [{"op": "mean", "axis": "theta"}, {"op": "mean", "axis": "phi"}]
    ctxs = [GraphContext(kind="speasy", graph_id="g0", panel_name="P", plot_index=0, graph_type="SciQLopColorMap",
                         speasy_id="cda/dist", provider_name="Speasy", reduce=ops),
            GraphContext(kind="speasy", graph_id="g1", panel_name="P", plot_index=0, graph_type="Line",
                         speasy_id="amda/imf", provider_name="Speasy")]
    part = p.python_notebook_part(ctxs)
    body = "\n".join(part.lines)
    assert "from speasy.plotting.sciqlop_template import apply_operations" in part.imports
    assert f'apply_operations(spz.get_data("cda/dist", start, stop), {ops!r})' in body
    assert 'spz.get_data("amda/imf", start, stop),' in body
    assert "reduce" not in GraphContext(kind="speasy", graph_id="g", panel_name="P", plot_index=0,
                                        graph_type="Line").to_meta_data()
