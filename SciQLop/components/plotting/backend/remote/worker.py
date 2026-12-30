"""Out-of-process data-source worker.

One loop: install cloudpickled callables, coalesce requests (keep only the
latest per channel), compute (in threads for the products that allow several
requests at once), write results into a per-channel
ShmPool segment, reply with the handle. Segments are reclaimed on FREE.

Security note: the cloudpickle blob originates from the same SciQLop process
over a private pipe (single trust domain); see the design spec's pickle trust
boundary section. No untrusted pickle data is ever loaded here."""
from __future__ import annotations

import os
import sys
import threading
import traceback
from multiprocessing import Pipe
from multiprocessing.connection import Connection, wait
from queue import SimpleQueue
from typing import Dict, Iterable, Mapping, Optional

import cloudpickle

from SciQLop.core import tracing
from . import protocol as P
from .protocol import pack_arrays, total_nbytes
from .reduction import ensure_overlaps_request, reduce_result
from .shm_pool import ShmPool


def _is_alive(pid: str) -> bool:
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _stale_sweep(prefix: str = "sciqlop") -> None:
    """Best-effort removal of leaked segments from a previously hard-killed
    worker (same prefix, dead pid): other workers of this SciQLop or of
    another one are using theirs. Safe to skip if /dev/shm is unavailable."""
    import glob
    base = "/dev/shm"
    if not os.path.isdir(base):
        return
    for path in glob.glob(os.path.join(base, f"{prefix}_*")):
        try:
            if _is_alive(path.rsplit("_", 2)[1]):
                continue
            from multiprocessing import shared_memory
            shm = shared_memory.SharedMemory(name=os.path.basename(path), track=False)
            try:
                shm.unlink()
            finally:
                shm.close()
        except Exception:
            pass


class _WorkerState:
    def __init__(self):
        self.callables: Dict[int, object] = {}
        self.arity: Dict[int, int] = {}
        self.parallel: Dict[int, int] = {}
        self.pools: Dict[int, ShmPool] = {}

    def pool(self, channel_id: int) -> ShmPool:
        if channel_id not in self.pools:
            self.pools[channel_id] = ShmPool(name_prefix=f"sciqlop_{channel_id}")
        return self.pools[channel_id]

    def release(self, channel_id: int) -> None:
        self.callables.pop(channel_id, None)
        self.arity.pop(channel_id, None)
        self.parallel.pop(channel_id, None)
        pool = self.pools.pop(channel_id, None)
        if pool is not None:
            pool.unlink_all()


def _drain(conn, first):
    """Return messages = first + everything already queued, without blocking."""
    msgs = [first]
    while conn.poll(0):
        msgs.append(conn.recv())
    return msgs


def _coalesce(msgs, state, conn) -> Dict[int, tuple]:
    """Apply INSTALL/FREE/RELEASE immediately; keep only the latest REQUEST
    per channel. Returns {channel_id: (req_id, start, stop, knobs)}."""
    latest: Dict[int, tuple] = {}
    for m in msgs:
        tag = m[0]
        if tag == P.INSTALL:
            _, ch, blob, arity, parallel = m
            state.callables[ch] = cloudpickle.loads(blob)
            state.arity[ch] = arity
            state.parallel[ch] = parallel
        elif tag == P.FREE:
            _, ch, name = m
            if ch in state.pools:
                state.pools[ch].mark_reusable(name)
        elif tag == P.REQUEST:
            _, ch, req, start, stop, knobs = m
            latest[ch] = (req, start, stop, knobs)
        elif tag == P.RELEASE:
            _, ch = m
            state.release(ch)
            latest.pop(ch, None)
    return latest


def _compute(callback, arity, channel_id, req_id, start, stop, knobs) -> tuple:
    """(arrays or None, traceback or None)"""
    with tracing.zone("worker._serve_request", cat="remote", channel=channel_id, req=req_id):
        try:
            with tracing.zone("worker.callback", cat="remote"):
                result = callback(start, stop, **knobs)
            arrays = None if result is None else reduce_result(result, arity)
            if arrays is not None:
                ensure_overlaps_request(arrays[0], start, stop)
            return arrays, None
        except Exception:
            return None, traceback.format_exc()


def _reply(conn, state, channel_id, req_id, arrays, error) -> None:
    if channel_id not in state.callables:   # released while it was computed
        return
    if error is not None:
        conn.send((P.ERROR, channel_id, req_id, error))
    elif arrays is None:
        conn.send((P.EMPTY, channel_id, req_id))
    else:
        seg = state.pool(channel_id).acquire(total_nbytes(arrays))
        layout = pack_arrays(seg.buf, arrays)
        conn.send((P.RESULT, channel_id, req_id, seg.name, layout, state.arity[channel_id]))


def next_to_start(waiting: Iterable[int], running: Mapping[int, int], limits: Mapping[int, int]) -> Optional[int]:
    """The oldest waiting channel, if it may start next to what runs: nobody
    overtakes it, and no running product sees more requests at once than it
    asked for. A channel whose own request still runs is passed over."""
    channel = next((c for c in waiting if c not in running), None)
    if channel is None or len(running) >= min([limits[channel], *running.values()]):
        return None
    return channel


class _Requests:
    """What waits and what runs. Only this thread touches the pipe and the
    shared memory: a parallel request's thread hands its result over."""

    def __init__(self, conn, state):
        self._conn, self._state = conn, state
        self._waiting: Dict[int, tuple] = {}   # oldest first; a newer request keeps its channel's turn
        self._running: Dict[int, int] = {}     # channel -> its limit
        self._done: SimpleQueue = SimpleQueue()
        self._wake_r, self._wake_w = Pipe(duplex=False)

    def add(self, latest: Dict[int, tuple]) -> None:
        self._waiting.update(latest)
        for channel in [c for c in self._waiting if c not in self._state.callables]:
            del self._waiting[channel]

    def wait_for_messages(self) -> list:
        if self._running:
            wait([self._conn, self._wake_r])
        if (self._running or self._waiting) and not self._conn.poll(0):
            return []
        return _drain(self._conn, self._conn.recv())

    def deliver(self) -> None:
        while self._wake_r.poll(0):
            self._wake_r.recv_bytes()
            channel, *outcome = self._done.get()
            del self._running[channel]
            _reply(self._conn, self._state, channel, *outcome)

    def start(self) -> None:
        while (channel := next_to_start(self._waiting, self._running, self._state.parallel)) is not None:
            req_id, *args = self._waiting.pop(channel)
            job = (self._state.callables[channel], self._state.arity[channel], channel, req_id, *args)
            if self._state.parallel[channel] == 1:
                # Here and not in a thread: such a callback may hold what is bound to its thread (sqlite...).
                _reply(self._conn, self._state, channel, req_id, *_compute(*job))
                return   # what came meanwhile may replace what waits
            self._running[channel] = self._state.parallel[channel]
            # A daemon: stopping does not wait for a download.
            threading.Thread(target=self._run, args=job, daemon=True).start()

    def _run(self, callback, arity, channel, req_id, *args) -> None:
        self._done.put((channel, req_id, *_compute(callback, arity, channel, req_id, *args)))
        self._wake_w.send_bytes(b"1")


def serve(conn) -> None:
    state = _WorkerState()
    requests = _Requests(conn, state)
    try:
        while True:
            msgs = requests.wait_for_messages()
            if any(m[0] == P.SHUTDOWN for m in msgs):
                break
            requests.add(_coalesce(msgs, state, conn))
            requests.deliver()
            requests.start()
    except (EOFError, ConnectionError):
        # The parent closed the pipe (normal SciQLop shutdown) while we were
        # mid-request; there is nothing left to reply to. Stop serving quietly
        # instead of letting a BrokenPipeError dump a traceback on every close.
        pass
    finally:
        for ch in list(state.pools):
            state.release(ch)


def _main() -> None:
    trace_path = sys.stdin.buffer.read().decode("utf-8")
    _stale_sweep()
    if trace_path:
        tracing.enable(trace_path)
    try:
        with Connection(int(sys.argv[1])) as conn:
            serve(conn)
    finally:
        if trace_path:
            tracing.flush()
            tracing.disable()


if __name__ == "__main__":
    _main()
