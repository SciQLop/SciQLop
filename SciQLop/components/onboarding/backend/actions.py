"""What Next does on a step the user did not do themselves."""
from SciQLop.components.onboarding.backend import targets


def create_panel(main_window, context):
    return targets.resolve_panel_widget(main_window, context) or main_window.new_plot_panel()


def plot_first_product(main_window, context):
    from SciQLopPlots import PlotType
    from SciQLop.components.plotting.ui.time_sync_panel import plot_product
    panel = targets.resolve_panel_widget(main_window, context)
    if panel is not None:
        plot_product(panel, targets.FIRST_PRODUCT_PATH, plot_type=PlotType.TimeSeries)
