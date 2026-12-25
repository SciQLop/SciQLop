"""scripts/run_test_groups.py: CI runs the suite as several processes, and must neither lose a file nor hide a crash."""
import importlib.util
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).parent.parent


@pytest.fixture
def runner():
    spec = importlib.util.spec_from_file_location("run_test_groups", _ROOT / "scripts" / "run_test_groups.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _suite(tmp_path, **files):
    for name, body in files.items():
        (tmp_path / f"test_{name}.py").write_text(body)
    return tmp_path


def _run(runner, capfd, folder, *more):
    code = runner.main([str(folder), "--groups", "2", "--at-once", "2", *more, "--", "-q", "-p", "no:xvfb",
                        "--rootdir", str(folder), "--confcutdir", str(folder), "-c", "/dev/null"])
    return code, capfd.readouterr().out


def test_every_file_is_in_exactly_one_group(runner):
    files = runner.test_files([_ROOT / "tests"], ignored=[_ROOT / "tests" / "fuzzing"])
    groups = runner.split(files, 8)
    assert [f for group in groups for f in group] == files
    assert len(groups) == 8 and all(groups)
    assert Path(__file__) in files and not [f for f in files if "fuzzing" in f.parts]


def test_there_are_never_more_groups_than_files(runner, tmp_path):
    files = runner.test_files([_suite(tmp_path, a="x", b="x")], ignored=[])
    assert runner.split(files, 8) == [[files[0]], [files[1]]]


def test_all_groups_pass(runner, capfd, tmp_path):
    code, out = _run(runner, capfd, _suite(tmp_path, a="def test(): pass", b="def test(): pass"))
    assert code == 0 and "2 groups passed" in out


def test_a_failed_test_fails_the_run_and_is_shown(runner, capfd, tmp_path):
    code, out = _run(runner, capfd, _suite(tmp_path, a="def test(): assert 'the reason' == 1", b="def test(): pass"))
    assert code == 1 and "the reason" in out and "1 of 2 groups failed" in out


@pytest.mark.skipif(sys.platform == "win32", reason="no signals there")
def test_a_crash_fails_the_run_and_the_other_group_still_runs(runner, capfd, tmp_path):
    crash = "import os, signal\ndef test(): os.kill(os.getpid(), signal.SIGSEGV)"
    code, out = _run(runner, capfd, _suite(tmp_path, a=crash, b="def test(): print('still ran')"))
    assert code == 1 and "SIGSEGV" in out and "1 passed" in out


def test_the_coverage_of_all_groups_is_joined(runner, capfd, tmp_path, monkeypatch):
    suite = _suite(tmp_path, a="import one\ndef test(): one.f()", b="import two\ndef test(): two.f()")
    for name in ("one", "two"):
        (suite / f"{name}.py").write_text("def f():\n    return 1\n")
    monkeypatch.chdir(suite)
    code = runner.main([str(suite), "--groups", "2", "--at-once", "2", "--coverage-xml", "coverage.xml", "--",
                        "-q", "-p", "no:xvfb", "--rootdir", str(suite), "-c", "/dev/null"])
    report = (suite / "coverage.xml").read_text()
    assert code == 0, capfd.readouterr().out
    assert 'filename="one.py"' in report and 'filename="two.py"' in report and 'hits="0"' not in report


def test_failures_are_listed_again_at_the_end(runner, capfd, tmp_path):
    _, out = _run(runner, capfd, _suite(tmp_path, a="def test_x(): assert 0", b="def test(): pass"))
    assert "test_a.py::test_x" in out.split("group 1:")[-1]


def test_the_summary_shows_the_counts_whatever_is_printed_at_exit(runner, capfd, tmp_path):
    chatty = "import atexit, os\ndef test(): atexit.register(os.write, 2, b'Qt says goodbye\\n')"
    _, out = _run(runner, capfd, _suite(tmp_path, a=chatty, b="def test(): pass"))
    assert "group 1: passed" in out.split("::endgroup::")[-1] and "goodbye" not in out.split("::endgroup::")[-1]
    assert out.split("::endgroup::")[-1].count("1 passed") == 2
