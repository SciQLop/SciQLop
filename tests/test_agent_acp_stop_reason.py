"""One turn with an ACP agent: a bad end looks like a failure, a tool's picture reaches the answer."""
import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("acp")

from SciQLop.components.agents.acp.backend import AcpAgentBackend
from SciQLop.components.agents.acp.tool_server import SciqlopToolServer
from SciQLop.components.agents.chat import ImageBlock


async def _nothing(_backend):
    pass


def _ask(stop_reason, tmp_path, during=_nothing, tools=()):
    class _Connection:
        async def prompt(self, **_kwargs):
            await during(backend)
            return SimpleNamespace(stop_reason=stop_reason)

    backend = AcpAgentBackend.__new__(AcpAgentBackend)
    backend._lock = asyncio.Lock()
    backend._session_id = "s1"
    backend._conn = _Connection()
    backend._tempdir = tmp_path
    backend._mcp = SciqlopToolServer(list(tools), set(), lambda: "yolo", None)

    async def answer():
        return [block async for block in backend.ask("question")]

    return asyncio.run(answer())


@pytest.mark.parametrize("stop_reason, words", [
    ("refusal", "declined"), ("max_tokens", "output limit"), ("max_turn_requests", "steps")])
def test_an_answer_cut_short_is_an_error(stop_reason, words, tmp_path):
    with pytest.raises(RuntimeError, match=words):
        _ask(stop_reason, tmp_path)


@pytest.mark.parametrize("stop_reason", ["end_turn", "cancelled"])
def test_a_finished_or_stopped_answer_is_not(stop_reason, tmp_path):
    assert _ask(stop_reason, tmp_path) == []


def test_a_picture_shows_although_the_agent_emptied_it(tmp_path):
    from acp.schema import ToolCallProgress
    picture = {"type": "image", "data": "cGl4ZWxz", "mimeType": "image/png"}

    async def takes_a_screenshot(backend):
        await backend._mcp._dispatch("shot", {})
        backend._on_update(ToolCallProgress(
            session_update="tool_call_update", tool_call_id="t1", status="completed",
            raw_output={"content": [{**picture, "data": ""}]}))

    answer = _ask("end_turn", tmp_path, takes_a_screenshot,
                  [{"name": "shot", "handler": lambda _: {"content": [picture]}}])
    assert [open(b.path, "rb").read() for b in answer if isinstance(b, ImageBlock)] == [b"pixels"]
