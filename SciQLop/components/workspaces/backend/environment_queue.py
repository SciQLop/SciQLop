"""Changes to the packages of the workspace (install, update, removal), made one after another.

They write the same venv slot and the same settings, and ``workspace_lock`` refuses a second
one: it is there for another SciQLop, whose changes this queue cannot see.
"""
import functools
import queue
import threading
from typing import Callable

from SciQLop.components.sciqlop_logging import getLogger

log = getLogger(__name__)


def _make_changes(asked: queue.SimpleQueue) -> None:
    while True:
        try:
            asked.get()()  # no variable: it would keep the change, and the QObject it is for, until the next one
        except Exception as e:
            log.error(f"A change to the installed packages failed: {e}", exc_info=True)


@functools.cache
def _queue() -> queue.SimpleQueue:
    asked: queue.SimpleQueue = queue.SimpleQueue()
    threading.Thread(target=_make_changes, args=(asked,), name="environment changes", daemon=True).start()
    return asked


def run_in_turn(change: Callable[[], None]) -> None:
    """Run *change* on a worker thread, once those asked for before are done. Call it from the GUI thread."""
    _queue().put(change)
