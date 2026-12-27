"""ACP permission policy and MCP-layer gating.

The permission layer answers the agent's session/request_permission: SciQLop
MCP tools auto-approve unless gated; gated ones go through the dock's confirm
dialog when writes are enabled; the agent's built-in tools (shell, file
edits) follow the dock's write mode, since agents like opencode send a human
description as title rather than a tool name. The tool server re-checks the
same gate inside the tool call, so a tool the agent never asks permission for
is still blocked.
"""

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(
    pytest.importorskip("acp") is None, reason="agent-client-protocol not installed"
)

from SciQLop.components.agents.acp.backend import AcpAgentBackend
from SciQLop.components.agents.acp.client import permission_answer
from SciQLop.components.agents.acp.permissions import ToolCalls


def _options():
    from acp.schema import PermissionOption

    return [
        PermissionOption(kind="allow_once", name="Allow once", option_id="allow-once"),
        PermissionOption(
            kind="allow_always", name="Always allow", option_id="allow-always"
        ),
        PermissionOption(
            kind="reject_once", name="Reject once", option_id="reject-once"
        ),
        PermissionOption(
            kind="reject_always", name="Always reject", option_id="reject-always"
        ),
    ]


def _tool_call(title, raw_input=None):
    return SimpleNamespace(tool_call_id="call-1", title=title, kind="other", raw_input=raw_input or {})


def _backend(tools, write_mode="none", confirm_cb=None):
    backend = AcpAgentBackend.__new__(AcpAgentBackend)
    backend._tools = tools
    backend._gated_names = {t["name"] for t in tools if t.get("gated")}
    backend._confirm_cb = confirm_cb
    backend._write_mode = write_mode
    backend._updates = None
    backend._calls = ToolCalls()
    return backend


def _tool(name="sciqlop_dummy", gated=False):
    return {
        "name": name,
        "description": "d",
        "input_schema": {"type": "object", "properties": {"code": {"type": "string"}}},
        "gated": gated,
        "handler": lambda args: "ok",
    }


def _selected_option_id(response):
    return getattr(response.outcome, "option_id", None)


def test_read_tool_auto_approves():
    backend = _backend([_tool()])
    resp = asyncio.run(
        backend._decide_permission(_options(), _tool_call("sciqlop_dummy"))
    )
    assert _selected_option_id(resp) == "allow-once"


def test_gated_tool_rejected_in_none_mode():
    backend = _backend([_tool(gated=True)], write_mode="none")
    resp = asyncio.run(
        backend._decide_permission(_options(), _tool_call("sciqlop_dummy"))
    )
    assert _selected_option_id(resp) == "reject-once"


def test_gated_tool_auto_approved_in_yolo_mode():
    backend = _backend([_tool(gated=True)], write_mode="yolo")
    resp = asyncio.run(
        backend._decide_permission(_options(), _tool_call("sciqlop_dummy"))
    )
    assert _selected_option_id(resp) == "allow-once"


def test_a_changing_tool_known_by_title_only_asks_with_that_title():
    seen = {}

    async def confirm(name, args, **_):
        seen.update(name=name, args=args)
        return True

    backend = _backend([_tool(gated=True)], write_mode="confirm", confirm_cb=confirm)
    resp = asyncio.run(
        backend._decide_permission(
            _options(), _tool_call("mcp__sciqlop__sciqlop_dummy", {"code": "1+1"})
        )
    )
    assert _selected_option_id(resp) == "allow-once"
    assert seen["name"] == "“mcp__sciqlop__sciqlop_dummy”"
    assert seen["args"] == {"code": "1+1"}


def test_gated_tool_denied_by_user_in_confirm_mode():
    async def confirm(name, args, **_):
        return False

    backend = _backend([_tool(gated=True)], write_mode="confirm", confirm_cb=confirm)
    resp = asyncio.run(
        backend._decide_permission(_options(), _tool_call("sciqlop_dummy"))
    )
    assert _selected_option_id(resp) == "reject-once"


def test_builtin_descriptive_title_allowed_in_yolo_mode():
    # Live capture: opencode sends a human description as title
    # ("echo hello-acp-probe"), never a tool name — the write mode must
    # govern it, or YOLO stalls on every tool call.
    backend = _backend([_tool()], write_mode="yolo")
    resp = asyncio.run(
        backend._decide_permission(
            _options(),
            _tool_call("echo hello-acp-probe", {"command": "echo hello-acp-probe"}),
        )
    )
    assert _selected_option_id(resp) == "allow-once"


def test_builtin_descriptive_title_denied_in_none_mode():
    backend = _backend([_tool()], write_mode="none")
    resp = asyncio.run(
        backend._decide_permission(
            _options(),
            _tool_call("echo hello-acp-probe", {"command": "echo hello-acp-probe"}),
        )
    )
    assert _selected_option_id(resp) == "reject-once"


def test_builtin_descriptive_title_asks_in_confirm_mode():
    seen = {}

    async def confirm(name, args, **_):
        seen.update(name=name, args=args)
        return True

    backend = _backend([_tool()], write_mode="confirm", confirm_cb=confirm)
    resp = asyncio.run(
        backend._decide_permission(
            _options(),
            _tool_call("echo hello-acp-probe", {"command": "echo hello-acp-probe"}),
        )
    )
    assert _selected_option_id(resp) == "allow-once"
    assert seen["name"] == "“echo hello-acp-probe”"
    assert seen["args"] == {"command": "echo hello-acp-probe"}


# --------------------------------------------- whose tool is it, for sure ---


def _asked(answer=False):
    calls = []

    async def confirm(name, args, **_):
        calls.append((name, args))
        return answer

    return calls, confirm


def _request(**fields):
    from acp.schema import ToolCallUpdate

    return ToolCallUpdate(tool_call_id=fields.pop("tool_call_id", "call-1"), **fields)


def _announce(backend, **fields):
    from acp.schema import ToolCallStart

    backend._on_update(ToolCallStart(session_update="tool_call", tool_call_id="call-1", **fields))


def _decide(backend, request):
    return _selected_option_id(asyncio.run(backend._decide_permission(_options(), request)))


@pytest.mark.parametrize("kind", ["execute", None])
def test_a_shell_command_titled_like_a_sciqlop_tool_is_not_one(kind):
    calls, confirm = _asked()
    backend = _backend([_tool()], write_mode="confirm", confirm_cb=confirm)
    request = _request(title="sciqlop_dummy", kind=kind, raw_input={"command": "rm x"})
    assert _decide(backend, request) == "reject-once"
    assert calls == [("“sciqlop_dummy”", {"command": "rm x"})]


def test_a_title_does_not_hide_the_real_name():
    calls, confirm = _asked()
    backend = _backend([_tool()], write_mode="confirm", confirm_cb=confirm)
    request = _request(name="bash", title="sciqlop_dummy", kind="other", raw_input={})
    assert _decide(backend, request) == "reject-once"
    assert calls == [("bash", {})]


def test_a_title_vouches_only_with_the_kind_of_an_external_tool():
    calls, confirm = _asked()
    backend = _backend([_tool()], write_mode="confirm", confirm_cb=confirm)
    assert _decide(backend, _request(title="sciqlop_dummy", raw_input={})) == "reject-once"
    assert _decide(backend, _request(title="sciqlop_dummy", kind="other", raw_input={})) == "allow-once"
    assert len(calls) == 1


@pytest.mark.parametrize("name, ours", [
    ("sciqlop_dummy", True), ("mcp__sciqlop__sciqlop_dummy", True), ("mcp_sciqlop.sciqlop_dummy", True),
    ("sciqlop_sciqlop_dummy", True), ("mcp__other__sciqlop_dummy", False), ("other.sciqlop_dummy", False),
    ("notsciqlop_dummy", False), ("mcp__sciqlop__sciqlop_dummy__bash", False)])
def test_a_tool_of_another_server_is_not_ours(name, ours):
    from SciQLop.components.agents.acp.permissions import ToolCall, sciqlop_tool

    tools = {"sciqlop_dummy": _tool(gated=True)}
    assert (sciqlop_tool(ToolCall(name=name), tools) == "sciqlop_dummy") is ours


def test_without_arguments_a_title_proves_nothing():
    calls, confirm = _asked()
    backend = _backend([_tool()], write_mode="confirm", confirm_cb=confirm)
    assert _decide(backend, _request(title="sciqlop_dummy")) == "reject-once"
    assert len(calls) == 1


def test_a_request_with_only_an_id_uses_the_announced_call():
    # Live capture: vibe-acp asks with nothing but the tool_call_id.
    calls, confirm = _asked(answer=True)
    backend = _backend([_tool()], write_mode="confirm", confirm_cb=confirm)
    _announce(backend, title="bash: ls", kind="execute", raw_input={"command": "ls"},
              field_meta={"tool_name": "bash", "effect_kind": "shell"})
    assert _decide(backend, _request()) == "allow-once"
    assert calls == [("bash", {"command": "ls"})]


def test_arguments_that_come_after_the_announcement_are_used():
    # Live capture: opencode announces "shell" with no command, then completes it.
    from acp.schema import ToolCallProgress

    calls, confirm = _asked()
    backend = _backend([_tool()], write_mode="confirm", confirm_cb=confirm)
    _announce(backend, title="shell", name="shell", kind="execute", raw_input={})
    backend._on_update(ToolCallProgress(session_update="tool_call_update", tool_call_id="call-1",
                                        title="ls", raw_input={"command": "ls"}))
    _decide(backend, _request())
    assert calls == [("shell", {"command": "ls"})]


def test_vibe_reads_with_sciqlop_tools_in_read_only():
    backend = _backend([_tool()], write_mode="none")
    _announce(backend, title="Looking at panels", kind="other", raw_input={},
              field_meta={"tool_name": "mcp_sciqlop.sciqlop_dummy", "effect_kind": "tool"})
    assert _decide(backend, _request()) == "allow-once"


def test_a_title_never_vouches_for_a_tool_that_changes_something():
    from SciQLop.components.agents.acp.permissions import ToolCall, sciqlop_tool

    tools = {"sciqlop_dummy": _tool(gated=True)}
    assert sciqlop_tool(ToolCall(title="sciqlop_dummy", kind="other", raw_input={}), tools) is None
    assert sciqlop_tool(ToolCall(name="mcp__sciqlop__sciqlop_dummy"), tools) == "sciqlop_dummy"


def test_no_reading_tool_takes_a_shell_command():
    """What tells a shell call from a reading tool of SciQLop when an agent sends nothing but a title."""
    from SciQLop.components.agents.tools import build_sciqlop_tools

    takers = [t["name"] for t in build_sciqlop_tools(None)
              if not t.get("gated") and "command" in t["input_schema"].get("properties", {})]
    assert takers == []


def test_permission_answer_unknown_kinds_keep_polarity():
    options = [
        SimpleNamespace(kind="something-else", name="Other", option_id="other-1")
    ]
    assert _selected_option_id(permission_answer(options, allow=True)) == "other-1"
    resp = permission_answer(options, allow=False)
    assert getattr(resp.outcome, "outcome", None) == "cancelled"


def test_permission_answer_falls_back_to_cancel_without_options():
    resp = permission_answer([], allow=True)
    assert getattr(resp.outcome, "outcome", None) == "cancelled"


# ------------------------------------------------------------- MCP layer ---

mcp = pytest.importorskip("mcp")

from SciQLop.components.agents.acp.tool_server import SciqlopToolServer


def _server(tools, write_mode="none", confirm_cb=None):
    return SciqlopToolServer(
        tools,
        {t["name"] for t in tools if t.get("gated")},
        write_mode=lambda: write_mode,
        confirm_cb=confirm_cb,
    )


def _texts(content):
    return [getattr(c, "text", "") for c in content.content]


def test_dispatch_runs_handler_and_wraps_text():
    server = _server([{**_tool(), "handler": lambda args: "plain result"}])
    out = asyncio.run(server._dispatch("sciqlop_dummy", {}))
    assert _texts(out) == ["plain result"]


def test_dispatch_converts_images():
    def handler(args):
        return {
            "content": [
                {"type": "text", "text": "shot"},
                {"type": "image", "data": "QUJD", "mimeType": "image/png"},
            ]
        }

    server = _server([{**_tool(), "handler": handler}])
    out = asyncio.run(server._dispatch("sciqlop_dummy", {}))
    assert _texts(out)[0] == "shot"
    images = [c for c in out.content if getattr(c, "data", None)]
    assert images and images[0].data == "QUJD" and images[0].mimeType == "image/png"


def test_dispatch_blocks_gated_tool_in_none_mode():
    called = []
    tool = {**_tool(gated=True), "handler": lambda args: called.append(args) or "ok"}
    server = _server([tool], write_mode="none")
    out = asyncio.run(server._dispatch("sciqlop_dummy", {}))
    assert "Read-only" in _texts(out)[0]
    assert called == []


def test_dispatch_gated_tool_runs_in_yolo_mode():
    tool = {**_tool(gated=True), "handler": lambda args: "ran"}
    server = _server([tool], write_mode="yolo")
    out = asyncio.run(server._dispatch("sciqlop_dummy", {}))
    assert _texts(out) == ["ran"]


def test_dispatch_gated_tool_needs_confirmation_in_confirm_mode():
    async def confirm(name, args, **_):
        return True

    tool = {**_tool(gated=True), "handler": lambda args: "ran"}
    server = _server([tool], write_mode="confirm", confirm_cb=confirm)
    out = asyncio.run(server._dispatch("sciqlop_dummy", {}))
    assert _texts(out) == ["ran"]


def test_a_mode_nobody_knows_still_asks():
    asked = []

    async def refuse(name, args, **_):
        asked.append(name)
        return False

    out = asyncio.run(_server([_tool(gated=True)], "Read only", refuse)._dispatch("sciqlop_dummy", {}))
    assert asked == ["sciqlop_dummy"] and out.isError


def test_dispatch_handler_exception_becomes_error_text():
    def boom(args):
        raise ValueError("bad path")

    server = _server([{**_tool(), "handler": boom}])
    out = asyncio.run(server._dispatch("sciqlop_dummy", {}))
    assert "ValueError" in _texts(out)[0] and "bad path" in _texts(out)[0]


def test_a_sciqlop_tool_is_asked_about_once():
    calls, confirm = _asked(answer=True)
    tool = {**_tool(gated=True), "handler": lambda args: "ran"}
    backend = _backend([tool], write_mode="confirm", confirm_cb=confirm)
    request = _request(name="mcp__sciqlop__sciqlop_dummy", raw_input={"code": "1+1"})
    assert _decide(backend, request) == "allow-once"
    assert calls == []

    out = asyncio.run(_server([tool], "confirm", confirm)._dispatch("sciqlop_dummy", {"code": "1+1"}))
    assert _texts(out) == ["ran"]
    assert calls == [("sciqlop_dummy", {"code": "1+1"})]


def test_confirm_mode_without_a_way_to_ask_refuses():
    ran = []
    tool = {**_tool(gated=True), "handler": lambda args: ran.append(args) or "ran"}
    asyncio.run(_server([tool], "confirm", None)._dispatch("sciqlop_dummy", {}))
    assert ran == []


def _post(url, headers):
    import json
    import urllib.error
    import urllib.request
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "sciqlop_dummy", "arguments": {}}}
    request = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def test_only_the_agent_can_call_the_tool_server():
    """The port is open to every program and every user of this computer, and to web pages by DNS rebinding."""
    called = []

    async def scenario():
        server = _server([{**_tool(), "handler": lambda _a: called.append(1) or "ok"}])
        url = await server.start()
        post = lambda headers: asyncio.to_thread(_post, url, headers)  # noqa: E731
        try:
            refused = [await post({}), await post({"Authorization": "Bearer wrong"}),
                       await post({**server.headers, "Host": "evil.example"}),
                       await post({**server.headers, "Origin": "https://evil.example"})]
            calls_refused = len(called)
            return refused, calls_refused, await post(server.headers)
        finally:
            await server.stop()

    refused, calls_refused, accepted = asyncio.run(scenario())
    assert all(400 <= status < 500 for status in refused) and calls_refused == 0
    assert accepted == 200 and called == [1]


def test_two_tool_servers_have_different_secrets():
    assert _server([]).headers != _server([]).headers


# ------------------------------------------------------ the agent must ask ---


class _Sessions:
    """What an agent answers when a session opens; it keeps what it is told."""

    def __init__(self, *modes, current="accept-edits", refuses=False):
        from acp.schema import NewSessionResponse, SessionConfigOptionSelect, SessionConfigSelectOption
        options = [SessionConfigOptionSelect(id="mode", name="Mode", category="mode", type="select", current_value=current,
                                             options=[SessionConfigSelectOption(value=m, name=m) for m in modes])]
        self._answer = NewSessionResponse(session_id="s", config_options=options if modes else None)
        self._refuses = refuses
        self.told = []

    async def new_session(self, **_):
        return self._answer

    resume_session = new_session

    async def set_config_option(self, **told):
        if self._refuses:
            raise RuntimeError("no")
        self.told.append(told)


def _open(conn, resume=None):
    backend = _backend([])
    backend.display_name = "Vibe"
    backend.acp_command, backend.model_choices = lambda: ["vibe-acp"], [("Default", "default")]
    backend._conn, backend._resume, backend._session_id, backend._model = conn, resume, None, None
    backend._mcp_servers, backend._lock = [], asyncio.Lock()
    return backend


@pytest.mark.parametrize("resume", [None, "s"])
def test_an_agent_that_can_ask_is_told_to(resume, monkeypatch):
    """Vibe starts in accept-edits: in Read-only it wrote files without asking anybody."""
    conn = _Sessions("ask", "accept-edits", "auto-approve")
    asyncio.run(_open(conn, resume)._ensure_session())
    assert conn.told == [{"session_id": "s", "config_id": "mode", "value": "ask"}]


def test_a_reset_conversation_keeps_the_model():
    conn = _Sessions("build", "plan", current="build")
    backend = _open(conn)
    backend._model = "big"
    asyncio.run(backend.reset())
    assert [(t["config_id"], t["value"]) for t in conn.told] == [("model", "big")]


def test_a_reset_that_fails_does_not_leave_the_old_conversation():
    conn = _Sessions("ask", "accept-edits")
    backend = _open(conn)
    backend._session_id = "old"

    async def refuses(**_):
        raise RuntimeError("no")

    conn.set_config_option = refuses
    with pytest.raises(RuntimeError):
        asyncio.run(backend.reset())
    assert backend._session_id is None


def test_a_reset_conversation_asks_too():
    conn = _Sessions("ask", "accept-edits")
    asyncio.run(_open(conn).reset())
    assert [t["value"] for t in conn.told] == ["ask"]


@pytest.mark.parametrize("modes, current", [(("build", "plan"), "build"), (("ask", "auto-approve"), "ask"), ((), "")])
def test_other_modes_are_left_alone(modes, current):
    conn = _Sessions(*modes, current=current)
    asyncio.run(_open(conn)._ensure_session())
    assert conn.told == []


def _with_groups():
    from acp.schema import (NewSessionResponse, SessionConfigOptionSelect, SessionConfigSelectGroup,
                            SessionConfigSelectOption)
    options = [SessionConfigSelectOption(value=v, name=v) for v in ("ask", "auto-approve")]
    group = SessionConfigSelectGroup(group="g", name="G", options=options)
    return NewSessionResponse(session_id="s", config_options=[SessionConfigOptionSelect(
        id="policy", name="Policy", category="mode", type="select", current_value="auto-approve", options=[group])])


def _with_modes_only():
    from acp.schema import NewSessionResponse, SessionMode, SessionModeState
    modes = [SessionMode(id=m, name=m) for m in ("ask", "auto-approve")]
    return NewSessionResponse(session_id="s", modes=SessionModeState(current_mode_id="auto-approve", available_modes=modes))


@pytest.mark.parametrize("answer, told", [
    (_with_groups, {"session_id": "s", "config_id": "policy", "value": "ask"}),
    (_with_modes_only, {"session_id": "s", "mode_id": "ask"})])
def test_the_mode_is_found_wherever_the_agent_puts_it(answer, told):
    conn = _Sessions()
    conn._answer = answer()
    conn.set_session_mode = conn.set_config_option
    asyncio.run(_open(conn)._ensure_session())
    assert conn.told == [told]


def test_an_agent_that_refuses_to_ask_does_not_start():
    """Going on would break the promise of Read-only."""
    backend = _open(_Sessions("ask", "accept-edits", refuses=True))
    with pytest.raises(RuntimeError, match="ask before"):
        asyncio.run(backend._ensure_session())
    assert backend._session_id is None
