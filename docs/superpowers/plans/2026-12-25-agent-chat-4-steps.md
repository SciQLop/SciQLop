# Agent chat, part 4: what the agent did

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** one look at the conversation tells what the agent did, what failed or was refused, and what it plans.

**Architecture:** `chat/messages.py` gets `append_block` (one place merges a block into a message, live and replayed),
`failed`, `PlanBlock`, `ChatMessage.note` and `.retry`. `render_model.py` turns that into labelled steps with a state;
the page only draws. Tools of SciQLop report errors as errors.

**Spec:** docs/superpowers/specs/2026-12-25-agent-chat-step-1-design.md ("What the agent did", "Changes for plugins")

## Global Constraints

- Old plugins: `failed` stays None, their steps show neither ✓ nor ✗.
- Input and result are shown up to 4,000 characters; the page gets them only for an open step.
- Results carry both `isError` (MCP) and `is_error` (Claude SDK).
- The words come from `chat/tool_words.py`; an unknown tool shows its name without prefix and underscores.
- `tool_verbosity` goes away; old settings files still load.
- A click on a step works while the answer is coming.

## Review Focus

- A refused action whose agent then says nothing (opencode in Read-only): the step says it was refused.
- A result of 1 MB; a result with HTML; a step whose id never gets a result.
- "Try again" after a failure with messages waiting in the queue; after the user typed something else.
- A replayed conversation: same words, states and plan as when it was live.
- A step opened by the user stays open while new steps arrive, and after the group folds.

### Task 1: messages, stream, replay (`messages.py`, `acp/stream.py`, `acp/sessions.py`, `acp/backend.py`, dock)
### Task 2: tools report errors (`tools/_builder.py`, `tools/notebooks.py`, `acp/tool_server.py`)
### Task 3: the model and the page (`render_model.py`, `web_view.py`, `transcript.js`, `transcript.css`, `export_md.py`)
### Task 4: failures: "Try again", "Copy", "Stopped", no Python class names; the Activity setting goes away; images looked at
