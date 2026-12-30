import os
import subprocess
import sys
import threading
import time
import numpy as np
import cloudpickle
import pytest
from multiprocessing import Pipe
from multiprocessing import shared_memory
from SciQLop.components.plotting.backend.remote import protocol as P
from SciQLop.components.plotting.backend.remote.protocol import unpack_arrays
import SciQLop.components.plotting.backend.remote.worker as worker_module
from SciQLop.components.plotting.backend.remote.worker import (
    serve, _coalesce, _WorkerState,
)


def _run_worker(conn):
    t = threading.Thread(target=serve, args=(conn,), daemon=True)
    t.start()
    return t


def test_request_returns_result_with_readable_arrays():
    main, worker = Pipe()
    _run_worker(worker)
    cb = lambda start, stop: (np.array([start, stop]), np.array([1.0, 2.0]))
    main.send((P.INSTALL, 1, cloudpickle.dumps(cb), 2, 1))
    main.send((P.REQUEST, 1, 1, 0.0, 10.0, {}))
    tag, ch, req, name, layout, arity = main.recv()
    assert (tag, ch, req, arity) == (P.RESULT, 1, 1, 2)
    shm = shared_memory.SharedMemory(name=name, track=False)
    x, y = unpack_arrays(shm.buf, layout)
    np.testing.assert_array_equal(x, [0.0, 10.0])
    np.testing.assert_array_equal(y, [1.0, 2.0])
    del x, y  # views pin the mapping: close() refuses while they live
    shm.close()
    main.send((P.SHUTDOWN,))


def test_callback_returning_none_yields_empty():
    main, worker = Pipe()
    _run_worker(worker)
    main.send((P.INSTALL, 1, cloudpickle.dumps(lambda s, e: None), 2, 1))
    main.send((P.REQUEST, 1, 7, 0.0, 1.0, {}))
    assert main.recv() == (P.EMPTY, 1, 7)
    main.send((P.SHUTDOWN,))


def test_callback_raising_yields_error_with_traceback():
    main, worker = Pipe()
    _run_worker(worker)
    def boom(s, e):
        raise ValueError("kaboom")
    main.send((P.INSTALL, 1, cloudpickle.dumps(boom), 2, 1))
    main.send((P.REQUEST, 1, 3, 0.0, 1.0, {}))
    tag, ch, req, tb = main.recv()
    assert (tag, ch, req) == (P.ERROR, 1, 3)
    assert "kaboom" in tb
    main.send((P.SHUTDOWN,))


def test_coalesce_keeps_latest_knobs_with_latest_request():
    state = _WorkerState()
    msgs = [
        (P.REQUEST, 1, 1, 0.0, 1.0, {"gain": 1.0}),
        (P.REQUEST, 1, 2, 0.0, 2.0, {"gain": 2.0}),
    ]
    latest = _coalesce(msgs, state, conn=None)
    assert latest == {1: (2, 0.0, 2.0, {"gain": 2.0})}


def test_two_channels_get_non_colliding_shm_segment_names():
    """Two channels on the same worker each get their own ShmPool
    (_WorkerState.pool(channel_id)); each pool's internal counter starts at
    0, so their first-ever segment must not collide on name within the
    shared worker process (same pid). Reproduces a real crash: two synced
    remote graphs on one worker both requesting data concurrently hit
    FileExistsError on shared_memory.SharedMemory(create=True) for the same
    name, which is unhandled in _reply and kills the whole worker."""
    state = _WorkerState()
    seg1 = state.pool(1).acquire(64)
    try:
        seg2 = state.pool(2).acquire(64)
        try:
            assert seg1.name != seg2.name
        finally:
            seg2.shm.close()
            seg2.shm.unlink()
    finally:
        seg1.shm.close()
        seg1.shm.unlink()


def test_serve_request_emits_tracing_zones(monkeypatch):
    zone_calls = []
    from contextlib import contextmanager

    @contextmanager
    def fake_zone(name, cat="", **kwargs):
        zone_calls.append(name)
        yield

    monkeypatch.setattr(worker_module.tracing, "zone", fake_zone)
    main, worker = Pipe()
    _run_worker(worker)
    cb = lambda start, stop: (np.array([start, stop]), np.array([1.0, 2.0]))
    main.send((P.INSTALL, 1, cloudpickle.dumps(cb), 2, 1))
    main.send((P.REQUEST, 1, 1, 0.0, 10.0, {}))
    main.recv()
    main.send((P.SHUTDOWN,))
    assert "worker._serve_request" in zone_calls
    assert "worker.callback" in zone_calls


def test_worker_applies_knobs_to_callback():
    main, worker = Pipe()
    _run_worker(worker)
    def scaled(start, stop, gain=1.0):
        return (np.array([start, stop]), np.array([1.0, 2.0]) * gain)
    main.send((P.INSTALL, 1, cloudpickle.dumps(scaled), 2, 1))
    main.send((P.REQUEST, 1, 1, 0.0, 10.0, {"gain": 3.0}))
    tag, ch, req, name, layout, arity = main.recv()
    assert (tag, ch, req, arity) == (P.RESULT, 1, 1, 2)
    shm = shared_memory.SharedMemory(name=name, track=False)
    x, y = unpack_arrays(shm.buf, layout)
    np.testing.assert_array_equal(y, [3.0, 6.0])
    del x, y
    shm.close()
    main.send((P.SHUTDOWN,))


def test_serve_exits_quietly_when_parent_closes_pipe_mid_reply():
    # Shutdown race reproduced from a real close: SciQLop tears down the pipe
    # while the worker is mid-request (e.g. having just parsed 64 e-Callisto
    # files), then conn.send() of the reply hits a pipe whose read end is
    # already gone -> BrokenPipeError. That used to propagate unhandled out of
    # serve()/_main() and dump a traceback to stderr on every close. The parent
    # going away is normal; the worker must stop serving quietly instead.
    class _PipeBrokenOnSend:
        def __init__(self, queued):
            self._q = list(queued)
        def recv(self):
            return self._q.pop(0)
        def poll(self, timeout=0):
            return bool(self._q)
        def send(self, msg):
            raise BrokenPipeError(32, "Broken pipe")

    conn = _PipeBrokenOnSend([
        (P.INSTALL, 1, cloudpickle.dumps(lambda s, e: None), 2, 1),
        (P.REQUEST, 1, 1, 0.0, 1.0, {}),
    ])
    serve(conn)  # must return cleanly, not raise BrokenPipeError


@pytest.mark.skipif(not os.path.isdir("/dev/shm"), reason="segments are files in /dev/shm on Linux only")
def test_the_sweep_leaves_the_segments_of_live_workers():
    from multiprocessing import shared_memory
    from SciQLop.components.plotting.backend.remote.worker import _stale_sweep
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    alive, stale = (shared_memory.SharedMemory(name=f"sciqlop_987_{pid}_1", create=True, size=8, track=False)
                    for pid in (os.getpid(), gone.pid))
    try:
        _stale_sweep()
        assert os.path.exists(f"/dev/shm/{alive.name}") and not os.path.exists(f"/dev/shm/{stale.name}")
    finally:
        alive.close()
        stale.close()
        alive.unlink()


class _Clock:
    """Callbacks that sleep, and what ran when."""

    def __init__(self, seconds):
        self.seconds, self.running, self.most, self.order = seconds, 0, 0, []
        self._lock = threading.Lock()

    def callback(self, name):
        def fetch(start, stop):
            with self._lock:
                self.running += 1
                self.most = max(self.most, self.running)
                self.order.append((name, stop))
            time.sleep(self.seconds)
            with self._lock:
                self.running -= 1
            return np.array([start, stop]), np.array([1.0, 2.0])
        return fetch


def _serving(monkeypatch, clock, parallel):
    """A worker holding one channel per limit in *parallel*, numbered from 1."""
    monkeypatch.setattr(worker_module.cloudpickle, "loads", clock.callback)
    main, worker = Pipe()
    thread = _run_worker(worker)
    for channel, limit in enumerate(parallel, 1):
        main.send((P.INSTALL, channel, channel, 2, limit))
    return main, thread


def _finish(main, thread):
    main.send((P.SHUTDOWN,))
    thread.join(5)
    assert not thread.is_alive()


@pytest.mark.parametrize("limit, most", [(4, 4), (1, 1)])
def test_as_many_requests_run_at_once_as_the_product_allows(monkeypatch, limit, most):
    clock = _Clock(0.15)
    main, thread = _serving(monkeypatch, clock, [limit] * 6)
    for channel in range(1, 7):
        main.send((P.REQUEST, channel, 1, 0.0, 1.0, {}))
    assert sorted(main.recv()[:3] for _ in range(6)) == [(P.RESULT, c, 1) for c in range(1, 7)]
    assert clock.most == most
    assert [name for name, _ in clock.order] == [1, 2, 3, 4, 5, 6]
    _finish(main, thread)


def test_a_product_that_did_not_ask_for_it_runs_alone(monkeypatch):
    clock = _Clock(0.1)
    main, thread = _serving(monkeypatch, clock, [4, 1, 4])
    for channel in (1, 2, 3):
        main.send((P.REQUEST, channel, 1, 0.0, 1.0, {}))
    assert [main.recv()[1] for _ in range(3)] == [1, 2, 3]
    assert clock.most == 1
    _finish(main, thread)


def test_a_panned_plot_runs_once_at_a_time_and_only_its_latest_request_waits(monkeypatch):
    clock = _Clock(0.2)
    main, thread = _serving(monkeypatch, clock, [2, 2, 2])
    main.send((P.REQUEST, 1, 1, 0.0, 1.0, {}))
    main.send((P.REQUEST, 2, 1, 0.0, 1.0, {}))
    time.sleep(0.05)
    for request in (2, 3, 4):
        main.send((P.REQUEST, 1, request, 0.0, float(request), {}))
    main.send((P.REQUEST, 3, 1, 0.0, 1.0, {}))
    replies = [main.recv()[1:3] for _ in range(4)]
    assert replies.index((1, 1)) < replies.index((1, 4))
    assert sorted(replies) == [(1, 1), (1, 4), (2, 1), (3, 1)]
    assert sorted(clock.order[2:]) == [(1, 4.0), (3, 1.0)]
    _finish(main, thread)


def test_a_plot_removed_during_its_request_gets_no_reply(monkeypatch):
    clock = _Clock(0.2)
    main, thread = _serving(monkeypatch, clock, [2, 2])
    main.send((P.REQUEST, 1, 1, 0.0, 1.0, {}))
    time.sleep(0.05)
    main.send((P.RELEASE, 1))
    main.send((P.REQUEST, 2, 1, 0.0, 1.0, {}))
    assert main.recv()[:3] == (P.RESULT, 2, 1)
    assert not main.poll(0.1)
    _finish(main, thread)


def test_stopping_does_not_wait_for_a_parallel_request(monkeypatch):
    main, thread = _serving(monkeypatch, _Clock(3), [2])
    main.send((P.REQUEST, 1, 1, 0.0, 1.0, {}))
    time.sleep(0.05)
    started = time.monotonic()
    _finish(main, thread)
    assert time.monotonic() - started < 1
