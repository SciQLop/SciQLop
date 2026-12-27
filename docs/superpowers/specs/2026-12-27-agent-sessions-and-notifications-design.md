# Agent chat: several sessions at once, notifications, sign-in and updates

Approved 2026-12-27. Mock-up: https://claude.ai/artifact/GCtbc3NELSBw1REdj6NQNu

## Why

Feedback after using the new chat: signing in to Vibe is painful and still needs a restart of SciQLop; the Claude
plugin should offer Claude Code updates (latest models and fixes); two sessions with two agents are hard to follow;
nothing says that an agent has finished; the pane's icon shows nothing.

## Goals, in the order they are built

1. **Vibe sign-in.** ACP has `authenticate`: the chat offers a "Sign in" button, the agent opens the browser, the
   message that was refused is sent again by itself, the models appear. A sign-in done elsewhere (a terminal) counts
   at the next message: Vibe remembers "signed out" for as long as its process runs, so that process is dropped.
2. **Claude Code update.** Checked once a day, offered at the top of the chat with "Update" and "Not now" (not asked
   again for that version). Answers in progress are not cut; the next message uses the new version.
3. **One tab per open session**, all agents together: title, state (working, needs you, new answer, idle), agent.
   A tab stays until the user closes it. "+" asks which agent. The conversation list covers every agent.
   An idle session's agent program is stopped after a while and started again at the next message, for agents that
   can take a session up again.
4. **Marker on the pane's icon**: a number = sessions waiting for the user, else a dot = a new answer, else a ring =
   working. The three differ by shape, not only by colour.
5. **Notifications** when a session the user is not looking at finishes, fails or asks: a notice in SciQLop's window;
   a system notification when SciQLop is not the active application. Setting: every answer / only when an agent needs
   me / never.

## Approaches considered for the sessions

- **Tabs (chosen)**: every running session and its state in sight, one click to switch.
- Two chats side by side: both in sight, but the pane is narrow and each costs a web page. Possible later on top.
- A better list only: less work, two clicks, states hidden when the list is folded.

## Limits

- `user_api` and the `AgentBackend` protocol only grow: older plugins keep working without the new methods.
- System notifications on macOS must be checked by hand on a Mac.
- Agents without sessions (Albert, Copilot) can't be stopped when idle: their conversation would be lost.
