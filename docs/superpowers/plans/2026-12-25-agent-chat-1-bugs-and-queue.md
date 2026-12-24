# Agent chat, part 1: bugs, Stop and the queue. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** no message is lost, no agent acts without the permission its mode promises, Stop always stops, and messages can wait in a queue.

**Architecture:** three permission fixes (ACP core, SciQLop's tool server, Claude plugin), then a small widget-free `Conversation` object that keeps drafts and the queue when the agent process behind them goes away. The dock only wires it.

**Tech Stack:** Python, PySide6, asyncio (qasync), agent-client-protocol, claude-agent-sdk, pytest.

**Spec:** `docs/superpowers/specs/2026-12-25-agent-chat-step-1-design.md`, line 1 of "Order of the work". Parts 2 to 6 get their own plan when the part before is done.

## Global Constraints

- SciQLop: work and commit on `main`, never push. Plugins: `../plugins_sciqlop`, `main` only, never push; other people's changes there (`cdf_workbench`, `sciqlop_radio/uv.lock`, `docs/`) stay untouched: commit with explicit paths.
- Run with `.venv/bin/python -m pytest`; never `uv sync`, never `uv run`. One full suite at a time.
- Published names keep their signatures: `AgentBackend`, `BackendContext`, block classes, `ensure_agent_dock`, `AgentChatDock`, `draft_agent_conversation`.
- A backend may lack every optional method; the dock reads them with `getattr`.
- Each bug has a test that fails first.

## Review Focus

- A permission request whose arguments never came (no `raw_input`): treated as the agent's own tool, never as SciQLop's. Task 1.
- The user's own Claude settings allow a shell command: still refused in Read-only. Task 3.
- Stop pressed while a permission dialog is open: the answer ends, the dialog goes away. Task 5.
- An answer fails in a conversation off screen, with messages queued: they are there when it is opened again. Task 7.
- Images in a draft or a queued message: they come back with the text. Tasks 6 and 7.

---

### Task 1: An ACP request is a SciQLop tool only when that is certain

What agents send, captured on 2026-12-25: opencode 2.6.7 sends `name`, `kind`, `raw_input`, and a title that is the command itself. Vibe sends **only** `tool_call_id`; the rest came before in `ToolCallStart` (`field_meta["tool_name"]`, `kind`, `raw_input`).

**Files:** Create `SciQLop/components/agents/acp/permissions.py`. Modify `acp/backend.py` (`_on_update`, `_decide_permission`), `acp/client.py` (docstring). Test `tests/test_agent_acp_permissions.py`.

**Interfaces produced:**
- `ToolCalls.remember(update) -> None`, `ToolCalls.complete(request) -> ToolCall`: merges a request with what was announced under its id. The request wins where it has a value.
- `ToolCall(title: str, name: str, kind: Optional[str], raw_input: Optional[dict])`, frozen. `name` is `update.name`, else `field_meta["tool_name"]`, else "".
- `sciqlop_tool(call: ToolCall, tools: dict[str, dict]) -> Optional[str]`: the tool's name when certain. Certain means: last part (after `__`, `.` or `/`) of `call.name`, or of `call.title` only when `name` is empty, is a known tool; `kind` is None or "other"; `raw_input` is a dict whose keys are all in the tool's `input_schema["properties"]`.

- [ ] Tests, failing first:
  - `test_a_shell_command_titled_like_a_sciqlop_tool_is_not_one`: title "sciqlop_dummy", kind "execute", input `{"command": "rm x"}`, mode "confirm", callback answers False → rejected, callback called once. Same without `kind`.
  - `test_a_title_does_not_hide_the_real_name`: name "bash", title "sciqlop_dummy" → callback asked.
  - `test_without_arguments_a_title_proves_nothing`: title only, no `raw_input` → callback asked.
  - `test_a_request_with_only_an_id_uses_the_announced_call`: after `_on_update(ToolCallStart(title="bash: ls", kind="execute", raw_input={"command": "ls"}, …))`, the callback receives name "bash: ls" and `{"command": "ls"}`.
  - `test_vibe_reads_with_sciqlop_tools_in_read_only`: `field_meta={"tool_name": "mcp_sciqlop.sciqlop_dummy"}`, `raw_input={}`, mode "none", tool not gated → allowed.
  - `test_no_sciqlop_tool_takes_a_shell_command`: no tool of the real tool list has `command` in its properties.
- [ ] Implement. The remembered calls are cleared at the start of each `ask()`.
- [ ] `pytest tests/test_agent_acp_permissions.py tests/test_agent_acp_stream.py` passes. Commit `fix(agents): …`.

### Task 2: One call, one question

SciQLop's tool server already checks every call of a gated tool, and there the tool is known for sure. So an ACP request for a SciQLop tool that is certain goes through in "confirm" mode without a question, and the server asks. (Replaces the spec's "an Allow once also covers the same call": same result, nothing to match.)

**Files:** Modify `acp/backend.py`, `acp/tool_server.py`. Test `tests/test_agent_acp_permissions.py`.

- [ ] Tests, failing first:
  - `test_a_sciqlop_tool_is_asked_about_once`: mode "confirm"; `_decide_permission` allows without calling the callback; `_dispatch` of the same call calls it once.
  - `test_confirm_mode_without_a_way_to_ask_refuses`: `_server(confirm_cb=None, write_mode="confirm")` → handler not called.
  - Read-only still refuses the request, auto-approve still allows it (existing tests).
- [ ] Implement, adapt the two tests that expected the question in `_decide_permission`. Commit.

### Task 3: Claude's own tools follow the mode (plugin)

**Files:** Modify `../plugins_sciqlop/sciqlop_claude/sciqlop_claude/backend.py` (`_ensure_client`, `_permission_check`). Test `sciqlop_claude/tests/test_own_tools_permission.py`.

**Decisions:**
- `_CHANGES_NOTHING`: Read, Glob, Grep, LS, NotebookRead, WebSearch, WebFetch, Skill, ToolSearch, TodoWrite, Task, Agent, TaskOutput, EnterPlanMode, ExitPlanMode. Never asked, in any mode. A sub-agent's own calls are checked one by one.
- A SciQLop tool is one whose full name is `mcp__sciqlop__<known name>`; not gated → allowed. Everything else follows the mode: refused, asked, allowed.
- `permission_mode="default"` is passed, so that a default mode in the user's Claude settings (auto, bypass) doesn't apply here.
- Rules in the user's Claude settings can allow a call before `can_use_tool` runs. So a `PreToolUse` hook refuses, in Read-only, what isn't in `_CHANGES_NOTHING` or an ungated SciQLop tool. Bash is refused as a whole there. In "confirm", the user's own rules hold.
- What the callback shows as name: `context.display_name`, else the tool's name.

- [ ] Tests, failing first: Bash, Write, `mcp__other__sciqlop_list_panels` → refused in "none", asked in "confirm" (refusal respected), allowed in "yolo" without a question. Read, Skill → allowed in the three modes without a question. The hook refuses Bash in "none", says nothing in the two others, follows `set_write_mode` without a new client. The options hold `permission_mode == "default"` and the hook. No callback at all wired → Bash refused in "confirm".
- [ ] Implement, run the plugin's tests with SciQLop's `.venv`.
- [ ] Check with the real CLI, in an empty folder: "run `echo hi > probe.txt`" in the three modes, and Read-only with a `Bash(echo:*)` allow rule in the project's settings. The file exists only where it should.
- [ ] Commit in plugins_sciqlop, no push.

### Task 4: Small defects of the dock and of Albert and Copilot

**Files:** Modify `chat_dock.py` (`_on_send`, `_run_turn`), `sciqlop_albert/…/backend.py`, `sciqlop_copilot/…/backend.py`. Tests `tests/test_agent_parallel_sessions.py`, the two plugins' tests.

- [ ] `test_a_message_sent_during_an_answer_is_not_lost`: `_send` while running → the text is still in the input box.
- [ ] `test_an_agent_without_session_ids_answers_without_an_error`: a backend with no `current_session_id` → no message with role "error". `_run_turn` uses `_live_session_id(session)`.
- [ ] The two plugins get `current_session_id() -> None`, for SciQLop 0.13 and 0.14 already installed.
- [ ] Commit in each repository.

### Task 5: Stop always stops, and a failed answer is known as such

**Files:** Modify `chat_dock.py`, `acp/backend.py` (`ask`). Tests `tests/test_agent_parallel_sessions.py`, `tests/test_agent_acp_permissions.py` neighbours using `tests/acp_fake_agent.py`.

**Interfaces produced:** `class TurnEnd(Enum): DONE, STOPPED, FAILED` in `chat/conversation.py`; `_AgentSession.stopping: bool`; `_STOP_GRACE_S = 3.0` in `chat_dock.py`. `_run_turn` ends in `self._turn_ended(session, end: TurnEnd)`.

- [ ] `test_stop_ends_an_answer_whose_agent_ignores_it` (backend whose `cancel()` does nothing, grace patched to 0.05): turn over, "(cancelled)" shown, a new message is answered.
- [ ] `test_stop_closes_the_permission_question`: the waiting `confirm_cb` returns False and no dialog is left.
- [ ] `test_an_acp_refusal_is_an_error`: `stop_reason` "refusal", "max_tokens" or "max_turn_requests" → `ask()` raises `RuntimeError` with one sentence a user understands; "cancelled" and "end_turn" don't.
- [ ] Implement; commit.

### Task 6: A conversation keeps its unsent text

**Files:** Create `SciQLop/components/agents/chat/conversation.py`. Modify `chat_dock.py`, `chat/view.py` (`ChatInput`). Tests `tests/test_agent_conversation.py`, `tests/test_agent_parallel_sessions.py`.

**Interfaces produced:**
- `Message(text: str, images: tuple[str, ...] = ())`, frozen; false when empty.
- `Conversation`: `draft: Message`, `queue: list[Message]`, `paused: bool`.
- `Conversations.of(agent: str, session_id: Optional[str]) -> Conversation`; `.identify(agent, session_id)`: the new conversation (id None) gets its id; `.forget(agent, session_id)`; `.unsent() -> list[str]`.
- `ChatInput.payload() -> Message` (doesn't clear), `ChatInput.set_payload(message)`. `take_payload` stays.

- [ ] Tests: text and image typed in A, go to B (empty box), back to A: both there. Same between two agents, and for a new conversation not sent yet. Deleting a conversation forgets it. At `close_backends()`, `unsent()` texts, queued ones included, are added to the prompt history.
- [ ] Implement; commit.

### Task 7: The queue

**Files:** Create `SciQLop/components/agents/chat/queue_view.py`. Modify `chat_dock.py`. Tests `tests/test_agent_queue.py`.

**Interfaces consumed:** `Conversation`, `Message`, `TurnEnd`, `_turn_ended`.
**Interfaces produced:** `QueueView(QWidget)`: `set_queue(messages, paused)`, signals `edit_requested(int)`, `remove_requested(int)`, `send_now_requested()`.

- [ ] Tests, on the dock with the gated fake agent:
  - two messages sent during an answer wait in order, then are answered one after the other, each as its own user message;
  - ✕ removes one; "Edit" puts it back in the input box, and a text already there goes to the queue in its place;
  - after Stop or a failure nothing is sent, the queue shows "Send now", which sends the first and goes on;
  - a new message sent while paused goes behind the queue and starts it;
  - an answer off screen goes on with its queue, and its backend is closed only after the last one;
  - it fails off screen with one message left: opening the conversation shows that message, and the list marks it.
- [ ] Implement; the widget is hidden when the queue is empty. Button texts: "Edit", "Remove", "Send now".
- [ ] Changelog lines for the whole part. Full suite with real counts, CI's flake8 (`E9,F63,F7,F82`), images of the dock with a queue. Commit.

### End of part 1

- [ ] One conversation each with opencode, Vibe and Claude in a real SciQLop: permission, Stop, two queued messages.
- [ ] A fresh reviewer reads the diffs of both repositories; findings are checked against the code before acting.
