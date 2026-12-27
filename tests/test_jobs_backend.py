"""JobsBackend needs a QApplication (QObject/Signal), so tests take qtbot."""
import os
import subprocess
import time
from concurrent.futures import CancelledError
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest


def _add(a, b):
    return a + b


def _boom():
    raise ValueError("kaboom")


class _FakeCancelledFuture:
    """Stand-in for a concurrent.futures.Future that ProcessPoolExecutor
    cancelled before it started running: cancelled()/done() are both True,
    and exception() raises CancelledError rather than returning it."""

    def cancelled(self):
        return True

    def done(self):
        return True

    def exception(self):
        raise CancelledError()


@pytest.fixture
def function_backend(qtbot, tmp_path):
    from SciQLop.components.jobs.backend.jobs_backend import JobsBackend
    backend = JobsBackend(workspace_dir_getter=lambda: str(tmp_path))
    yield backend
    backend._executor.shutdown(wait=True, cancel_futures=True)


def _backend(qtbot, tmp_path):
    from SciQLop.components.jobs.backend.jobs_backend import JobsBackend
    return JobsBackend(workspace_dir_getter=lambda: str(tmp_path))


def test_submit_job_launches_detached_and_persists_record(qtbot, tmp_path, monkeypatch):
    backend = _backend(qtbot, tmp_path)
    captured = {}

    class _FakeProc:
        pid = 4242

    def _fake_popen(argv, start_new_session=None, stdin=None):
        captured["argv"] = argv
        captured["start_new_session"] = start_new_session
        captured["stdin"] = stdin
        return _FakeProc()

    monkeypatch.setattr("subprocess.Popen", _fake_popen)
    job_id = backend.submit_job("python build.py", "11-year build")

    assert captured["start_new_session"] is True
    assert captured["stdin"] is not None  # DEVNULL, not inherited
    assert argv_is_sh_c_wrapping(captured["argv"], "python build.py")

    record_path = tmp_path / ".sciqlop-jobs" / f"{job_id}.toml"
    assert record_path.exists()

    from SciQLop.components.jobs.backend.job_record import Job
    loaded = Job.load(record_path)
    assert loaded.pid == 4242
    assert loaded.name == "11-year build"
    assert loaded.command == "python build.py"


def argv_is_sh_c_wrapping(argv, command):
    return argv[0] == "/bin/sh" and argv[1] == "-c" and command in argv[2]


def test_submit_job_emits_job_added(qtbot, tmp_path, monkeypatch):
    backend = _backend(qtbot, tmp_path)
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: MagicMock(pid=1))
    with qtbot.waitSignal(backend.job_added, timeout=1000) as blocker:
        job_id = backend.submit_job("echo hi", "greet")
    assert blocker.args == [job_id]


def test_job_status_reports_running_then_done(qtbot, tmp_path, monkeypatch):
    backend = _backend(qtbot, tmp_path)
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: MagicMock(pid=os.getpid()))
    job_id = backend.submit_job("echo hi", "greet")

    status = backend.job_status(job_id)
    assert status["status"] == "running"
    assert status["id"] == job_id
    assert status["name"] == "greet"

    jobs_dir = tmp_path / ".sciqlop-jobs"
    (jobs_dir / f"{job_id}.exit").write_text("0")
    status2 = backend.job_status(job_id)
    assert status2["status"] == "done"
    assert status2["exit_code"] == 0


def test_job_status_emits_job_status_changed_on_transition(qtbot, tmp_path, monkeypatch):
    backend = _backend(qtbot, tmp_path)
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: MagicMock(pid=os.getpid()))
    job_id = backend.submit_job("echo hi", "greet")
    backend.job_status(job_id)  # first call establishes "running" baseline

    jobs_dir = tmp_path / ".sciqlop-jobs"
    (jobs_dir / f"{job_id}.exit").write_text("0")
    with qtbot.waitSignal(backend.job_status_changed, timeout=1000) as blocker:
        backend.job_status(job_id)
    assert blocker.args == [job_id, "done"]


def test_list_jobs_returns_every_known_job(qtbot, tmp_path, monkeypatch):
    backend = _backend(qtbot, tmp_path)
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: MagicMock(pid=os.getpid()))
    id_a = backend.submit_job("echo a", "job-a")
    id_b = backend.submit_job("echo b", "job-b")
    ids = {j["id"] for j in backend.list_jobs()}
    assert ids == {id_a, id_b}


def _wait_for_the_log(tmp_path, job_id, text):
    log = tmp_path / ".sciqlop-jobs" / f"{job_id}.log"
    deadline = time.monotonic() + 5.0
    while text not in (log.read_text() if log.exists() else "") and time.monotonic() < deadline:
        time.sleep(0.02)
    return log.read_text()


def _is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_cancel_stops_the_program_the_job_started(qtbot, tmp_path):
    """Only the shell around the command was stopped; the program itself kept running."""
    backend = _backend(qtbot, tmp_path)
    job_id = backend.submit_job("sleep 60 & echo $!; wait", "long job")
    program = int(_wait_for_the_log(tmp_path, job_id, "\n"))
    assert _is_running(program)
    backend.cancel_job(job_id)
    qtbot.waitUntil(lambda: not _is_running(program), timeout=5000)
    assert backend.job_status(job_id)["status"] == "cancelled"


def test_a_cancelled_job_is_still_cancelled_in_the_next_session(qtbot, tmp_path):
    backend = _backend(qtbot, tmp_path)
    job_id = backend.submit_job("sleep 60", "long job")
    backend.cancel_job(job_id)
    qtbot.waitUntil(lambda: backend.job_status(job_id)["status"] == "cancelled", timeout=5000)
    assert _backend(qtbot, tmp_path).job_status(job_id)["status"] == "cancelled"


def test_a_job_that_refuses_to_stop_is_still_running(qtbot, tmp_path):
    backend = _backend(qtbot, tmp_path)
    job_id = backend.submit_job("trap '' TERM; echo ready; sleep 60", "stubborn job")
    _wait_for_the_log(tmp_path, job_id, "ready")
    backend.cancel_job(job_id)
    try:
        assert backend.job_status(job_id)["status"] == "running"
    finally:
        os.killpg(backend._jobs[job_id].pid, 9)


def test_cancelling_a_finished_job_changes_nothing(qtbot, tmp_path, monkeypatch):
    backend = _backend(qtbot, tmp_path)
    job_id = backend.submit_job("true", "short job")
    qtbot.waitUntil(lambda: backend.job_status(job_id)["status"] == "done", timeout=5000)
    monkeypatch.setattr("os.killpg", lambda *_: pytest.fail("the number may belong to another program by now"))
    backend.cancel_job(job_id)
    assert backend.job_status(job_id)["status"] == "done"


def test_a_job_killed_from_outside_is_not_running(qtbot, tmp_path):
    """A stopped shell stays in the process table until its parent, SciQLop, asks how it ended."""
    backend = _backend(qtbot, tmp_path)
    job_id = backend.submit_job("sleep 60", "long job")
    os.killpg(backend._jobs[job_id].pid, 9)
    qtbot.waitUntil(lambda: backend.job_status(job_id)["status"] == "crashed", timeout=5000)


def test_reconciliation_loads_existing_records_on_construction(qtbot, tmp_path, monkeypatch):
    from SciQLop.components.jobs.backend.job_record import Job
    jobs_dir = tmp_path / ".sciqlop-jobs"
    jobs_dir.mkdir()
    j = Job(id="existing1", name="prior session job", command="echo x", pid=os.getpid(),
           log_path=str(jobs_dir / "existing1.log"),
           marker_path=str(jobs_dir / "existing1.exit"), submitted_at="2026-07-01T00:00:00")
    j.save(jobs_dir / "existing1.toml")

    backend = _backend(qtbot, tmp_path)
    ids = {job["id"] for job in backend.list_jobs()}
    assert "existing1" in ids


def _record(tmp_path, pid, submitted_at="2026-07-01T00:00:00", elsewhere=None):
    """A job left by an earlier session, whose end was never written."""
    from SciQLop.components.jobs.backend.job_record import Job
    folder = tmp_path / ".sciqlop-jobs"
    folder.mkdir(exist_ok=True)
    written_to = elsewhere or folder
    Job(id="old", name="old job", command="sleep 60", pid=pid, log_path=str(written_to / "old.log"),
        marker_path=str(written_to / "old.exit"), submitted_at=submitted_at).save(folder / "old.toml")


@pytest.fixture
def another_program():
    program = subprocess.Popen(["sleep", "60"], start_new_session=True)
    yield program
    program.kill()
    program.wait()


def test_an_old_job_whose_number_now_belongs_to_another_program_is_over(qtbot, tmp_path, another_program):
    """After a restart of the computer the numbers are given out again: cancelling stopped a stranger."""
    _record(tmp_path, another_program.pid)
    backend = _backend(qtbot, tmp_path)
    assert backend.job_status("old")["status"] == "crashed"
    backend.cancel_job("old")
    with pytest.raises(subprocess.TimeoutExpired):
        another_program.wait(timeout=0.5)


def test_a_job_of_the_previous_session_can_still_be_cancelled(qtbot, tmp_path):
    job_id = (first := _backend(qtbot, tmp_path)).submit_job("sleep 60", "long job")
    backend = _backend(qtbot, tmp_path)
    assert backend.job_status(job_id)["status"] == "running"
    backend.cancel_job(job_id)
    qtbot.waitUntil(lambda: first.job_status(job_id)["status"] == "cancelled", timeout=5000)


@pytest.mark.parametrize("pid", [0, 1, -1])
def test_a_record_with_a_number_no_job_can_have_is_over(qtbot, tmp_path, monkeypatch, pid):
    _record(tmp_path, pid)
    monkeypatch.setattr("os.killpg", lambda *_: pytest.fail("0 is SciQLop's own group"))
    backend = _backend(qtbot, tmp_path)
    backend.cancel_job("old")
    assert backend.job_status("old")["status"] == "crashed"


def test_a_job_s_files_are_the_ones_beside_its_record(qtbot, tmp_path):
    """A workspace that was moved, or received from someone, names files of another place."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "old.exit").write_text("0")
    _record(tmp_path, 2**30, elsewhere=elsewhere)
    (tmp_path / ".sciqlop-jobs" / "old.exit").write_text("3")
    assert _backend(qtbot, tmp_path).job_status("old")["exit_code"] == 3


def test_no_workspace_raises_runtime_error(qtbot):
    from SciQLop.components.jobs.backend.jobs_backend import JobsBackend

    def _no_workspace():
        raise RuntimeError("no active workspace")

    backend = JobsBackend(workspace_dir_getter=_no_workspace)
    import pytest
    with pytest.raises(RuntimeError, match="no active workspace"):
        backend.submit_job("echo hi", "x")


def test_real_detached_subprocess_writes_marker_and_log(qtbot, tmp_path):
    """The one test touching a real OS process: confirms the wrapper script
    actually detaches, writes the log, and writes the exit-code marker."""
    backend = _backend(qtbot, tmp_path)
    job_id = backend.submit_job("sh -c 'echo hello; exit 3'", "real job")

    deadline = time.monotonic() + 5.0
    status = backend.job_status(job_id)
    while status["status"] != "done" and time.monotonic() < deadline:
        time.sleep(0.1)
        status = backend.job_status(job_id)

    assert status["status"] == "done"
    assert status["exit_code"] == 3
    log_path = Path(tmp_path / ".sciqlop-jobs" / f"{job_id}.log")
    assert "hello" in log_path.read_text()


def test_submit_job_workspace_dir_with_space_in_path(qtbot, tmp_path):
    space_dir = tmp_path / "my workspace"
    space_dir.mkdir()
    backend_module = __import__("SciQLop.components.jobs.backend.jobs_backend", fromlist=["JobsBackend"])
    backend = backend_module.JobsBackend(workspace_dir_getter=lambda: str(space_dir))
    job_id = backend.submit_job("sh -c 'echo hello; exit 0'", "space test")

    deadline = time.monotonic() + 5.0
    status = backend.job_status(job_id)
    while status["status"] != "done" and time.monotonic() < deadline:
        time.sleep(0.1)
        status = backend.job_status(job_id)

    assert status["status"] == "done"
    assert status["exit_code"] == 0


def test_singleton_constructed_on_main_thread_even_when_called_from_worker(qtbot, tmp_path, monkeypatch):
    """Deviation from the prescribed test: `on_main_thread` only marshals once
    `init_invoker()` has been called (e.g. by the real KernelManager at
    startup); before that it just runs `func` directly, assuming the caller
    is already on the main thread. A plain `t.join()` with no invoker
    installed therefore can't prove anything about thread affinity here.

    To faithfully exercise the fix, this test installs a real cross-thread
    invoker (a QObject signal wired with Qt.BlockingQueuedConnection, the
    same primitive jupyqt's real invoker is built on) and pumps the main
    thread's event loop with QApplication.processEvents() while the worker
    thread is blocked waiting for the marshaled call to run. The key
    assertion — result["backend"].thread() == app.thread() — is unchanged.
    """
    import threading
    import time
    from PySide6.QtCore import QObject, Signal, Qt
    from PySide6.QtWidgets import QApplication
    from SciQLop.components.jobs.backend import jobs_backend as jb_module
    from SciQLop.user_api import threading as sqp_threading

    app = QApplication.instance()
    if hasattr(app, "jobs_backend"):
        delattr(app, "jobs_backend")

    import SciQLop.components.workspaces as ws_module
    monkeypatch.setattr(ws_module, "workspaces_manager_instance",
                        lambda: type("W", (), {"workspace": type("WS", (), {"workspace_dir": str(tmp_path)})()})(),
                        raising=False)

    class _BlockingInvoker(QObject):
        # No-payload signal on purpose: queued connections marshal arguments
        # through QVariant copies, so a mutable Python container passed as a
        # signal argument would be copied rather than shared. Stash the
        # call/result on `self` instead, which crosses threads by reference.
        run_requested = Signal()

        def __init__(self):
            super().__init__()
            self._func = None
            self._args = ()
            self._kwargs = {}
            self._result = None
            self.run_requested.connect(self._run, Qt.BlockingQueuedConnection)

        def _run(self):
            self._result = self._func(*self._args, **self._kwargs)

        def __call__(self, func, *args, **kwargs):
            self._func, self._args, self._kwargs = func, args, kwargs
            self.run_requested.emit()
            return self._result

    invoker = _BlockingInvoker()
    invoker.moveToThread(app.thread())
    old_invoker = sqp_threading._invoker
    sqp_threading.init_invoker(invoker)

    result = {}
    done = threading.Event()

    def _call_from_worker():
        result["backend"] = jb_module.jobs_backend_instance()
        done.set()

    try:
        t = threading.Thread(target=_call_from_worker)
        t.start()
        deadline = time.monotonic() + 5.0
        while not done.is_set() and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.01)
        t.join(timeout=1)
    finally:
        sqp_threading.init_invoker(old_invoker)

    assert "backend" in result, "construction did not complete from worker thread"
    assert result["backend"].thread() == app.thread()


def test_submit_function_returns_result(function_backend):
    job_id = function_backend.submit_function(_add, (2, 3), "add job")
    assert function_backend.job_result(job_id) == 5


def test_submit_function_emits_job_added(function_backend, qtbot):
    with qtbot.waitSignal(function_backend.job_added, timeout=2000) as blocker:
        job_id = function_backend.submit_function(_add, (1, 1), "add job")
    assert blocker.args == [job_id]


def test_submit_function_emits_done_status_change(function_backend, qtbot):
    with qtbot.waitSignal(function_backend.job_status_changed, timeout=5000) as blocker:
        job_id = function_backend.submit_function(_add, (1, 1), "add job")
    assert blocker.args == [job_id, "done"]
    assert function_backend.job_status(job_id)["status"] == "done"


def test_submit_function_crash_reports_crashed_status(function_backend, qtbot):
    with qtbot.waitSignal(function_backend.job_status_changed, timeout=5000) as blocker:
        job_id = function_backend.submit_function(_boom, (), "boom job")
    assert blocker.args == [job_id, "crashed"]
    assert function_backend.job_status(job_id)["status"] == "crashed"


def test_job_result_reraises_function_exception(function_backend, qtbot):
    job_id = function_backend.submit_function(_boom, (), "boom job")
    qtbot.waitUntil(lambda: function_backend.job_status(job_id)["status"] == "crashed", timeout=5000)
    with pytest.raises(ValueError, match="kaboom"):
        function_backend.job_result(job_id)


def test_list_jobs_includes_function_jobs(function_backend, qtbot):
    job_id = function_backend.submit_function(_add, (1, 1), "add job")
    qtbot.waitUntil(lambda: function_backend.job_status(job_id)["status"] == "done", timeout=5000)
    ids = {j["id"] for j in function_backend.list_jobs()}
    assert job_id in ids


def test_function_jobs_are_not_persisted_across_a_restart(function_backend, tmp_path, qtbot):
    """Unlike submit_job (TOML-tracked, reconciled on next construction),
    submit_function jobs write no on-disk record -- there's nothing to
    resume if SciQLop closes mid-index, which is the desired behavior."""
    job_id = function_backend.submit_function(_add, (1, 1), "add job")
    qtbot.waitUntil(lambda: function_backend.job_status(job_id)["status"] == "done", timeout=5000)
    assert list((tmp_path / ".sciqlop-jobs").glob("*.toml")) == []

    from SciQLop.components.jobs.backend.jobs_backend import JobsBackend
    restarted = JobsBackend(workspace_dir_getter=lambda: str(tmp_path))
    ids = {j["id"] for j in restarted.list_jobs()}
    assert job_id not in ids
    restarted._executor.shutdown(wait=True, cancel_futures=True)


def test_forget_job_removes_completed_function_job(function_backend, qtbot):
    job_id = function_backend.submit_function(_add, (1, 1), "add job")
    qtbot.waitUntil(lambda: function_backend.job_status(job_id)["status"] == "done", timeout=5000)
    function_backend.job_result(job_id)

    function_backend.forget_job(job_id)

    ids = {j["id"] for j in function_backend.list_jobs()}
    assert job_id not in ids
    with pytest.raises(KeyError):
        function_backend.job_status(job_id)


def test_forget_job_on_unknown_id_does_not_raise(function_backend):
    function_backend.forget_job("does-not-exist")


def test_cancel_function_job_no_cancelled_error(function_backend):
    """Regression test for _on_function_done/_function_job_status: for a
    cancelled future, Future.exception() raises CancelledError instead of
    returning it, so both call sites must check future.cancelled() first.

    A fake Future makes this deterministic. Racing a real ProcessPoolExecutor
    to cancel a job before it starts running is not reliable (empirically the
    future was actually cancelled in only ~1/8 runs), and the sleep-based
    filler jobs it required added a real ~10s tax to every test run.
    """
    job_id = "cancelled-job"
    fake_future = _FakeCancelledFuture()
    function_backend._futures[job_id] = fake_future
    function_backend._function_job_names[job_id] = "to cancel"
    function_backend._function_job_submitted_at[job_id] = datetime.now().isoformat()

    status = function_backend._function_job_status(job_id)
    assert status["status"] == "crashed"

    function_backend._on_function_done(job_id, fake_future)
    assert function_backend._last_status[job_id] == "crashed"
