"""Watches the computer's memory, so running out is told before it happens.

A failed allocation ends the whole process at once (Rust aborts, Windows reports 0xC0000409),
with no Python stack left behind.
"""
from __future__ import annotations

import itertools
import sys
import time
import types
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

import psutil

from SciQLop.components import sciqlop_logging

log = sciqlop_logging.getLogger(__name__)

_LOW_FRACTION = 0.10
_LOW_FLOOR = int(1.5 * 1024 ** 3)
_BACK_FACTOR = 2  # memory is back once twice the threshold is free: no notice per wobble
_HIDDEN = {"In", "Out", "exit", "quit", "get_ipython", "open"}
_SAMPLED_ITEMS = 1000
_LOG_EVERY_S = 300  # the session log shows how memory grew before a crash


@dataclass(frozen=True)
class MemoryState:
    process: int
    available: int
    total: int

    @property
    def threshold(self) -> int:
        return max(int(self.total * _LOW_FRACTION), _LOW_FLOOR)

    @property
    def low(self) -> bool:
        return self.available < self.threshold

    @property
    def back(self) -> bool:
        return self.available > self.threshold * _BACK_FACTOR


# simplify: physical memory left, not Windows' commit limit (RAM + page file), which is what
# a failed allocation actually hits. It runs out first, so it warns early, never late.
def memory_state() -> MemoryState:
    system = psutil.virtual_memory()
    return MemoryState(process=psutil.Process().memory_info().rss, available=system.available,
                       total=system.total)


def size_text(size: int) -> str:
    for unit, scale in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("kB", 1024)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size} B"


def summary(state: MemoryState) -> str:
    return (f"SciQLop uses {size_text(state.process)}; {size_text(state.available)} of "
            f"{size_text(state.total)} left on this computer.")


def describe(state: MemoryState, largest: list[tuple[str, int]]) -> str:
    if not largest:
        return summary(state)
    variables = ", ".join(f"{name} ({size_text(size)})" for name, size in largest)
    return f"{summary(state)} Largest kernel variables: {variables}."


def largest_variables(namespace: Mapping, count: int = 5) -> list[tuple[str, int]]:
    sizes = [(name, _size_of(value)) for name, value in list(namespace.items()) if _is_user_variable(name, value)]
    return sorted(sizes, key=lambda item: item[1], reverse=True)[:count]


def _is_user_variable(name: str, value) -> bool:
    return not (name.startswith("_") or name in _HIDDEN or isinstance(value, types.ModuleType))


def _size_of(value) -> int:
    try:
        return _measured(value)
    except Exception:
        return sys.getsizeof(value, 0)


def _measured(value) -> int:
    nbytes = getattr(value, "nbytes", None)  # numpy, SpeasyVariable, xarray, pandas Series
    if isinstance(nbytes, int):
        return nbytes
    memory_usage = getattr(value, "memory_usage", None)  # pandas DataFrame
    if callable(memory_usage):
        return int(memory_usage(index=True).sum())
    if isinstance(value, dict):
        return sys.getsizeof(value) + _items_size(value.values(), len(value))
    if isinstance(value, (list, tuple)):
        return sys.getsizeof(value) + _items_size(value, len(value))
    return sys.getsizeof(value)


# simplify: a container's size is guessed from its first items; one of 2 million spectra
# would otherwise take seconds to measure. Mixed containers are guessed wrong, rarely.
def _items_size(items: Iterable, length: int) -> int:
    sample = list(itertools.islice(items, _SAMPLED_ITEMS))
    if not sample:
        return 0
    return sum(_size_of(item) for item in sample) * length // len(sample)


class MemoryWatch:
    """Knows whether memory is low and how many times it ran low. Whoever tells the user or an
    agent keeps `heard` and asks `unheard`, so each hears of each time once, when it next looks."""

    def __init__(self, namespace: Callable[[], Mapping] = dict, log_every_s: float = _LOG_EVERY_S):
        self._namespace = namespace
        self._log_every_s = log_every_s
        self._next_log = 0.0
        self.low = False
        self.episode = 0
        self.message = ""

    @property
    def heard(self) -> tuple:
        return self, self.episode

    def unheard(self, heard: tuple) -> bool:
        return self.low and heard != self.heard

    def check(self, state: MemoryState) -> None:
        self._log_now_and_then(state)
        if self.low and state.back:
            self.low = False
            log.info(f"Memory is back: {summary(state)}")
        elif not self.low and state.low:
            self.low, self.episode = True, self.episode + 1
            self.message = describe(state, largest_variables(self._namespace()))
            log.warning(f"Memory is running low: {self.message}")

    def _log_now_and_then(self, state: MemoryState) -> None:
        if time.monotonic() >= self._next_log:
            self._next_log = time.monotonic() + self._log_every_s
            log.info(f"Memory: {summary(state)}")


def _kernel_namespace() -> Mapping:
    try:
        from SciQLop.components.workspaces import workspaces_manager_instance
        kernel = getattr(workspaces_manager_instance(), "_kernel_manager", None)
        return kernel.shell.user_ns if kernel is not None else {}
    except Exception:
        return {}


WATCH = MemoryWatch(namespace=_kernel_namespace)
