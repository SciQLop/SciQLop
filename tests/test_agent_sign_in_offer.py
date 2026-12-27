"""The chat offers the sign-in an agent needs, and sends the refused message once it is done."""
import asyncio

import pytest

from SciQLop.components.agents.backend import SignInNeeded

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (  # noqa: F401 — fixtures
    _AGENT, _OTHER, _GatedBackend, _OtherBackend, _run, _send, _shown, _texts, dock, loop)


@pytest.fixture
def signed_out(monkeypatch):
    """The agent answers only once signed in; `finish` is what the user does in the browser."""
    class Browser:
        signed_in, known = False, False
        finish = None

    async def ask(self, prompt, image_paths=None):
        from SciQLop.components.agents.chat import TextBlock
        if not Browser.signed_in:
            raise SignInNeeded("Sign in to continue.")
        yield TextBlock(text=f"answer to {prompt}")

    async def sign_in(self):
        Browser.finish = asyncio.get_running_loop().create_future()
        await Browser.finish
        Browser.signed_in = True
        self.model_choices = [("Default", None), ("Big", "big")]

    monkeypatch.setattr(_GatedBackend, "ask", ask)
    monkeypatch.setattr(_GatedBackend, "sign_in", sign_in, raising=False)
    monkeypatch.setattr(_GatedBackend, "signed_out", lambda self: Browser.known, raising=False)
    return Browser


def _offer(dock):
    return None if dock._notice.isHidden() else (dock._notice_label.text(), dock._notice_button.text())


def _press(dock, loop):
    dock._notice_button.click()
    _run(loop)


def test_the_refused_message_is_sent_again_once_signed_in(dock, loop, signed_out):
    _send(dock, loop, "hello")
    assert _offer(dock) == (f"{_AGENT} needs you to sign in.", "Sign in")
    _press(dock, loop)
    assert _offer(dock) == (f"Finish signing in to {_AGENT} in your browser.", "Cancel")
    signed_out.finish.set_result(None)
    _run(loop)
    assert _offer(dock) is None
    assert _texts(_shown(dock)) == ["hello", "answer to hello"]
    assert ("Big", "big") in dock._models.entries


def test_giving_up_offers_the_sign_in_again(dock, loop, signed_out):
    _send(dock, loop, "hello")
    _press(dock, loop)
    waiting = signed_out.finish
    _press(dock, loop)
    assert waiting.cancelled()
    assert _offer(dock) == (f"{_AGENT} needs you to sign in.", "Sign in")


def test_a_failed_sign_in_says_why(dock, loop, signed_out):
    _send(dock, loop, "hello")
    _press(dock, loop)
    signed_out.finish.set_exception(RuntimeError("the page timed out"))
    _run(loop)
    assert _offer(dock) == (f"Signing in to {_AGENT} failed: the page timed out", "Try again")


def test_a_known_signed_out_agent_offers_it_before_any_message(dock, loop, signed_out):
    signed_out.known = True
    dock._agents.select(_OTHER)
    _run(loop)
    assert _offer(dock) == (f"{_OTHER} needs you to sign in.", "Sign in")
    _press(dock, loop)
    signed_out.known = False
    signed_out.finish.set_result(None)
    _run(loop)
    assert _offer(dock) is None
    assert _texts(_shown(dock)) == []


def test_the_offer_belongs_to_its_conversation(dock, loop, signed_out):
    _send(dock, loop, "hello")
    dock._agents.select(_OTHER)
    _run(loop)
    assert _offer(dock) is None
    dock._agents.select(_AGENT)
    _run(loop)
    assert _offer(dock) == (f"{_AGENT} needs you to sign in.", "Sign in")


def test_a_sign_in_that_ends_off_screen_sends_the_message_there(dock, loop, signed_out):
    _send(dock, loop, "hello")
    session = _shown(dock)
    _press(dock, loop)
    dock._agents.select(_OTHER)
    _run(loop)
    signed_out.finish.set_result(None)
    _run(loop)
    assert _texts(session) == ["hello", "answer to hello"]
    assert _texts(_shown(dock)) == []


def test_a_sign_in_done_elsewhere_ends_the_offer(dock, loop, signed_out):
    _send(dock, loop, "hello")
    signed_out.signed_in = True
    dock._on_try_again()
    _run(loop)
    assert _offer(dock) is None
    assert _texts(_shown(dock)) == ["hello", "answer to hello"]


def test_new_models_keep_the_one_the_user_chose(dock, loop):
    backend = _shown(dock).backend
    backend.model_choices = [("Default", None), ("Big", "big")]
    dock.reload_backend_models()
    dock._models.select("big")
    _run(loop)
    backend.model_choices = [("Default", None), ("Big", "big"), ("New", "new")]
    dock.reload_backend_models()
    assert dock._models.value == "big"


def test_a_sign_in_that_ends_after_its_tab_is_closed_sends_nothing(dock, loop, signed_out):
    _send(dock, loop, "hello")
    session = _shown(dock)
    _press(dock, loop)
    dock._new_conversation(_OTHER)
    _run(loop)
    dock._drop(session)
    _run(loop)
    assert signed_out.finish.cancelled(), "the browser is not waited for any more"
    dock._try_again(session)
    _run(loop)
    assert not session.running


def test_an_agent_that_is_not_installed_does_not_stop_the_chat(dock, loop, monkeypatch, caplog):
    """Nobody can ask its program who is signed in. The chat still opens on it: that is where the install is offered."""
    activated = []

    def not_installed(self):
        raise RuntimeError("vibe-acp not found")

    monkeypatch.setattr(_OtherBackend, "signed_out", not_installed, raising=False)
    monkeypatch.setattr(_OtherBackend, "on_activated", lambda self: activated.append(True), raising=False)
    dock._agents.select(_OTHER)
    _run(loop)
    assert dock._current == _OTHER and activated == [True] and _offer(dock) is None
