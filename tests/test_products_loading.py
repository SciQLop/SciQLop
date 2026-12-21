"""Products still loading after the window shows: whoever needs them waits for the end of the load,
told by the load itself, never by a timer."""
import asyncio
import threading

import pytest

from SciQLop.core import products_loading as loading


@pytest.fixture(autouse=True)
def idle():
    loading._reset_for_tests()
    yield
    loading._reset_for_tests()


def test_nothing_loading_runs_at_once():
    ran = []
    loading.when_loaded(lambda: ran.append(1))
    assert ran == [1]


def test_waits_for_every_load_then_runs_in_order():
    ran = []
    loading.start("a")
    loading.start("b")
    loading.when_loaded(lambda: ran.append(1))
    loading.when_loaded(lambda: ran.append(2))
    loading.finish("a")
    assert ran == [] and loading.pending() == {"b"}
    loading.finish("b")
    assert ran == [1, 2]


def test_a_load_started_by_a_waiter_holds_the_next_waiters():
    """A plugin started once products are loaded may load products of its own."""
    ran = []
    loading.start("a")
    loading.when_loaded(lambda: (ran.append(1), loading.start("b")))
    loading.when_loaded(lambda: ran.append(2))
    loading.finish("a")
    assert ran == [1]
    loading.finish("b")
    assert ran == [1, 2]


def test_a_failing_waiter_does_not_stop_the_others():
    ran = []
    loading.start("a")
    loading.when_loaded(lambda: 1 / 0)
    loading.when_loaded(lambda: ran.append(2))
    loading.finish("a")
    assert ran == [2]


def test_another_thread_waits_until_the_load_finishes():
    loading.start("a")
    woke = threading.Event()
    waiter = threading.Thread(target=lambda: (loading.wait(), woke.set()))
    waiter.start()
    assert not woke.wait(0.2)
    loading.finish("a")
    waiter.join(5)
    assert woke.is_set()


def test_wait_on_the_main_thread_does_not_block():
    """The main thread does the loading: waiting there would never end."""
    loading.start("a")
    loading.wait()


def test_loaded_is_awaitable():
    async def scenario():
        loading.start("a")
        task = asyncio.ensure_future(loading.loaded())
        await asyncio.sleep(0)
        assert not task.done()
        loading.finish("a")
        await task

    asyncio.run(scenario())


def test_waiters_run_outside_the_task_that_finished_loading():
    """A batch script runs as a waiter and may spin the event loop (closing the window does):
    inside the speasy loading task, asyncio refuses to enter any other task."""
    async def scenario():
        in_task = []
        loading.start("a")
        loading.when_loaded(lambda: in_task.append(asyncio.current_task()))

        async def load():
            loading.finish("a")

        await asyncio.ensure_future(load())
        await asyncio.sleep(0)
        assert in_task == [None]

    asyncio.run(scenario())


def test_loaded_on_another_threads_loop_wakes_once_the_load_finishes():
    """An agent backend may await tools on its own loop in a worker thread."""
    loading.start("a")
    result = []
    worker = threading.Thread(target=lambda: result.append(asyncio.run(loading.loaded())))
    worker.start()
    worker.join(0.2)
    assert worker.is_alive()
    loading.finish("a")
    worker.join(5)
    assert not worker.is_alive() and result == [None]
