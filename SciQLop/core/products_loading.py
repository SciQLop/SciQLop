"""Products still loading after the window shows.

A provider fills its products in after the window shows (speasy checks its servers then). Code that
names a product, such as a batch script, a notebook cell, an agent tool or a plugin built on that
provider, starts once the load is over, so a product path resolves whatever the start order. The
load itself says when it is over: nothing here waits on a clock.

start(), finish() and when_loaded() run on the main thread, which does the loading."""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Callable

log = logging.getLogger(__name__)

_pending: set[str] = set()
_waiters: list[Callable[[], None]] = []
_idle = threading.Event()
_idle.set()


def start(owner: str) -> None:
    _pending.add(owner)
    _idle.clear()


def finish(owner: str) -> None:
    _pending.discard(owner)
    _outside_the_running_task(_run_waiters)


def pending() -> set[str]:
    return set(_pending)


def when_loaded(callback: Callable[[], None]) -> None:
    """Run *callback* now when nothing is loading, else once every load is over."""
    _waiters.append(callback)
    _run_waiters()


def wait() -> None:
    """Block the calling thread until every load is over. On the main thread, which does the loading,
    it returns at once: waiting there would never end."""
    if threading.current_thread() is not threading.main_thread():
        _idle.wait()


async def loaded() -> None:
    """On another thread's loop (an agent backend may run one), through the thread-safe wait."""
    if threading.current_thread() is not threading.main_thread():
        await asyncio.get_running_loop().run_in_executor(None, _idle.wait)
        return
    future = asyncio.get_running_loop().create_future()
    when_loaded(lambda: future.done() or future.set_result(None))
    await future


def _outside_the_running_task(callback: Callable[[], None]) -> None:
    """A waiter may spin the event loop (a batch script closing the window does): inside the task that
    finished loading, asyncio would refuse to enter any other task."""
    try:
        asyncio.get_running_loop().call_soon(callback)
    except RuntimeError:  # no event loop running: nothing to re-enter
        callback()


def _run_waiters() -> None:
    while _waiters and not _pending:
        callback = _waiters.pop(0)
        try:
            callback()
        except Exception:
            log.exception("A task waiting for products failed")
    if not _pending:
        _idle.set()


def _reset_for_tests() -> None:
    _pending.clear()
    _waiters.clear()
    _idle.set()
