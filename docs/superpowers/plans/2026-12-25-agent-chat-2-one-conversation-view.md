# Agent chat, part 2: one conversation view

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** the conversation is always the web page; the Qt copy of it and its setting go away.

**Architecture:** `chat/view.py` is split by content: the messages (`chat/messages.py`, no Qt) and the input box
(`chat/input_box.py`). `chat/web_view.py` is the only view. `agents.chat` keeps exporting the same names, minus
`TranscriptView`.

**Spec:** docs/superpowers/specs/2026-12-25-agent-chat-step-1-design.md ("What goes away", "Anti-goals")

## Global Constraints

- `SciQLop.components.agents.chat` keeps exporting ChatInput, ChatMessage, ImageBlock, TextBlock, ThinkingBlock,
  ToolActivityBlock, write_b64_image: published plugins import them.
- A settings file that still holds `transcript_renderer` must load, without a repair notice.
- `tool_verbosity` stays until part 4.
- Scroll bars follow the theme.

## Review Focus

- Started with `--no-webengine`: the chat says why it is empty, and sending still works.
- An old `agentchatsettings.yaml` with `transcript_renderer: native`: loads, keeps the other values.
- A theme change while a conversation is open: the conversation and its scroll bar follow.

### Task 1: split the module, remove the Qt view and the setting

**Files:** create `chat/messages.py`, `chat/input_box.py`; delete `chat/view.py`; modify `chat/__init__.py`,
`chat/export_md.py`, `chat/render_model.py`, `chat/web_view.py`, `chat_dock.py`, `settings.py`,
`core/web_channel_page.py`. Tests: `tests/test_agent_web_transcript.py`, `test_agent_activity.py`,
`test_agent_chat_streaming.py`, `test_agent_transcript_links.py`; delete `test_transcript_scroll.py`,
`test_agent_transcript_scroll.py` (their cases move to the browser test).

- [ ] Tests, seen failing: `test_an_old_settings_file_with_a_renderer_still_loads`,
  `test_without_the_browser_the_chat_says_so`, `test_the_message_model_needs_no_qt`
- [ ] `WebChannelPage.without_browser_text: str = ""`, shown by a wrapped QLabel in place of the page
- [ ] Split, delete, run every `tests/test_agent*.py`, commit

### Task 2: scroll bars and reading place, in the real browser

**Files:** `resources/web/transcript.css`, `tests/_web_transcript_child.py`, `tests/test_web_transcript_browser.py`

- [ ] Browser tests, seen failing where new: scroll bar colour is the theme's; first render lands at the bottom;
  streaming follows the bottom; a reader who scrolled back keeps their place
- [ ] CSS, run with `SCIQLOP_WEBENGINE_TESTS=1`, image looked at, commit
