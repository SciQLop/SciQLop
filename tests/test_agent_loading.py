"""Opening a stored conversation takes seconds with some agents. What the user types meanwhile belongs to it."""
import asyncio

import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _AGENT, _OTHER, _GatedBackend, _open, _run, _send, _shown, _texts, dock, loop)
from .test_agent_queue import _press, _queued


class _SlowLoad:
    """Conversations load once told to, or fail."""

    def __init__(self):
        self.answers = {}

    async def load(self, session_id):
        return await self.answers.setdefault(session_id, asyncio.get_event_loop().create_future())

    def finish(self, session_id):
        self.answers.pop(session_id).set_result(_GatedBackend().load_session(session_id, None))

    def fail(self, session_id):
        self.answers.pop(session_id).set_exception(RuntimeError("no such file"))


@pytest.fixture
def slow(dock, loop, monkeypatch):
    """Conversation "a" is open; the next ones are slow."""
    _open(dock, loop, "a")
    loads = _SlowLoad()

    async def answers(self, prompt, image_paths=None):
        from SciQLop.components.agents.chat import TextBlock
        yield TextBlock(text=f"answer to {prompt}")

    monkeypatch.setattr(_GatedBackend, "ask", answers)
    monkeypatch.setattr(_GatedBackend, "async_load_session",
                        lambda self, session_id, replay_dir: loads.load(session_id), raising=False)
    return loads


def test_a_message_sent_during_a_load_goes_to_the_loaded_conversation(dock, loop, slow):
    _open(dock, loop, "b")
    _send(dock, loop, "for B")
    assert _queued(dock) == ["for B"] and not _shown(dock).running

    slow.finish("b")
    _run(loop)
    assert _shown(dock).backend.resumed == ["b"]
    assert _texts(_shown(dock)) == ["history of b", "for B", "answer to for B"]
    assert dock._conversations.of(_AGENT, "a") is not dock._conversations.of(_AGENT, "b")


def test_a_conversation_that_cannot_be_loaded_gives_way_to_its_neighbour(dock, loop, slow):
    _open(dock, loop, "b")
    _send(dock, loop, "for B")
    dock._input.setPlainText("draft for B")
    slow.fail("b")
    _run(loop)
    assert "no such file" in dock._status_label.text()
    assert _texts(_shown(dock)) == ["history of a"]
    assert _queued(dock) == [] and not dock._input.payload()
    _send(dock, loop, "for A")
    assert _texts(_shown(dock))[-1] == "answer to for A"

    _open(dock, loop, "b")
    slow.finish("b")
    _run(loop)
    assert _queued(dock) == ["for B"] and dock._input.payload().text == "draft for B"
    _press(dock, "Send now")
    _run(loop)
    assert _texts(_shown(dock)) == ["history of b", "for B", "answer to for B"]


def test_a_conversation_the_agent_cannot_resume_gives_way_to_its_neighbour(dock, loop, slow, monkeypatch):
    async def broken(self, session_id):
        raise RuntimeError("no such session")

    _open(dock, loop, "b")
    with monkeypatch.context() as once:
        once.setattr(_shown(dock).backend, "resume", lambda session_id: broken(None, session_id))
        slow.finish("b")
        _run(loop)
    assert "no such session" in dock._status_label.text()
    assert _texts(_shown(dock)) == ["history of a"]
    assert _shown(dock).conversation is dock._conversations.of(_AGENT, "a")


def test_a_load_goes_on_while_another_agent_is_on_screen(dock, loop, slow):
    _open(dock, loop, "b")
    dock._agents.select(_OTHER)
    _run(loop)
    slow.finish("b")
    _run(loop)
    dock._agents.select(_AGENT)
    _run(loop)
    assert _texts(_shown(dock)) == ["history of b"]


def test_a_load_goes_on_with_what_waits_for_it_during_a_new_conversation(dock, loop, slow):
    _open(dock, loop, "b")
    loading = _shown(dock)
    _send(dock, loop, "for B")
    dock._new_conversation()
    _run(loop)
    _send(dock, loop, "new question")
    assert _texts(_shown(dock)) == ["new question", "answer to new question"]
    slow.finish("b")
    _run(loop)
    assert _texts(loading) == ["history of b", "for B", "answer to for B"]


def test_closing_a_tab_that_loads_keeps_what_waits_for_it(dock, loop, slow):
    _open(dock, loop, "b")
    _send(dock, loop, "for B")
    dock._on_tab_closed(dock._tabbed.index(_shown(dock)))
    _run(loop)
    assert slow.answers["b"].cancelled()
    assert dock._conversations.on_hold(_AGENT) == {"b"}
    assert _texts(_shown(dock)) == ["history of a"]


def test_going_back_during_a_load(dock, loop, slow):
    _open(dock, loop, "b")
    _open(dock, loop, "a")
    _send(dock, loop, "for A")
    assert _texts(_shown(dock)) == ["history of a", "for A", "answer to for A"]
    assert dock._conversations.of(_AGENT, "b").queue == []


def test_a_conversation_that_fails_off_screen_leaves_the_one_on_screen(dock, loop, slow):
    _open(dock, loop, "b")
    _open(dock, loop, "a")
    slow.fail("b")
    _run(loop)
    assert _texts(_shown(dock)) == ["history of a"] and len(dock._tabs.tabs) == 1
