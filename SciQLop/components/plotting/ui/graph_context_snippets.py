"""Aggregate-level (panel and plot) Python snippets that reproduce a
SciQLop view, rendered from the shared ``PanelTemplate`` model.

Per-graph snippets stay in each provider's ``python_snippets`` — those have
provider-specific shapes (Speasy vs EasyProvider) and at least two variants
(SciQLop vs notebook). The aggregate snippets here are simpler: one SciQLop
reproducer emitting ``panel.plot_product`` per source-bound product and
noting any non-reproducible ones.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from SciQLop.components.plotting.panel_template import PanelTemplate, PlotModel, ProductModel
from SciQLop.core.plot_kinds import TIMESERIES
from SciQLop.core.source_kinds import VP, canonical_id


def _iso_range(template: PanelTemplate) -> tuple[str, str]:
    if template.time_range is not None:
        return template.time_range.start, template.time_range.stop
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return (now - timedelta(days=1)).isoformat(), now.isoformat()


def timeseries_plots(template: PanelTemplate) -> list[PlotModel]:
    """The plots a snippet can reproduce, numbered by their position here (scene, placeholder and plugin plots
    are not time-series plots)."""
    return [plot for plot in template.plots if plot.kind == TIMESERIES]


def _plot_product_lines(products: list[ProductModel], plot_index: int) -> tuple[list[str], list[str]]:
    """Lines for one plot's products + per-skip notes."""
    lines: list[str] = []
    skipped: list[str] = []
    for product in products:
        if product.kind is None:
            skipped.append(f"plot {plot_index} / {product.label} — no source context")
            continue
        if not product.path:
            skipped.append(
                f"plot {plot_index} / {product.label} — {product.kind.removeprefix('sciqlop.')} graph "
                "(function/static, not reproducible from a snippet)"
            )
            continue
        kw = f", product_inputs={product.knobs!r}" if product.knobs else ""
        kw += f", plot_index={plot_index}" if lines else ""
        lines.append(f'panel.plot_product("{product.path}"{kw})')
    return lines, skipped


def _vp_setup_lines(product: ProductModel) -> list[str]:
    from SciQLop.components.plotting.backend.data_provider import providers
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    from SciQLop.core.snippets import format_product_path
    owners = (p for p in providers.values()
              if isinstance(p, EasyProvider) and format_product_path(p.path) == product.path)
    return next((p.python_setup_lines() for p in owners), [])


def _setup_lines(products: list[ProductModel]) -> list[str]:
    """Import (or re-run) lines for the virtual products among ``products``, each once."""
    vps = (p for p in products if p.kind and canonical_id(p.kind) == VP and p.path)
    return list(dict.fromkeys(line for p in vps for line in _vp_setup_lines(p)))


def panel_reproducer_snippet(panel) -> Optional[str]:
    """Reproduce every plot+graph in ``panel`` as one SciQLop script.

    Returns None if the panel has no reproducible graphs (e.g., only static
    data or function plots) — caller should hide the menu entry in that case.
    """
    from SciQLop.core.snippets import render_snippet
    template = PanelTemplate.from_panel(panel)
    plot_lines: list[str] = []
    skipped: list[str] = []
    plots = timeseries_plots(template)
    for i, plot in enumerate(plots):
        lines, plot_skipped = _plot_product_lines(plot.products, plot_index=i)
        plot_lines.extend(lines)
        skipped.extend(plot_skipped)
    if not plot_lines:
        return None
    start_iso, stop_iso = _iso_range(template)
    return render_snippet(
        "panel_reproducer.j2",
        start_iso=start_iso, stop_iso=stop_iso,
        setup_lines=_setup_lines([product for plot in plots for product in plot.products]),
        plot_lines=plot_lines, skipped=skipped,
    )


def plot_reproducer_snippet(panel, plot_index: int) -> Optional[str]:
    """Reproduce a single plot (by index) as one SciQLop script."""
    template = PanelTemplate.from_panel(panel)
    plots = timeseries_plots(template)
    if not (0 <= plot_index < len(plots)):
        return None
    return _plot_snippet(template, plots[plot_index])


def live_plot_reproducer_snippet(panel, plot) -> Optional[str]:
    """Reproduce the live time-series ``plot`` of ``panel`` as one SciQLop script; None for other plot kinds."""
    from SciQLop.components.plotting.panel_template import _timeseries_model
    from SciQLop.core.plot_kinds import plot_kind_of
    if plot_kind_of(plot).id != TIMESERIES:
        return None
    model = _timeseries_model(plot)
    if model is None:
        return None
    return _plot_snippet(PanelTemplate.from_panel(panel), model)


def _plot_snippet(template: PanelTemplate, plot: PlotModel) -> Optional[str]:
    from SciQLop.core.snippets import render_snippet
    lines, skipped = _plot_product_lines(plot.products, plot_index=0)
    if not lines:
        return None
    start_iso, stop_iso = _iso_range(template)
    return render_snippet(
        "plot_reproducer.j2",
        start_iso=start_iso, stop_iso=stop_iso,
        setup_lines=_setup_lines(plot.products),
        plot_lines=lines, skipped=skipped,
    )
