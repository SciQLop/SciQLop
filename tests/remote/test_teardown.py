import cloudpickle
import numpy as np
import pytest
from SciQLop.components.plotting.backend.remote.worker_handle import RemoteWorker
from SciQLop.components.plotting.backend.remote.channel import RemoteChannel


class _Pipe:
    def set_data(self, *views):
        pass


def _src(s, e):
    return (np.array([s, e]), np.array([1.0, 2.0]))


def test_dispose_releases_without_touching_graph(qtbot):
    worker = RemoteWorker(plugin_key="t")
    worker.start()
    try:
        ch = RemoteChannel(pipeline=_Pipe(), channel_id=1, transport=worker)
        worker.register_channel(ch)
        worker.install(1, cloudpickle.dumps(_src), 2)
        ch.on_data_requested_values(0.0, 1.0)
        ch.dispose()                       # must not raise
        assert 1 not in worker._channels
    finally:
        worker.shutdown()


def _worker_running(monkeypatch, code):
    """A worker whose process runs *code* in place of the real one."""
    import sys
    from SciQLop.components.plotting.backend.remote import worker_handle as wh
    real_popen = wh.subprocess.Popen
    monkeypatch.setattr(wh.subprocess, "Popen",
                        lambda args, **kwargs: real_popen([sys.executable, "-c", code], **kwargs))
    return wh.RemoteWorker(plugin_key="t")


class _Channel:
    channel_id = 1

    def __init__(self):
        self.errors = []

    def on_error(self, req_id, message):
        self.errors.append((req_id, message))


def test_starting_does_not_wait_for_the_process(monkeypatch, qtbot):
    import time
    worker = _worker_running(monkeypatch, "import time; time.sleep(30)")
    started = time.monotonic()
    worker.start()
    worker.send_request(1, 1, 0.0, 1.0, {})
    assert time.monotonic() - started < 0.5
    worker._proc.kill()
    qtbot.waitUntil(lambda: worker._proc is None, timeout=5000)


def test_a_process_that_dies_while_starting_is_said_on_its_plots(monkeypatch, qtbot):
    worker, channel = _worker_running(monkeypatch, "raise SystemExit(3)"), _Channel()
    worker.start()
    worker.register_channel(channel)
    worker.send_request(1, 4, 0.0, 1.0, {})
    qtbot.waitUntil(lambda: bool(channel.errors), timeout=5000)
    [(request, message)] = channel.errors
    assert request == 4 and "has stopped" in message
    assert worker._proc is None


def test_requests_pending_or_made_after_the_process_died_end_with_an_error(qtbot):
    worker, channel = RemoteWorker(plugin_key="t"), _Channel()
    worker.start()
    worker.register_channel(channel)
    worker._proc.kill()
    worker._proc.wait()
    worker.send_request(1, 1, 0.0, 1.0, {})
    qtbot.waitUntil(lambda: [r for r, _ in channel.errors] == [1], timeout=5000)
    worker.send_request(1, 2, 0.0, 1.0, {})
    qtbot.waitUntil(lambda: [r for r, _ in channel.errors] == [1, 2], timeout=5000)
    assert "stopped" in channel.errors[-1][1]


def test_worker_death_is_survived(qtbot):
    worker = RemoteWorker(plugin_key="t")
    worker.start()
    worker._proc.kill()                    # hard kill mid-life
    worker._proc.wait()
    worker._on_readable()                  # next readable event sees EOF; must not raise
    assert worker._proc is None
