import pytest
from SciQLop.components.jupyter.kernel.manager import KernelManager


def _types(result):
    return [output["output_type"] for output in result.outputs]


@pytest.fixture
def km(qtbot):
    km = KernelManager()
    km.start(port=0)
    yield km
    km.shutdown()


@pytest.mark.timeout(30)
def test_a_cell_gives_its_outputs_in_order(km):
    result = km.run_cell("from IPython.display import HTML, display\n"
                         "print('before')\ndisplay(HTML('<b>x</b>'))\nprint('after')\n1 + 2").result(timeout=10)
    assert result.success and result.execution_count >= 1
    assert _types(result) == ["stream", "display_data", "stream", "execute_result"]
    assert result.outputs[0]["text"] == "before\n" and result.outputs[3]["data"]["text/plain"] == "3"


@pytest.mark.timeout(30)
def test_a_cell_that_fails_tells_where(km):
    result = km.run_cell("raise ValueError('boom')").result(timeout=10)
    assert not result.success and result.error == "ValueError: boom"
    assert _types(result) == ["error"] and "boom" in "".join(result.outputs[0]["traceback"])


@pytest.mark.timeout(30)
def test_a_cell_runs_once_products_are_loaded(km):
    """speasy fills its products in after the window shows: a cell naming one must find it."""
    from SciQLop.core import products_loading
    products_loading._reset_for_tests()
    try:
        products_loading.start("speasy_provider")
        fut = km.run_cell("from SciQLop.core import products_loading\nsorted(products_loading.pending())")
        with pytest.raises(TimeoutError):
            fut.result(timeout=0.5)
        products_loading.finish("speasy_provider")
        assert fut.result(timeout=10).outputs[-1]["data"]["text/plain"] == "[]"
    finally:
        products_loading._reset_for_tests()


@pytest.mark.timeout(30)
def test_a_cell_that_awaits_runs(km):
    good = km.run_cell("import asyncio\nawait asyncio.sleep(0.01)\n6 * 7").result(timeout=10)
    assert good.success and good.outputs[-1]["data"]["text/plain"] == "42"
    assert not km.run_cell("await asyncio.sleep(0)\n%%nope").result(timeout=10).success
