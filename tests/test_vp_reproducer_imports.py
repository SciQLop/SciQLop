"""The panel and plot "SciQLop" snippets import the callback of each virtual product they plot."""
from typing import Tuple
from unittest.mock import MagicMock

import numpy as np
import pytest

from .fixtures import *  # noqa: F401,F403


def vp_snip_alpha(start: float, stop: float) -> Tuple[np.ndarray, np.ndarray]:
    x = np.linspace(start, stop, 10)
    return x, np.sin(x)


def vp_snip_beta(start: float, stop: float) -> Tuple[np.ndarray, np.ndarray]:
    x = np.linspace(start, stop, 10)
    return x, np.cos(x)


def _vp(path, callback):
    from SciQLop.user_api.virtual_products import create_virtual_product, VirtualProductType
    return create_virtual_product(path, callback, VirtualProductType.Scalar, labels=["y"])


@pytest.fixture
def vp_panel(plot_panel):
    """Plot 0: alpha. Plot 1: alpha again. Plot 2: beta."""
    alpha = _vp("test_vp_snip/alpha", vp_snip_alpha)
    beta = _vp("test_vp_snip/beta", vp_snip_beta)
    for vp in (alpha, alpha, beta):
        plot_panel.plot(product=vp)
    return plot_panel._impl


def _import_line(callback):
    return f"from {callback.__module__} import {callback.__qualname__}"


def test_panel_snippet_imports_each_vp_callback_once(vp_panel):
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_reproducer_snippet
    snippet = panel_reproducer_snippet(vp_panel)
    assert snippet.count(_import_line(vp_snip_alpha)) == 1
    assert snippet.count(_import_line(vp_snip_beta)) == 1


def test_plot_snippet_imports_its_vp_callback(vp_panel):
    from SciQLop.components.plotting.panel_introspection import ordered_plots
    from SciQLop.components.plotting.ui.graph_context_snippets import live_plot_reproducer_snippet
    snippet = live_plot_reproducer_snippet(vp_panel, ordered_plots(vp_panel)[2])
    assert _import_line(vp_snip_beta) in snippet
    assert _import_line(vp_snip_alpha) not in snippet


def test_panel_snippet_runs_in_a_fresh_namespace(vp_panel, monkeypatch):
    """Executed on its own, the snippet imports the callbacks and plots every product by its path."""
    import SciQLop.user_api.plot as user_plot
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_reproducer_snippet
    fake_panel = MagicMock()
    monkeypatch.setattr(user_plot, "create_plot_panel", lambda: fake_panel)
    namespace = {}
    exec(panel_reproducer_snippet(vp_panel), namespace)
    assert namespace["vp_snip_alpha"] is vp_snip_alpha
    assert namespace["vp_snip_beta"] is vp_snip_beta
    plotted = [c.args[0] for c in fake_panel.plot_product.call_args_list]
    assert plotted == ["test_vp_snip//alpha", "test_vp_snip//alpha", "test_vp_snip//beta"]


def test_unimportable_vp_callback_gets_a_comment_instead_of_an_import(plot_panel):
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_reproducer_snippet

    def local_cb(start: float, stop: float) -> Tuple[np.ndarray, np.ndarray]:
        x = np.linspace(start, stop, 10)
        return x, x

    plot_panel.plot(product=_vp("test_vp_snip/local", local_cb))
    snippet = panel_reproducer_snippet(plot_panel._impl)
    assert "not importable" in snippet
    assert "import local_cb" not in snippet
    assert 'plot_product("test_vp_snip//local")' in snippet
