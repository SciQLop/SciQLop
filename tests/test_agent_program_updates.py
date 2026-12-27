"""An agent whose own program is out of date: the chat offers the update, once per version."""
import asyncio
from types import SimpleNamespace

import pytest

from SciQLop.components.agents.settings import AgentChatSettings

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _AGENT, _OTHER, _GatedBackend, _run, _send, _shown, dock, loop)
from .test_agent_sign_in_offer import _offer, _press

_FOUND = SimpleNamespace(program="Claude Code", installed="2.1.332", latest="2.1.358")
_OFFER = ("Claude Code 2.1.358 is available, with the latest models and fixes. You have 2.1.332.", "Update")


@pytest.fixture
def outdated(monkeypatch):
    class Program:
        looked, found, done = [], _FOUND, None

    async def available_update(self):
        if self.display_name != _AGENT:
            return None
        Program.looked.append(self)
        return Program.found

    async def install_update(self):
        Program.done = asyncio.get_running_loop().create_future()
        await Program.done
        self.model_choices = [("Default", None), ("New", "new")]

    monkeypatch.setattr(_GatedBackend, "available_update", available_update, raising=False)
    monkeypatch.setattr(_GatedBackend, "install_update", install_update, raising=False)
    with AgentChatSettings() as settings:
        settings.declined_updates = {}
    yield Program
    with AgentChatSettings() as settings:
        settings.declined_updates = {}


@pytest.fixture
def chat(outdated, dock, loop):
    _run(loop)
    return dock


def test_an_update_is_offered_for_the_agent_on_screen(chat, loop, outdated):
    assert _offer(chat) == _OFFER
    chat._agents.select(_OTHER)
    _run(loop)
    assert _offer(chat) is None
    chat._agents.select(_AGENT)
    _run(loop)
    assert _offer(chat) == _OFFER
    assert outdated.looked.count(_shown(chat).backend) == 1  # not at every switch


def test_the_offer_stays_while_the_agent_answers(chat, loop):
    _shown(chat).backend.gate.set()
    _send(chat, loop, "hello")
    assert _offer(chat) == _OFFER


def test_updating_lists_the_new_models_and_ends_the_offer(chat, loop, outdated):
    _press(chat, loop)
    assert _offer(chat)[0] == "Updating Claude Code… You can go on meanwhile."
    assert chat._notice_button.isHidden() and chat._notice_dismiss.isHidden()
    outdated.done.set_result(None)
    _run(loop)
    assert _offer(chat) is None
    assert ("New", "new") in chat._models.entries
    assert "is updated" in chat._status_label.text()


def test_a_failed_update_says_why(chat, loop, outdated):
    _press(chat, loop)
    outdated.done.set_exception(RuntimeError("No write permission"))
    _run(loop)
    assert _offer(chat) == ("Claude Code was not updated: No write permission", "Try again")


def test_not_now_lasts_until_the_next_version(chat, loop, outdated):
    chat._notice_dismiss.click()
    assert _offer(chat) is None
    chat._program_updates._next_look.clear()
    chat._program_updates.look(_AGENT, _shown(chat).backend)
    _run(loop)
    assert _offer(chat) is None
    outdated.found = SimpleNamespace(program="Claude Code", installed="2.1.332", latest="2.1.360")
    chat._program_updates._next_look.clear()
    chat._program_updates.look(_AGENT, _shown(chat).backend)
    _run(loop)
    assert "2.1.360" in _offer(chat)[0]


def test_what_a_conversation_needs_comes_before_an_update(chat, loop, outdated):
    from SciQLop.components.agents.chat.notice import Notice
    chat._tell(_shown(chat), Notice("sign in first", "Sign in", lambda: None))
    assert _offer(chat)[0] == "sign in first"
    assert chat._notice_dismiss.isHidden()
    chat._tell(_shown(chat), None)
    assert _offer(chat) == _OFFER
