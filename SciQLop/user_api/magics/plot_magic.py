"""Implementation of %plot line magic."""
import shlex

from IPython.core.error import UsageError

from SciQLop.user_api.magics.completions import _complete_products


def _resolve_product(query: str) -> str:
    """Resolve a product by exact path or fuzzy match."""
    from SciQLop.user_api.threading import invoke_on_main_thread
    from SciQLop.core import products_on_demand
    from SciQLopPlots import ProductsModel

    path = query.split('//' if '//' in query else '/')
    products_on_demand.wait([path])
    if invoke_on_main_thread(ProductsModel.node, path) is not None:
        return query

    matches = _complete_products(query, max_results=1)
    if not matches:
        raise UsageError(f"No product matching '{query}'")
    return matches[0]


def plot_magic(line: str):
    """Line magic: %plot <product> [panel]

    Plot a product in an existing or new panel.
    Product is fuzzy-matched. Panel names with spaces must be quoted.
    """
    from SciQLop.user_api.threading import invoke_on_main_thread

    args = shlex.split(line)
    if not args:
        raise UsageError("Usage: %plot <product> [panel]")

    product_path = _resolve_product(args[0])

    def _do_plot():
        from SciQLopPlots import PlotType
        if len(args) > 1:
            p = plot_panel(args[1])
            if p is None:
                raise UsageError(f"Panel '{args[1]}' not found")
        else:
            p = create_plot_panel()
        plot, _graph = p.plot_product(product_path, plot_type=PlotType.TimeSeries)
        # Newly added plots don't inherit the panel's time range automatically,
        # so push it explicitly to trigger the initial data fetch.
        plot.time_range = p.time_range

    invoke_on_main_thread(_do_plot)


def plot_panel(name):
    """Lazy wrapper for SciQLop.user_api.plot.plot_panel."""
    from SciQLop.user_api.plot import plot_panel as _pp
    return _pp(name)


def create_plot_panel():
    """Lazy wrapper for SciQLop.user_api.plot.create_plot_panel."""
    from SciQLop.user_api.plot import create_plot_panel as _cpp
    return _cpp()
