"""A plot moved into a gap of its product's data says so.

Inside a product's coverage, Speasy answers a range without samples with an empty
variable, not None. The empty buffers counted as data, so the "No data for … in this
time range." note never showed and the plot stayed blank.
"""
from unittest.mock import MagicMock

import numpy as np
import pytest
from speasy.products import DataContainer, SpeasyVariable, VariableTimeAxis

from SciQLop.components.plotting.backend.data_provider import DataProvider
from SciQLop.core.enums import GraphType


def _variable(n: int) -> SpeasyVariable:
    time = np.arange(n, dtype="int64").astype("datetime64[s]").astype("datetime64[ns]")
    return SpeasyVariable(axes=[VariableTimeAxis(values=time)], values=DataContainer(np.ones((n, 1))), columns=["x"])


class _Provider(DataProvider):
    def __init__(self, n: int):
        super().__init__(name=f"no-data-test-{n}")
        self._n = n

    def graph_type(self, node):
        return GraphType.SingleLine

    def get_data(self, node, start, stop, knobs=None):
        return _variable(self._n)


@pytest.mark.parametrize("points, no_data", [(0, True), (3, False)])
def test_an_empty_variable_is_no_data(qapp, points, no_data):
    from SciQLop.components.plotting.ui.time_sync_panel import _plot_product_callback
    callback = _plot_product_callback(provider=_Provider(points), node=MagicMock())
    callback.error_reporter = MagicMock()
    callback(0.0, 10.0)
    assert callback.error_reporter.report_no_data.called is no_data
    assert callback.error_reporter.clear.called is not no_data
