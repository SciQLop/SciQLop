import types

import numpy as np
import pytest

from SciQLop.core import memory_watch
from SciQLop.core.memory_watch import MemoryState, MemoryWatch, largest_variables

GB = 1024 ** 3


def _state(available_gb, total_gb=16, process_gb=4):
    return MemoryState(process=int(process_gb * GB), available=int(available_gb * GB), total=int(total_gb * GB))


@pytest.mark.parametrize("available_gb, low", [(8, False), (2, False), (1.4, True), (0.2, True)])
def test_memory_is_low_under_a_tenth_of_the_total_or_one_and_a_half_gigabytes(available_gb, low):
    assert _state(available_gb).low is low


def test_on_a_big_machine_a_tenth_of_the_memory_is_the_threshold():
    assert _state(10, total_gb=128).low
    assert not _state(14, total_gb=128).low


def test_each_one_hears_once_each_time_memory_runs_low():
    watch, heard = MemoryWatch(), None
    news = []
    for available in (8, 1, 0.9, 1.6, 1, 4, 1):  # 1.6 GB: above the threshold, not back yet
        watch.check(_state(available))
        if watch.unheard(heard):
            heard = watch.heard
            news.append(watch.message)
    assert len(news) == 2
    assert "1.0 GB of 16.0 GB left" in news[0]
    assert not watch.unheard(heard)


def test_the_message_names_the_largest_kernel_variables():
    namespace = {"spectra": np.zeros((1000, 1000)), "small": np.zeros(10)}
    message = memory_watch.describe(_state(1), largest_variables(namespace))
    assert "spectra (7.6 MB)" in message
    assert message.index("spectra") < message.index("small")


def test_largest_variables_sizes_arrays_frames_and_lists_of_arrays():
    import pandas as pd
    namespace = {
        "array": np.zeros(1_000_000),  # 8 MB
        "frame": pd.DataFrame({"a": np.zeros(500_000)}),  # 4 MB + index
        "spectra": [np.zeros(1000) for _ in range(3000)],  # 24 MB
        "text": "hello",
    }
    sizes = dict(largest_variables(namespace))
    assert list(sizes) == ["spectra", "array", "frame", "text"]
    assert sizes["spectra"] == pytest.approx(24e6, rel=0.05)
    assert sizes["array"] == 8_000_000


def test_largest_variables_leaves_out_modules_private_names_and_ipython_history():
    namespace = {"np": np, "_hidden": np.zeros(100), "Out": {1: np.zeros(100)}, "In": ["x"],
                 "x": np.zeros(10), "mod": types.ModuleType("m")}
    assert [name for name, _ in largest_variables(namespace)] == ["x"]


def test_a_variable_whose_size_cannot_be_read_still_counts():
    class Odd:
        @property
        def nbytes(self):
            raise RuntimeError("no")

    assert [name for name, _ in largest_variables({"odd": Odd()})] == ["odd"]


def test_the_watch_reads_the_real_memory_of_this_process():
    state = memory_watch.memory_state()
    assert 0 < state.process < state.total
    assert 0 < state.available <= state.total


class _Recorder:
    def __init__(self):
        self.lines = []

    def info(self, message):
        self.lines.append(message)

    warning = error = info


def test_the_watch_logs_memory_now_and_then_so_a_crash_report_shows_how_it_grew(monkeypatch):
    recorder = _Recorder()
    monkeypatch.setattr(memory_watch, "log", recorder)
    watch = MemoryWatch(log_every_s=3600)
    watch.check(_state(8))
    watch.check(_state(7))
    assert recorder.lines == ["Memory: SciQLop uses 4.0 GB; 8.0 GB of 16.0 GB left on this computer."]


def test_each_time_memory_runs_low_is_a_new_episode_with_its_message():
    watch = MemoryWatch(namespace=lambda: {"spectra": np.zeros(1000)})
    for available in (1, 4, 1):
        watch.check(_state(available))
    assert watch.episode == 2
    assert "spectra" in watch.message
