"""Signing in to an ACP agent from the chat: no terminal, no restart of SciQLop."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("acp")

from SciQLop.components.agents.acp import sessions
from SciQLop.components.agents.acp.backend import AcpAgentBackend
from SciQLop.components.agents.backend import BackendContext, SignInNeeded

_FAKE = str(Path(__file__).with_name("acp_fake_agent.py"))


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "current_workspace_dir", lambda: tmp_path)

    def make(*options):
        class Fake(AcpAgentBackend):
            display_name = cli_label = "Fake"
            model_choices = [("Default (Fake)", None)]
            supports_sessions = True

            def acp_command(self):
                return [sys.executable, _FAKE, str(tmp_path / "state.json"), "--signs-in", *options]

        return Fake(BackendContext(main_window=None, tools=[], tempdir=tmp_path / "images", confirm_cb=None))

    return make


def _run(backend, steps):
    async def all_of_it():
        try:
            return await steps(backend)
        finally:
            await backend.aclose()

    return asyncio.run(asyncio.wait_for(all_of_it(), 30))


async def _ask(backend, text="hello"):
    return "".join([block.text async for block in backend.ask(text)])


def test_a_message_to_a_signed_out_agent_says_a_sign_in_is_needed(agent):
    async def steps(backend):
        with pytest.raises(SignInNeeded, match="Sign in to Fake"):
            await _ask(backend)

    _run(agent(), steps)


def test_after_signing_in_the_same_chat_answers_and_lists_the_models(agent):
    async def steps(backend):
        with pytest.raises(SignInNeeded):
            await _ask(backend)
        await backend.sign_in()
        return await _ask(backend), backend.model_choices

    answer, models = _run(agent(), steps)
    assert answer == "answer to hello"
    assert models == [("Default (Fake)", None), ("Big", "big"), ("Small", "small")]


def test_a_sign_in_done_in_a_terminal_counts_at_the_next_message(agent, tmp_path):
    async def steps(backend):
        with pytest.raises(SignInNeeded):
            await _ask(backend)
        (tmp_path / "state.json").write_text(json.dumps({"sessions": [], "signed_in": True}))
        return await _ask(backend)

    assert _run(agent(), steps) == "answer to hello"


def test_a_failed_sign_in_says_why_and_what_else_to_do(agent):
    async def steps(backend):
        with pytest.raises(RuntimeError, match="timed out.*fake login"):
            await backend.sign_in()

    _run(agent("--sign-in-fails"), steps)


def test_a_cancelled_sign_in_stops_the_agent_that_waits_for_the_browser(agent, tmp_path):
    async def steps(backend):
        signing_in = asyncio.ensure_future(backend.sign_in())
        while "waiting" not in ((tmp_path / "state.json").read_text() if (tmp_path / "state.json").exists() else ""):
            await asyncio.sleep(0.02)
        waiting = backend._proc
        signing_in.cancel()
        with pytest.raises(asyncio.CancelledError):
            await signing_in
        assert waiting.returncode is not None

    _run(agent("--sign-in-hangs"), steps)


def test_the_model_probe_tells_that_nobody_is_signed_in(agent, tmp_path):
    backend = agent()
    assert not backend.signed_out()
    assert sessions.acp_config_options(backend.acp_command(), cwd=tmp_path) == {}
    assert backend.signed_out()

    async def steps(backend):
        await backend.sign_in()

    _run(backend, steps)
    assert not backend.signed_out()
