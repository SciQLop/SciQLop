import time
import pytest
from SciQLop.components.jupyter.kernel.manager import KernelManager


@pytest.mark.timeout(30)
def test_interrupt_stops_a_long_cell(qtbot):
    km = KernelManager()
    km.start(port=0)
    try:
        fut = km.run_cell("import time\nfor _ in range(100):\n    time.sleep(0.1)")
        qtbot.wait(300)              # let the cell get going
        km.interrupt()               # must raise KeyboardInterrupt in the cell
        result = fut.result(timeout=10)
        assert not result.success and "KeyboardInterrupt" in result.error
    finally:
        km.shutdown()


def _value(km, code):
    return km.run_cell(code).result(timeout=5).outputs[-1]["data"]["text/plain"]


def _answers(km):
    return _value(km, "6 * 7") == "42"


@pytest.fixture
def km(qtbot):
    km = KernelManager()
    km.start(port=0)
    yield km
    km.shutdown()


@pytest.mark.timeout(30)
def test_interrupting_an_idle_session_leaves_it_alive(km):
    assert _answers(km)
    km.interrupt()
    time.sleep(0.2)
    assert _answers(km)


@pytest.mark.timeout(30)
def test_interrupting_a_cell_that_awaits_stops_only_the_cell(km):
    waiting = km.run_cell("import asyncio\nprint('hi')\nawait asyncio.sleep(20)")
    time.sleep(0.5)
    km.interrupt()
    result = waiting.result(timeout=5)
    assert not result.success and result.outputs[0]["text"] == "hi\n"
    assert _answers(km)


@pytest.mark.timeout(30)
def test_interrupting_a_busy_cell_leaves_the_next_one(km):
    busy = km.run_cell("import time\nfor _ in range(200): time.sleep(0.1)")
    after = km.run_cell("'next'")
    time.sleep(0.5)
    km.interrupt()
    assert "KeyboardInterrupt" in busy.result(timeout=5).error
    assert after.result(timeout=5).outputs[-1]["data"]["text/plain"] == "'next'"


@pytest.mark.timeout(30)
def test_stopping_one_cell_leaves_another_that_awaits(km):
    others = km.run_cell("import asyncio\nawait asyncio.sleep(2)\nslept = True")
    waiting = km.run_cell("import asyncio\nawait asyncio.sleep(20)")
    time.sleep(0.5)
    km.interrupt(waiting)
    assert waiting.cancelled() or not waiting.result(timeout=5).success
    computing = km.run_cell("import time\nfor _ in range(200): time.sleep(0.1)")
    time.sleep(0.5)
    km.interrupt(computing)
    assert not computing.result(timeout=5).success
    assert others.result(timeout=5).success
    assert _value(km, "slept") == "True"
