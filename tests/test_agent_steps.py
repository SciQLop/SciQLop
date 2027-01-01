"""What the agent did: steps with their outcome, plans, failures."""
import asyncio

import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (_GatedBackend, _run, _send, _shown, _start_turn_in_a, dock,  # noqa: F401
                                           loop)

pytest.importorskip("acp")


# ------------------------------------------------------------ the messages

def _message(*blocks, done=True):
    from SciQLop.components.agents.chat.messages import ChatMessage, append_block
    message = ChatMessage(role="assistant", done=done)
    for block in blocks:
        append_block(message, block)
    return message


def _step(**fields):
    from SciQLop.components.agents.chat import ToolActivityBlock
    return ToolActivityBlock(**fields)


def test_what_comes_later_about_a_step_completes_it():
    message = _message(_step(tool_name="shell", tool_use_id="1"), _step(tool_use_id="1", tool_input={"command": "ls"}),
                       _step(tool_use_id="1", result="a.txt", failed=False))
    [step] = message.blocks
    assert (step.tool_name, step.tool_input, step.result, step.failed) == ("shell", {"command": "ls"}, "a.txt", False)


def test_a_new_plan_replaces_the_one_before_in_place():
    from SciQLop.components.agents.chat import PlanBlock, PlanEntry, TextBlock
    message = _message(PlanBlock([PlanEntry("load", "in_progress")]), TextBlock("hello"),
                       PlanBlock([PlanEntry("load", "completed"), PlanEntry("plot", "pending")]))
    assert [type(b).__name__ for b in message.blocks] == ["PlanBlock", "TextBlock"]
    assert [e.status for e in message.blocks[0].entries] == ["completed", "pending"]


# ------------------------------------------------------ what ACP agents say

def _acp_updates():
    """The shapes opencode 2.6 and Vibe sent on 2026-12-25."""
    from acp.schema import (AgentMessageChunk, AgentPlanUpdate, AgentThoughtChunk, PlanEntry, TextContentBlock,
                            ToolCallProgress, ToolCallStart)
    text = lambda t: TextContentBlock(type="text", text=t)  # noqa: E731
    start = lambda **f: ToolCallStart(session_update="tool_call", **f)  # noqa: E731
    more = lambda **f: ToolCallProgress(session_update="tool_call_update", **f)  # noqa: E731
    plan = lambda status: AgentPlanUpdate(  # noqa: E731
        session_update="plan", entries=[PlanEntry(content="look", priority="high", status=status)])
    return [
        AgentThoughtChunk(session_update="agent_thought_chunk", content=text("hmm")),
        plan("pending"),
        start(tool_call_id="1", title="shell", name="shell", kind="execute", raw_input={}),
        more(tool_call_id="1", title="ls", raw_input={"command": "ls"}),
        more(tool_call_id="1", status="failed", raw_output="no such file"),
        start(tool_call_id="2", title="bash: ls", kind="execute", raw_input={"command": "ls"},
              field_meta={"tool_name": "bash"}),
        more(tool_call_id="2", status="completed", raw_output={"stdout": "a.txt", "stderr": "", "truncated": False}),
        start(tool_call_id="3", title="Listing the folder", kind="execute"),
        start(tool_call_id="4", title="Searching for relevant tools", kind="other", status="completed",
              raw_input={"mode": "details"}, field_meta={"tool_name": "search_tool_functions"}),
        start(tool_call_id="5", title="execute", name="execute", kind="other", raw_input={}),
        more(tool_call_id="5", raw_input={"code": "tools.sciqlop…"}),
        more(tool_call_id="5", status="completed", raw_output={"metadata": {"toolCalls": [
            {"tool": "search", "status": "completed", "input": {"query": "plot"}},
            {"tool": "sciqlop.sciqlop_create_panel", "status": "completed", "input": {}},
            {"tool": "sciqlop.sciqlop_plot_product", "status": "failed", "input": {"product": "a//b"}}]}}),
        plan("completed"),
        AgentMessageChunk(session_update="agent_message_chunk", content=text("done")),
    ]


def _seen(message):
    from SciQLop.components.agents.chat import PlanBlock, ToolActivityBlock
    return [(b.tool_name, b.tool_input, b.result, b.failed) if isinstance(b, ToolActivityBlock)
            else [(e.text, e.status) for e in b.entries] if isinstance(b, PlanBlock)
            else b.text for b in message.blocks]


_EXPECTED = ["hmm", [("look", "completed")],
             ("shell", {"command": "ls"}, "no such file", True),
             ("bash", {"command": "ls"}, "a.txt", False),
             ("shell", {"title": "Listing the folder"}, None, None),
             ("search_tool_functions", {"mode": "details"}, None, False),
             ("sciqlop_create_panel", {}, None, False), ("sciqlop_plot_product", {"product": "a//b"}, None, True),
             "done"]


def test_acp_steps_carry_their_name_input_and_outcome(tmp_path):
    from SciQLop.components.agents.acp.stream import AcpStreamTranslator
    stream = AcpStreamTranslator(tmp_path)
    blocks = [b for update in _acp_updates() for b in stream.feed(update)] + stream.flush()
    assert _seen(_message(*[b for b in blocks if b is not None])) == _EXPECTED


def test_a_stored_conversation_shows_the_same(tmp_path):
    from SciQLop.components.agents.acp.sessions import replay_to_messages
    [message] = replay_to_messages(_acp_updates(), tmp_path)
    assert _seen(message) == _EXPECTED


@pytest.mark.parametrize("mode, answer, reason", [("none", None, "Read-only"), ("confirm", False, "did not allow")])
def test_a_refused_action_says_so_in_its_step(mode, answer, reason):
    from acp.schema import PermissionOption, ToolCallProgress, ToolCallUpdate
    from .test_agent_acp_permissions import _backend

    async def confirm(name, arguments, **_):
        return answer

    async def scenario():
        backend = _backend([], write_mode=mode, confirm_cb=confirm)
        backend._updates = asyncio.Queue()
        await backend._decide_permission(
            [PermissionOption(option_id="no", name="No", kind="reject_once")],
            ToolCallUpdate(tool_call_id="1", title="rm", name="shell", raw_input={"command": "rm x"}))
        backend._on_update(ToolCallProgress(session_update="tool_call_update", tool_call_id="1", status="failed",
                                            raw_output="Tool execution aborted"))
        return [backend._updates.get_nowait() for _ in range(backend._updates.qsize())]

    [refusal] = asyncio.run(scenario())
    assert refusal.tool_use_id == "1" and refusal.failed is True and reason in refusal.result


# ----------------------------------------------------- tools report errors

def test_an_error_of_a_tool_is_reported_as_an_error():
    from SciQLop.components.agents.tools._builder import _error_content, _text_tool
    assert _error_content("no")["isError"] is True and _error_content("no")["is_error"] is True

    def boom(_payload):
        raise ValueError("bad path")

    result = asyncio.run(_text_tool("t", "d", {}, boom)["handler"]({}))
    assert result["isError"] is True


@pytest.mark.parametrize("success", [True, False])
def test_code_that_raises_is_a_failed_step(monkeypatch, success):
    import concurrent.futures
    from types import SimpleNamespace
    from SciQLop.components.agents.tools import _builder
    from .cell_results import cell_result, failure

    def submit(_code):
        future = concurrent.futures.Future()
        future.set_result(cell_result() if success else cell_result(failure("ZeroDivisionError")))
        return future

    monkeypatch.setattr(_builder, "_kernel_manager", lambda: SimpleNamespace(run_cell=submit))
    result = asyncio.run(_builder._exec_python_tool()["handler"]({"code": "1/0"}))
    assert bool(result.get("isError")) is not success


@pytest.mark.parametrize("summary, failed", [("[3] ok\nresult: error", False), ("[3] error\nboom", True),
                                             ("error: index 9 out of range (0..2)", True)])
def test_a_notebook_cell_that_fails_is_a_failed_step(summary, failed):
    from SciQLop.components.agents.tools.notebooks import failed as cell_failed
    assert cell_failed(summary) is failed


@pytest.mark.parametrize("handler, failed", [
    (lambda a: "fine", False),
    (lambda a: {"content": [{"type": "text", "text": "no"}], "isError": True}, True),
    (lambda a: 1 / 0, True)])
def test_the_tool_server_passes_errors_on(handler, failed):
    from .test_agent_acp_permissions import _server, _tool
    result = asyncio.run(_server([{**_tool(), "handler": handler}])._dispatch("sciqlop_dummy", {}))
    assert result.isError is failed


# ------------------------------------------------------------- the model

def _parts(message, opened=None):
    from SciQLop.components.agents.chat.render_model import transcript_model
    return transcript_model([message], opened=opened or {}, role_labels={"assistant": "Claude"})[0]["parts"]


def test_a_step_reads_in_plain_words():
    steps = _parts(_message(
        _step(tool_name="sciqlop_plot_product", tool_input={"name": "P", "product": "speasy//amda//MMS1//FGM b_gse"},
              result="ok", failed=False),
        _step(tool_name="mcp__sciqlop__sciqlop_exec_python", tool_input={"code": "\nx = 1\ny = 2"},
              result="error: Traceback (most recent call last)\nNameError: x", failed=True),
        _step(tool_name="read_file", tool_input={"filePath": "/home/me/notes.txt"}, result="File not found\nsorry",
              failed=True),
        _step(tool_name="mcp__other__read_mail", tool_input={"id": 3}, result="hi"), done=False))
    assert [(s["label"], s["detail"], s["state"], s["problem"]) for s in steps] == [
        ("Plotted a product", "FGM b_gse", "done", ""), ("Run code in your session", "x = 1 …", "failed", "NameError: x"),
        ("Read a file", "notes.txt", "failed", "File not found"), ("read mail (other)", "", "unknown", "")]


@pytest.mark.parametrize("name", ["sciqlop_exec_python", "mcp__sciqlop__sciqlop_exec_python",
                                  "mcp_sciqlop.sciqlop_exec_python", "sciqlop_sciqlop_exec_python"])
def test_a_tool_of_sciqlop_is_known_under_every_name_agents_give_it(name):
    [step] = _parts(_message(_step(tool_name=name, failed=False)))
    assert step["label"] == "Ran code"


@pytest.mark.parametrize("name", ["mcp__other__sciqlop_exec_python", "mcp__other__read", "other.bash", "mcp__sciqlop_evil__read"])
def test_a_tool_of_another_server_never_gets_the_words_of_a_known_one(name):
    from SciQLop.components.agents.chat.tool_words import wants
    [step] = _parts(_message(_step(tool_name=name, tool_input={"code": "x", "file_path": "y"}, failed=False)))
    assert wants(name) is None
    assert step["label"] == name.split("__")[-1].split(".")[-1].replace("_", " ") + " (other)".replace(
        "other", "sciqlop_evil" if "evil" in name else "other") and step["detail"] == ""


def test_a_permission_names_only_an_exact_tool():
    """The card decides something: a name that merely ends like a known tool must show as it is."""
    from SciQLop.components.agents.chat.tool_words import wants
    assert wants("bash") == "run a shell command" and wants("sciqlop_exec_python") == "run code in your session"
    assert wants("mcp__sciqlop__sciqlop_exec_python") is None


def test_only_an_open_step_carries_its_input_and_result():
    message = _message(_step(tool_name="sciqlop_exec_python", tool_input={"code": "x"}, result="y" * 5000, id="s"))
    [closed] = _parts(message)
    assert closed["open"] is False and "input" not in closed and "result" not in closed
    [step] = _parts(message, {"s": True})
    assert step["input"] == "x" and step["result"].startswith("y" * 4000) and len(step["result"]) < 4100


def test_a_step_without_an_outcome_runs_only_while_the_answer_comes():
    states = [_parts(_message(_step(tool_name="shell"), done=done))[0]["state"] for done in (False, True)]
    assert states == ["running", "unknown"]


def _steps(count):
    from SciQLop.components.agents.chat import ThinkingBlock
    return [b for i in range(count) for b in (ThinkingBlock(f"t{i}", complete=True, id=f"t{i}"),
                                              _step(tool_name="shell", failed=i == 1, id=f"s{i}"))]


def test_many_steps_fold_once_the_answer_is_done():
    """With the thinking between them: opencode and Vibe think before every step."""
    assert len(_parts(_message(*_steps(4), done=False))) == 8
    assert len(_parts(_message(*_steps(3)))) == 6
    [group] = _parts(_message(*_steps(7)))
    assert (group["type"], group["open"], group["label"], group["parts"]) == ("group", False, "7 steps, 1 failed", [])
    [group] = _parts(_message(*_steps(7)), {group["id"]: True})
    assert [p["type"] for p in group["parts"]] == ["thinking", "step"] * 7


def test_a_group_with_an_open_step_stays_open():
    [group] = _parts(_message(*_steps(4)), {"s2": True})
    assert group["open"] is True


def test_thinking_folds_once_the_answer_goes_on():
    from SciQLop.components.agents.chat import TextBlock, ThinkingBlock
    [part] = _parts(_message(ThinkingBlock("hmm", id="t"), done=False))
    assert part == {"type": "thinking", "id": "t", "label": "Thinking…", "open": True, "text": "hmm"}
    part = _parts(_message(ThinkingBlock("hmm", id="t"), TextBlock("so"), done=False))[0]
    assert part == {"type": "thinking", "id": "t", "label": "Thought", "open": False, "text": ""}
    assert _parts(_message(ThinkingBlock("hmm", id="t"), TextBlock("so")), {"t": True})[0]["text"] == "hmm"


def test_a_plan_is_a_list():
    from SciQLop.components.agents.chat import PlanBlock, PlanEntry
    assert _parts(_message(PlanBlock([PlanEntry("load", "completed")]))) == [
        {"type": "plan", "entries": [{"text": "load", "status": "completed"}]}]


# ----------------------------------------------------- a failed answer

def _failing(monkeypatch, error):
    asked = []

    async def ask(self, prompt, image_paths=None):
        from SciQLop.components.agents.chat import TextBlock
        asked.append(prompt)
        yield TextBlock("half an answer")
        if len(asked) == 1:
            raise error

    monkeypatch.setattr(_GatedBackend, "ask", ask)
    return asked


def _texts(session):
    return [b.text for m in session.messages for b in m.blocks]


@pytest.mark.parametrize("error, text", [(RuntimeError("the limit is reached"), "the limit is reached"),
                                         (KeyError("x"), "KeyError: 'x'"), (ValueError(), "ValueError")])
def test_a_failure_says_why_without_python_words(dock, loop, monkeypatch, error, text):
    _failing(monkeypatch, error)
    _send(dock, loop, "hello")
    assert _texts(_shown(dock))[-1] == text


def test_try_again_replaces_the_failed_answer_and_goes_before_the_queue(dock, loop, monkeypatch):
    asked = _failing(monkeypatch, RuntimeError("no"))
    dock._input.setPlainText("first")
    dock._on_send()
    dock._input.setPlainText("second")
    dock._on_send()
    _run(loop)
    session = _shown(dock)
    assert asked == ["first"] and session.messages[-1].retry

    dock._transcript.backend.try_again()
    _run(loop)
    _run(loop)
    assert asked == ["first", "first", "second"]
    assert _texts(session) == ["first", "half an answer", "second", "half an answer"]


def test_only_the_last_failure_can_be_tried_again():
    from SciQLop.components.agents.chat import ChatMessage
    from SciQLop.components.agents.chat.render_model import transcript_model
    messages = [ChatMessage("error", retry=True), ChatMessage("user"), ChatMessage("error", retry=True)]
    assert [m["retry"] for m in transcript_model(messages, opened={}, role_labels={})] == [False, False, True]


def test_a_stopped_answer_is_marked_in_the_conversation(dock, loop):
    session = _start_turn_in_a(dock, loop)
    dock._on_stop()
    _run(loop)
    assert session.messages[-1].role == "assistant" and session.messages[-1].note == "Stopped."


def test_a_message_can_be_copied(dock, loop):
    from PySide6.QtGui import QGuiApplication
    from SciQLop.components.agents.chat import ChatMessage, TextBlock
    dock._transcript.render_messages([ChatMessage("user", [TextBlock("a")]),
                                      ChatMessage("assistant", [TextBlock("**b**"), _step(tool_name="x"),
                                                                TextBlock("c")])])
    dock._transcript.flush_now()
    dock._transcript.backend.copy_message(1)
    assert QGuiApplication.clipboard().text() == "**b**\n\nc"


def test_an_export_names_the_assistant():
    from SciQLop.components.agents.chat import ChatMessage, TextBlock
    from SciQLop.components.agents.chat.export_md import transcript_to_markdown
    assert "## Vibe" in transcript_to_markdown([ChatMessage("assistant", [TextBlock("hi")])], title="t", assistant="Vibe")
