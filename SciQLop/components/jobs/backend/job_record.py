"""Reader/writer for background-job records (TOML format), one file per job
under <workspace>/.sciqlop-jobs/<id>.toml.

Job format::

    [job]
    id = "a1b2c3d4e5f6"
    name = "11-year MMS build"
    command = "python build_survey.py"
    pid = 12345
    log_path = "/path/to/.sciqlop-jobs/a1b2c3d4e5f6.log"
    marker_path = "/path/to/.sciqlop-jobs/a1b2c3d4e5f6.exit"
    submitted_at = "2026-07-02T10:00:00"
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import psutil


@dataclass
class Job:
    id: str
    name: str
    command: str
    pid: int
    log_path: str
    marker_path: str
    submitted_at: str

    @classmethod
    def load(cls, path: Path | str) -> "Job":
        path = Path(path)
        with open(path, "rb") as f:
            data = tomllib.load(f)
        j = data["job"]
        return cls(id=j["id"], name=j["name"], command=j["command"], pid=j["pid"],
                   log_path=j["log_path"], marker_path=j["marker_path"],
                   submitted_at=j["submitted_at"])

    def save(self, path: Path | str) -> None:
        import tomli_w
        data = {"job": {
            "id": self.id, "name": self.name, "command": self.command,
            "pid": self.pid, "log_path": self.log_path,
            "marker_path": self.marker_path, "submitted_at": self.submitted_at,
        }}
        with open(path, "wb") as f:
            tomli_w.dump(data, f)


CANCELLED = "cancelled"
_CLOCK_SLACK_S = 60  # the clock may have been corrected since


def _answers(signal_to: Callable[[int, int], None], pid: int) -> bool:
    try:
        signal_to(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _pid_alive(pid: int) -> bool:
    return _answers(os.kill, pid)


def _given_to_another_program(pid: int, submitted_at: str) -> bool:
    """The system gives numbers out again: whatever started after the job was submitted is not the job."""
    latest = datetime.fromisoformat(submitted_at).timestamp() + _CLOCK_SLACK_S
    if psutil.boot_time() > latest:
        return True
    try:
        return psutil.Process(pid).create_time() > latest
    except psutil.Error:
        return False


def job_alive(pid: int, submitted_at: str) -> bool:
    """The job's shell, or a program it started: they share a process group numbered after the shell."""
    return pid > 1 and (_pid_alive(pid) or _answers(os.killpg, pid)) \
        and not _given_to_another_program(pid, submitted_at)


def compute_status(marker_path: str, pid: int,
                   pid_alive: Callable[[int], bool]) -> dict:
    marker = Path(marker_path)
    ending = marker.read_text().strip() if marker.exists() else None
    if ending is not None and not (ending == CANCELLED and pid_alive(pid)):
        try:
            exit_code: Optional[int] = int(ending)
        except ValueError:
            exit_code = None
        finished_at = datetime.fromtimestamp(marker.stat().st_mtime).isoformat()
        return {"status": CANCELLED if ending == CANCELLED else "done", "exit_code": exit_code,
                "finished_at": finished_at}
    if pid_alive(pid):
        return {"status": "running", "exit_code": None, "finished_at": None}
    return {"status": "crashed", "exit_code": None, "finished_at": None}
