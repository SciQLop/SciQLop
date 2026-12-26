"""SCIQLOP_STARTUP_TIMINGS=1 prints how long each startup phase took and every stall of the GUI thread
after the window shows, with where it was: what to ask for when startup feels slow on someone's machine."""
import re
import sys
import time

from SciQLop.core import startup_timing


def test_nothing_is_printed_without_the_variable(monkeypatch, capsys):
    monkeypatch.delenv(startup_timing.ENV, raising=False)
    with startup_timing.phase("plugins"):
        pass
    assert capsys.readouterr().err == ""


def test_a_phase_says_how_long_it_took(monkeypatch, capsys):
    monkeypatch.setenv(startup_timing.ENV, "1")
    with startup_timing.phase("plugins"):
        time.sleep(0.05)
    [line] = capsys.readouterr().err.splitlines()
    took = re.match(r"\[startup\] plugins: ([0-9.]+)s \(.*s from start", line)
    assert took and float(took[1]) >= 0.05


def test_a_phase_says_how_much_memory_it_took(monkeypatch, capsys):
    """Memory after startup differs between machines too: each phase says what the process holds."""
    monkeypatch.setenv(startup_timing.ENV, "1")
    with startup_timing.phase("plugins"):
        kept = bytearray(200 * 1024 ** 2)
        kept[::4096] = b"x" * len(kept[::4096])  # touched, so resident
    [line] = capsys.readouterr().err.splitlines()
    total, grown = map(int, re.search(r", (\d+) MB, \+(\d+) MB\)$", line).groups())
    assert grown >= 190 and total >= grown
    del kept


def test_a_mark_says_how_much_memory_the_process_holds(monkeypatch, capsys):
    monkeypatch.setenv(startup_timing.ENV, "1")
    startup_timing.mark("window shown")
    [line] = capsys.readouterr().err.splitlines()
    assert re.fullmatch(r"\[startup\] window shown \(\d+\.\d\ds from start, \d+ MB\)", line)


def test_the_launcher_times_its_phases_without_psutil(monkeypatch, capsys):
    """The installed launcher has none of the application's packages: a phase there failed the whole start."""
    monkeypatch.setitem(sys.modules, "psutil", None)
    monkeypatch.setenv(startup_timing.ENV, "1")
    with startup_timing.phase("workspace uv sync"):
        pass
    startup_timing.mark("ready")
    synced, ready = capsys.readouterr().err.splitlines()
    assert re.fullmatch(r"\[startup\] workspace uv sync: \d+\.\d\ds \(\d+\.\d\ds from start\)", synced)
    assert re.fullmatch(r"\[startup\] ready \(\d+\.\d\ds from start\)", ready)


def test_a_gui_stall_after_show_is_reported_with_where_it_was(monkeypatch, capsys, qtbot, qapp):
    from PySide6.QtCore import QTimer
    monkeypatch.setenv(startup_timing.ENV, "1")
    watch = startup_timing.watch_gui(seconds=5)

    def stall_the_gui_thread():
        time.sleep(1)  # long enough to outweigh what earlier tests left for Qt to do

    QTimer.singleShot(100, stall_the_gui_thread)
    qtbot.waitUntil(lambda: any(stall >= 1 for stall in watch.stalls), timeout=5000)
    watch.stop()
    err = capsys.readouterr().err
    assert "[startup] GUI blocked" in err and "stall_the_gui_thread" in err
