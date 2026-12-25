"""The conversation's web page, driven by a QWebChannel bridge.
Runs browser-free (SCIQLOP_NO_WEBENGINE=1, set in conftest.py): the
QWebEngineView itself is swapped for a plain placeholder widget, but the
backend QObject and channel exist, so the Python-side model computation and
signal emission are fully exercised here.
"""
import asyncio
import json

import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures

_FAKE = "FakeAgent"


class _FakeBackend:
    display_name = _FAKE
    model_choices = [("Fast", "fast"), ("Smart", "smart")]
    supports_sessions = False

    def __init__(self, ctx=None):
        self.model = None
        self.effort = "unset"
        self.write_mode = None
        self.snapshot = None

    async def usage_snapshot(self):
        return self.snapshot

    def effort_values(self):
        return ()

    async def set_effort(self, effort):
        self.effort = effort

    async def set_model(self, model):
        self.model = model

    def set_write_mode(self, mode):
        self.write_mode = mode

    async def list_slash_commands(self):
        return []

    def list_sessions(self):
        return []

    def load_session(self, session_id, image_tempdir):
        return []

    async def reset(self):
        pass

    async def cancel(self):
        pass

    async def resume(self, session_id):
        pass

    def current_session_id(self):
        return None

    def ask(self, prompt, image_paths=None):
        raise NotImplementedError


def _settle(qtbot):
    """Let the dock's spawned tasks run — qasync steps them from the Qt loop."""
    qtbot.wait(20)


@pytest.fixture
def dock(qtbot, sciqlop_resources, monkeypatch):  # noqa: F811 — pytest fixture injection
    """A chat dock bound to a fake backend (copied from
    test_agent_chat_dock_wiring.py::dock — not imported, so this file's
    setup does not depend on that module's fixtures changing)."""
    from SciQLop.components.agents import model_capabilities
    from SciQLop.components.agents.chat_dock import AgentChatDock
    from SciQLop.components.agents.registry import (
        register_agent_backend, unregister_agent_backend)
    from SciQLop.components.agents.settings import AgentChatSettings

    async def _no_network():
        return None

    monkeypatch.setattr(model_capabilities, "ensure_registry_fresh", _no_network)
    saved = AgentChatSettings()
    restore = (dict(saved.effort), saved.tool_verbosity)
    register_agent_backend(_FakeBackend)
    from SciQLop.core.sciqlop_application import sciqlop_event_loop
    loop = sciqlop_event_loop()
    asyncio.set_event_loop(loop)
    try:
        asyncio.events._set_running_loop(loop)
        widget = AgentChatDock(main_window=None)
        qtbot.addWidget(widget)
        _settle(qtbot)
        yield widget
        widget.close()
        _settle(qtbot)
    finally:
        asyncio.events._set_running_loop(None)
        unregister_agent_backend(_FAKE)
        with AgentChatSettings() as cfg:
            cfg.effort, cfg.tool_verbosity = restore


@pytest.fixture
def view(qtbot, sciqlop_resources):  # noqa: F811 — pytest fixture injection
    from SciQLop.components.agents.chat.web_view import WebTranscriptView

    v = WebTranscriptView()
    qtbot.addWidget(v)
    return v


def _one_message():
    from SciQLop.components.agents.chat import ChatMessage, TextBlock
    return [ChatMessage(role="user", blocks=[TextBlock(text="hello", complete=True)], done=True)]


def test_flush_now_emits_transcript_changed_matching_the_render_model(view, qtbot):
    from SciQLop.components.agents.chat.render_model import transcript_model

    messages = _one_message()
    with qtbot.waitSignal(view.backend.transcript_changed, timeout=1000) as blocker:
        view.render_messages(messages)
        view.flush_now()

    expected = transcript_model(
        messages, verbosity=1, expanded=set(),
        role_labels={"user": "You", "assistant": "Assistant", "error": "Error"})
    assert json.loads(blocker.args[0]) == expected


def test_toggle_flips_expansion_and_re_emits(view, qtbot):
    from SciQLop.components.agents.chat import ChatMessage, ToolActivityBlock

    messages = [ChatMessage(role="assistant",
                            blocks=[ToolActivityBlock(tool_name="a", id="g1")], done=True)]
    view.render_messages(messages)
    view.flush_now()

    with qtbot.waitSignal(view.backend.transcript_changed, timeout=1000) as blocker:
        view.backend.toggle("g1")
    model = json.loads(blocker.args[0])
    assert model[0]["parts"][0]["expanded"] is True

    with qtbot.waitSignal(view.backend.transcript_changed, timeout=1000) as blocker:
        view.backend.toggle("g1")
    model = json.loads(blocker.args[0])
    assert model[0]["parts"][0]["expanded"] is False


def test_open_link_opens_http_and_https(view, monkeypatch):
    from SciQLop.components.agents.chat import links

    opened = []
    monkeypatch.setattr(links, "_open_in_browser", opened.append)

    view.backend.open_link("https://example.com")
    view.backend.open_link("http://example.com")
    assert opened == ["https://example.com", "http://example.com"]


def test_open_link_ignores_non_http_schemes(view, monkeypatch):
    from SciQLop.components.agents.chat import links

    opened = []
    monkeypatch.setattr(links, "_open_in_browser", opened.append)
    monkeypatch.setattr(links, "_open_in_lab", opened.append)

    view.backend.open_link("file:///etc/passwd")
    view.backend.open_link("javascript:alert(1)")
    assert opened == []


def test_current_state_returns_the_last_json(view):
    messages = _one_message()
    view.render_messages(messages)
    view.flush_now()

    from SciQLop.components.agents.chat.render_model import transcript_model
    expected = transcript_model(
        messages, verbosity=1, expanded=set(),
        role_labels={"user": "You", "assistant": "Assistant", "error": "Error"})
    assert json.loads(view.backend.current_state()) == expected


def test_set_tool_verbosity_reflows_the_last_render(view, qtbot):
    from SciQLop.components.agents.chat import ChatMessage, ToolActivityBlock

    messages = [ChatMessage(role="assistant", blocks=[
        ToolActivityBlock(tool_name="a", tool_input={"x": "y"}, id="g1")], done=True)]
    view.render_messages(messages)
    view.flush_now()

    with qtbot.waitSignal(view.backend.transcript_changed, timeout=1000) as blocker:
        view.set_tool_verbosity(2)
    model = json.loads(blocker.args[0])
    assert model[0]["parts"][0]["steps"][0]["input"] == "x=y"


def test_set_assistant_label_changes_the_assistant_role_label(view, qtbot):
    from SciQLop.components.agents.chat import ChatMessage

    view.set_assistant_label("Claude")
    messages = [ChatMessage(role="assistant", blocks=[], done=True)]
    with qtbot.waitSignal(view.backend.transcript_changed, timeout=1000) as blocker:
        view.render_messages(messages)
        view.flush_now()
    model = json.loads(blocker.args[0])
    assert model[0]["label"] == "Claude"


def test_the_transcript_page_cannot_load_remote_content():
    """Agent output is untrusted: a markdown image ![](https://host/?q=secret)
    would otherwise be fetched as soon as it renders (checked live against a
    local HTTP server). The app store keeps remote access for screenshots."""
    from SciQLop.components.agents.chat.web_view import WebTranscriptView
    from SciQLop.components.appstore.web_appstore_page import AppStorePage
    assert WebTranscriptView.allows_remote_content is False
    assert AppStorePage.allows_remote_content is True


def test_an_old_settings_file_with_a_renderer_still_loads(tmp_path, monkeypatch):
    """`transcript_renderer` is gone with the Qt view it could select."""
    from SciQLop.components.agents.settings import AgentChatSettings
    from SciQLop.components.settings.backend import entry
    monkeypatch.setattr(entry, "SCIQLOP_CONFIG_DIR", str(tmp_path))
    (tmp_path / "agentchatsettings.yaml").write_text("transcript_renderer: native\nrecent_sessions: 12\n")

    settings = AgentChatSettings()

    assert settings.recent_sessions == 12
    assert "transcript_renderer" not in AgentChatSettings.model_fields
    assert entry.take_repair_notices() == []


def test_without_the_browser_the_chat_says_so(view):
    from PySide6.QtWidgets import QLabel
    texts = [label.text() for label in view.findChildren(QLabel)]
    assert any("--no-webengine" in text for text in texts), texts


def test_the_message_model_needs_no_qt():
    import subprocess
    import sys
    code = ("import sys, importlib.util as u;"
            "s = u.spec_from_file_location('m', 'SciQLop/components/agents/chat/messages.py');"
            "m = u.module_from_spec(s); sys.modules['m'] = m; s.loader.exec_module(m);"
            "assert m.ChatMessage(role='user').blocks == [];"
            "assert not [n for n in sys.modules if n.startswith('PySide6')]")
    subprocess.run([sys.executable, "-c", code], check=True, timeout=30)
