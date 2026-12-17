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
from SciQLop.core.snippets import py_str
from SciQLop.components.sciqlop_logging import getLogger

log = getLogger(__name__)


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
        lines.append(f'panel.plot_product({py_str(product.path)}{kw})')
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


def _provider_part(provider, ctxs):
    try:
        return provider.python_notebook_part(ctxs)
    except Exception:
        log.debug("python_notebook_part failed for %s", provider.name, exc_info=True)
        return None


def plot_notebook_part(plot):
    """Every provider's notebook part for its curves of ``plot``, merged onto one axes; None when none has one."""
    from SciQLop.components.plotting.panel_introspection import plot_graphs
    from SciQLop.core.graph_context import context_of, provider_for
    from SciQLop.core.snippets import merge_notebook_parts
    groups: dict = {}
    for ctx in filter(None, map(context_of, plot_graphs(plot))):
        provider = provider_for(ctx)
        if provider is not None:
            groups.setdefault(provider.name, (provider, []))[1].append(ctx)
    return merge_notebook_parts(_provider_part(provider, ctxs) for provider, ctxs in groups.values())


def _plot_label(plot) -> str:
    from SciQLop.components.plotting.panel_introspection import plot_graphs
    from SciQLop.core.graph_context import graph_name
    return ", ".join(graph_name(g) for g in plot_graphs(plot)) or "empty plot"


def _mpl_colour(color) -> str:
    """A QColor as matplotlib's ``#RRGGBBAA`` (Qt's own hex form puts the alpha first)."""
    return f"#{color.red():02x}{color.green():02x}{color.blue():02x}{color.alpha():02x}"


def _utc_iso(when: datetime) -> str:
    return when.astimezone(timezone.utc).isoformat()


def event_zones(panel, start_iso: str, stop_iso: str) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """The catalogue events ``panel`` draws over the range, per catalogue: (name, [(start, stop, colour)])."""
    manager = getattr(panel, "catalog_manager", None)
    if manager is None:
        return []
    start, stop = (datetime.fromisoformat(t).astimezone(timezone.utc) for t in (start_iso, stop_iso))
    drawn = [(o.catalog.name, o.drawn_events(start, stop)) for o in manager.overlays()]
    return [(name, [(_utc_iso(e.start), _utc_iso(e.stop), _mpl_colour(c)) for e, c in events])
            for name, events in drawn if events]


def _notebook(panel, slots) -> Optional[str]:
    from SciQLop.core.snippets import render_notebook
    if not any(part for _, part in slots):
        return None
    start_iso, stop_iso = _iso_range(PanelTemplate.from_panel(panel))
    return render_notebook(slots, start_iso, stop_iso, event_zones(panel, start_iso, stop_iso))


def plot_notebook_snippet(panel, plot) -> Optional[str]:
    """A matplotlib notebook snippet drawing ``plot``'s curves on one axes, over the panel's time range."""
    return _notebook(panel, [(_plot_label(plot), plot_notebook_part(plot))])


def panel_notebook_snippet(panel) -> Optional[str]:
    """A matplotlib notebook snippet with one subplot per plot of ``panel``, in panel order, sharing x."""
    from SciQLop.components.plotting.panel_introspection import ordered_plots
    return _notebook(panel, [(_plot_label(plot), plot_notebook_part(plot)) for plot in ordered_plots(panel)])
