# Agent chat, part 5: the layout

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans.

**Spec:** `docs/superpowers/specs/2026-12-25-agent-chat-step-1-design.md`, "Layout", "Input box" and the cost next to ◔.

**Files:** `chat/choices.py` (what can be chosen, no widget), `chat/agent_menu.py` (agent, model, effort in one
pop-up), `chat/header.py`, `chat/side_list.py` (list beside or over the chat), `chat/composer.py` (input box with its
bottom bar), `chat/image_strip.py`, `chat/info_bar.py` (◔ and its details), `chat/input_box.py`, `chat_dock.py`,
the page's script and style. `chat/settings_popup.py` goes away.

## Decisions

- The four combos become `Choices`: entries, the chosen one, `changed`. The menus and buttons only draw them.
- With text typed during an answer, ↑ and ■ both show: a user who typed must still be able to stop.
- Under 110 characters of width the list lies over the chat, closed until ☰; only the wide state is remembered.
- The status text shows above the input box while it says something. "Ready." says nothing.
- ＋ opens a small menu: an image, `@`, `#`, `/`. It is how the menus are discovered.
- Read-only's tooltip says what SciQLop can't refuse: what an agent does without asking.

## Review Focus

- 400 px: nothing cut, nothing pushes the dock wider. Long agent, model and conversation names.
- Enter while an input method composes, with a menu open, with Shift, on the numeric pad.
- Crossing the width limit while the list is open; no session support; no agent installed.
- Images: pasted twice, removed, in a draft, in the queue, sent without text.
- An agent that fails to start: another one can still be picked.
