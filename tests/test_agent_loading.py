"""Opening a stored conversation takes seconds with some agents. What the user types meanwhile belongs to it."""
import asyncio

import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _AGENT, _OTHER, _open, _run, _send, _shown, _texts, dock, loop)
from .test_agent_queue import _press, _queued


class _SlowLoad:
    """Conversations load once told to, or fail."""

    def __init__(self, backend):
        self.backend = backend
        self.answers = {}
        backend.async_load_session = self
        backend.gate.set()

    async def __call__(self, session_id, replay_dir):
        return await self.answers.setdefault(session_id, asyncio.get_event_loop().create_future())

    def finish(self, session_id):
        self.answers.pop(session_id).set_result(self.backend.load_session(session_id, None))

    def fail(self, session_id):
        self.answers.pop(session_id).set_exception(RuntimeError("no such file"))


@pytest.fixture
def slow(dock, loop):
    _open(dock, loop, "a")
    return _SlowLoad(_shown(dock).backend)


def test_a_message_sent_during_a_load_goes_to_the_loaded_conversation(dock, loop, slow):
    _open(dock, loop, "b")
    _send(dock, loop, "for B")
    assert _queued(dock) == ["for B"] and not _shown(dock).running

    slow.finish("b")
    _run(loop)
    assert slow.backend.resumed == ["a", "b"]
    assert _texts(_shown(dock)) == ["history of b", "for B", "answer to for B"]
    assert dock._conversations.of(_AGENT, "a") is not dock._conversations.of(_AGENT, "b")


def test_a_conversation_that_cannot_be_loaded_gives_back_the_previous_one(dock, loop, slow):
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


def test_a_conversation_the_agent_cannot_resume_gives_back_the_previous_one(dock, loop, slow):
    async def broken(session_id):
        raise RuntimeError("no such session")

    slow.backend.resume = broken
    _open(dock, loop, "b")
    slow.finish("b")
    _run(loop)
    assert "no such session" in dock._status_label.text()
    assert _texts(_shown(dock)) == ["history of a"]
    assert _shown(dock).conversation is dock._conversations.of(_AGENT, "a")


def test_a_load_goes_on_while_another_agent_is_on_screen(dock, loop, slow):
    _open(dock, loop, "b")
    dock._backend_combo.setCurrentText(_OTHER)
    _run(loop)
    slow.finish("b")
    _run(loop)
    dock._backend_combo.setCurrentText(_AGENT)
    _run(loop)
    assert _texts(_shown(dock)) == ["history of b"]
    assert slow.backend.resumed[-1] == "b"


def test_a_new_session_during_a_load_abandons_it(dock, loop, slow):
    _open(dock, loop, "b")
    _send(dock, loop, "for B")
    dock._on_reset()
    _run(loop)
    _send(dock, loop, "new question")
    assert _texts(_shown(dock)) == ["new question", "answer to new question"]
    assert slow.answers["b"].cancelled()
    assert [m.text for m in dock._conversations.of(_AGENT, "b").queue] == ["for B"]
    assert dock._conversations.on_hold(_AGENT) == {"b"}


def test_going_back_during_a_load(dock, loop, slow):
    _open(dock, loop, "b")
    _open(dock, loop, "a")
    _send(dock, loop, "for A")
    assert _texts(_shown(dock)) == ["history of a", "for A", "answer to for A"]
    assert dock._conversations.of(_AGENT, "b").queue == []


def test_a_third_conversation_that_fails_gives_back_the_first(dock, loop, slow):
    _open(dock, loop, "b")
    _open(dock, loop, "c")
    slow.fail("c")
    _run(loop)
    assert _shown(dock).conversation is dock._conversations.of(_AGENT, "a")
    assert _texts(_shown(dock)) == ["history of a"]
