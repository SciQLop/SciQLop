# Agent chat, part 3: permission and question cards

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** what an agent asks shows as a card above the input box, never as a pop-up, and is never approved by accident.

**Architecture:** `chat/requests.py` holds the waiting requests in order, without widgets. `chat/request_card.py` draws
the first one of the conversation on screen and a line for the others. `chat/tool_words.py` is the table of plain words,
which part 4 reuses for the steps. The dock wires them.

**Spec:** docs/superpowers/specs/2026-12-25-agent-chat-step-1-design.md ("Permission")

## Global Constraints

- `BackendContext.confirm_cb(name, arguments)` keeps working for published plugins; `sciqlop_tool=True` is optional and
  says that SciQLop itself runs the tool.
- "Allow for this conversation" covers one tool, one conversation, until SciQLop quits; offered only with `sciqlop_tool`.
- For `sciqlop_exec_python` the button says "Allow any code for this conversation".
- Read-only beats every permission given before.
- The card never takes the keyboard focus. Its buttons work only 0.4 s after it appears, so a double click on one card
  can't answer the next.
- A name the model wrote (a title) is shown in quotes and never gets plain words.

## Review Focus

- Two requests at once for the same tool, answered "for this conversation": both go through.
- The user picks Read-only while a card waits: the answer is No.
- A half-filled question card while another conversation asks something: the choices stay.
- A 300-line script, a one-line 5,000-character command, no argument at all, at 400 px.
- The dock is closed with cards waiting; the agent's process dies while its card is shown.

### Task 1: words and waiting requests (no widgets)

**Files:** create `chat/tool_words.py`, `chat/requests.py`, `tests/test_agent_requests.py`; modify `chat/conversation.py`
(`allowed: Set[str]`)

**Produces:** `wants(tool) -> Optional[str]`, `arguments_text(arguments) -> str`;
`Answer.NO|ONCE|CONVERSATION`, `Permission(tool, arguments, sciqlop_tool)`, `Questions(questions)`,
`Request(owner, subject)`, `Requests(on_change)` with `ask(owner, subject)` (async), `answer(request, value)`,
`dismiss(owner)`, `of(owner)`, `others(owner)`, `waiting()`

### Task 2: the card, and the dock uses it

**Files:** create `chat/request_card.py`; modify `chat_dock.py`, `chat/session_panel.py` (`set_marks`), `backend.py`,
`acp/backend.py`, `acp/tool_server.py`; tests `test_agent_requests.py`, `test_agent_parallel_sessions.py`,
`test_agent_acp_permissions.py`, `test_agent_chat_dock_wiring.py`

### Task 3: the notice in the status bar, images at 400/600/1000 px, changelog

**Files:** create `chat/waiting_notice.py`; modify `chat_dock.py`, `CHANGELOG.md`
