"""The agent hears about memory: a tool to ask, and a warning on tool results when it runs low."""
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from SciQLop.core import memory_watch
from SciQLop.core.memory_watch import MemoryState, MemoryWatch

GB = 1024 ** 3


def _tools(qtbot):
    import SciQLop.components.agents.tools._builder as builder
    return {tool["name"]: tool for tool in builder.build_sciqlop_tools(MagicMock())}


def _text(result) -> str:
    return "\n".join(item["text"] for item in result["content"] if item.get("type") == "text")


@pytest.fixture
def watch(monkeypatch):
    import SciQLop.components.agents.tools._builder as builder
    monkeypatch.setattr(builder.user_api_jobs, "list_jobs", lambda: [])
    fresh = MemoryWatch(namespace=lambda: {"spectra": np.zeros(1000)})
    monkeypatch.setattr(memory_watch, "WATCH", fresh)
    return fresh


def _run_low(watch, available_gb=1.0):
    watch.check(MemoryState(process=6 * GB, available=int(available_gb * GB), total=16 * GB))


def test_the_memory_tool_tells_what_sciqlop_uses_and_the_largest_variables(qtbot, monkeypatch):
    import SciQLop.components.agents.tools._builder as builder
    shell = SimpleNamespace(user_ns={"spectra": np.zeros((1000, 1000)), "x": 1})
    monkeypatch.setattr(builder, "_kernel_manager", lambda: SimpleNamespace(shell=shell))
    tool = _tools(qtbot)["sciqlop_memory"]
    assert tool.get("gated", False) is False
    text = _text(asyncio.run(tool["handler"]({})))
    assert "SciQLop uses" in text and "left on this computer" in text
    assert "spectra (7.6 MB)" in text


def test_a_tool_result_carries_a_warning_once_when_memory_runs_low(qtbot, watch):
    handler = _tools(qtbot)["sciqlop_list_jobs"]["handler"]
    assert "memory is running low" not in _text(asyncio.run(handler({}))).lower()
    _run_low(watch)
    first = _text(asyncio.run(handler({})))
    assert "memory is running low" in first.lower() and "spectra" in first
    assert "memory is running low" not in _text(asyncio.run(handler({}))).lower()


def test_the_warning_comes_again_the_next_time_memory_runs_low(qtbot, watch):
    handler = _tools(qtbot)["sciqlop_list_jobs"]["handler"]
    _run_low(watch)
    asyncio.run(handler({}))
    _run_low(watch, available_gb=8)
    _run_low(watch)
    assert "memory is running low" in _text(asyncio.run(handler({}))).lower()
