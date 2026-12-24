"""An ACP turn that ends badly must look like a failure, not like an answer."""
import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("acp")

from SciQLop.components.agents.acp.backend import AcpAgentBackend


def _ask(stop_reason, tmp_path):
    class _Connection:
        async def prompt(self, **_kwargs):
            return SimpleNamespace(stop_reason=stop_reason)

    backend = AcpAgentBackend.__new__(AcpAgentBackend)
    backend._lock = asyncio.Lock()
    backend._session_id = "s1"
    backend._conn = _Connection()
    backend._tempdir = tmp_path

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
