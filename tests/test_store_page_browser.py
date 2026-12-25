"""The Store page while several changes are waiting, in a real browser (opt-in: it starts
Chromium). Set SCIQLOP_WEBENGINE_TESTS=1 to run it."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("SCIQLOP_WEBENGINE_TESTS") != "1",
                                reason="starts Chromium; set SCIQLOP_WEBENGINE_TESTS=1")

UPDATE = "Update to v2.0 | Uninstall"


@pytest.fixture(scope="module")
def report():
    env = {k: v for k, v in os.environ.items() if k != "SCIQLOP_NO_WEBENGINE"}
    run = subprocess.run([sys.executable, str(Path(__file__).with_name("_store_page_child.py"))], env=env,
                         capture_output=True, text=True, timeout=120, cwd=Path(__file__).parent.parent)
    lines = [line for line in run.stdout.splitlines() if line.startswith("{")]
    assert lines, f"exit code {run.returncode}\n{run.stdout}{run.stderr}"
    return json.loads(lines[-1])


def test_a_second_update_waits(report):
    assert report["asked"] == ["A", "B"]
    assert report["during"] == {"A": "Updating…", "B": "Waiting…", "C": UPDATE}


def test_a_failure_is_told_on_the_page_of_its_plugin(report):
    assert report["B after A failed"] == "Waiting…"
    assert report["A after A failed"] == "Update to v2.0 | Uninstall | Failed: no network"


def test_the_restart_notice_is_on_the_page_of_its_plugin(report):
    assert report["A after B"] == "Update to v2.0 | Uninstall | Failed: no network"
    assert "restart SciQLop to apply" in report["B after B"]
