"""Asking for more than the panel's zoom limit showed less, silently."""
import warnings

import pytest

from .fixtures import *  # noqa: F401,F403

DAY = 86400.0


@pytest.fixture
def panel(plot_panel):
    from SciQLopPlots import PlotType
    plot_panel._get_impl_or_raise().create_plot(0, PlotType.TimeSeries)
    return plot_panel


def test_a_month_in_a_one_day_panel_says_why_it_shows_a_day(panel):
    with pytest.warns(UserWarning, match=r"30 days.*zoom limit.*1 day.*zoom_limit_seconds") as caught:
        panel.time_range = (0.0, 30 * DAY)
    assert caught[0].filename == __file__


@pytest.mark.parametrize("limit, span", [(DAY, DAY), (0, 30 * DAY)])
def test_a_range_within_the_limit_says_nothing(panel, limit, span):
    panel.zoom_limit_seconds = limit
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        panel.time_range = (0.0, span)
