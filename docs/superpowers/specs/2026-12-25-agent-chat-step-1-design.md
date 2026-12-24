# Agent chat, step 1: the chat itself

Issue: #155 (cost display) is part of it. Mockup: https://claude.ai/artifact/2jFZJ5jdV5ugJw4Ut7Fsyw (private to Alexis).

## Why

People who use Claude, ChatGPT, VS Code or Vibe should know at once how to use the chat in SciQLop. Then it should
do what those apps can't: work with the user's panels, products and catalogues.

Alexis asked for: a UI close to those apps, completion of commands, `@` and `#`, and ideas that make the integration
feel natural. The work is split in three steps, each useful alone:

1. **The chat itself** (this document).
2. The `/`, `@` and `#` menus, dragging products and events into the chat, the current panel attached by default.
3. Links with the plots: ask from a plot's menu, clickable times and products in answers, undo of the agent's changes.

## Approaches

| | for | against |
|---|---|---|
| **A. Conversation as a web page (as today), input and controls in Qt** | drag and drop from Qt trees and the menus stay simple; plugins keep working | two technologies to keep looking alike |
| B. Everything in the web page | closest to the web apps | dragging from Qt is harder; rewrites an input box that works |
| C. Polish the present layout | quickest | doesn't feel like those apps |

**Alexis chose A**, and to drop the Qt fallback of the conversation: the web version works well.

## Goals

- Usable at 400 px wide, the width of a side panel.
- No message is ever lost.
- A permission request never blocks the plots, and is never approved by accident.
- One look at the conversation tells what the agent did, what failed and what it plans.
- Every agent plugin already published keeps working without an update.

## Non-goals

- Steps 2 and 3 above. The input box is built so that step 2 can add its menus and attachments.
- Editing a past message and restarting from there: the agents can't go back in their own history.
- Remembering permissions after the conversation, or per command.
- Renaming the dock ("Agents") or changing the settings of the agents themselves.

## Anti-goals

- Hiding what the agent does to look simpler.
- A browser feeling inside SciQLop: fonts, colours and scroll bars follow the SciQLop theme.

## Today, for reference

All in `SciQLop/components/agents/`. `chat_dock.py` (1,453 lines) holds the dock, the conversations, the permission
pop-up and the session list wiring. `chat/view.py` holds the message model, the Qt fallback `TranscriptView` and the
input box. `chat/render_model.py` turns messages into JSON; `resources/web/transcript.js` draws it.

Defects found while preparing this:

- Ctrl+Enter during an answer empties the input box, then drops the message (`_on_send` takes the text before it
  checks `session.running`).
- A failed tool call shows like a successful one: `ToolActivityBlock` has no failure field, and SciQLop's own tools
  return their errors as plain results.
- The plans agents send (`AgentPlanUpdate`) are dropped by `AcpStreamTranslator`.
- **Claude's own tools (shell, file edits) never ask, not even in Read-only**: the plugin allows every tool that isn't
  one of SciQLop's before it looks at the mode (`_permission_check`). The other agents' own tools do follow the mode.
- Every answer of Albert and Copilot ends with an error: the dock calls `current_session_id()`, which is optional and
  which they don't have (`_run_turn`). Stop does nothing for them: their `cancel()` is empty.
- An ACP agent's request counts as a SciQLop tool when its title ends with a tool's name. The model can write that
  title, so a shell command could pass for a harmless tool.
- Vibe's requests hold only the identifier of a call announced before. SciQLop ignores the announcement, so the user is
  asked about "agent tool" without any detail, and SciQLop's reading tools are refused in Read-only.

## Design

### A conversation

A new object in memory, one per conversation opened since SciQLop started. It holds the messages, the unsent text, the
queue, the permissions given and the requests waiting. It outlives its agent process: going to another conversation
and back finds all of it again. It goes away when it is deleted or SciQLop quits. An agent that keeps no conversations
(Albert, Copilot) has one at a time; "New conversation" warns before dropping it.

At exit, unsent and queued texts go into the prompt history, so ↑ finds them at the next start.

### Layout

```
 ☰  Bow shock crossings            ＋  ⋯     header
──────────────────────────────────────────
 conversation (web page)
──────────────────────────────────────────
 permission or question card                 only when needed
 queued messages                             only when needed
┌────────────────────────────────────────┐
│ attachments                             │   input box
│ text, 1 to 8 lines                      │
│ ＋   Claude · Opus ▾   Asks first ▾  ◔ ↑ │
└────────────────────────────────────────┘
```

- **☰** opens the conversation list. Under about 110 characters of dock width the list covers the chat and closes
  once a conversation is picked. Above, it sits beside the chat and stays. Same `SessionListPanel`, with its groups,
  pins, tags and filter. A conversation that is answering shows ⏳, one that waits for the user shows a coloured dot.
- **Title**: the conversation's name; a click renames it. "New conversation" before the first message.
- **＋** (header): new conversation. **⋯**: export, and the link to the chat's settings.
- **Agent and model** are one button. Its menu lists the agents, the models of the current one, and the effort when
  the model has it. Picking another agent shows that agent's conversation, as the agent list does today.
- **Permission mode** is one button: Read-only, Asks first, Auto-approve. Auto-approve stays coloured as a warning.
- **◔** is the share of the context in use, a plain icon when the agent doesn't tell it. A click opens the present
  breakdown with quota, tokens and cost. A cost that is really billed also shows as text next to it. The strip under
  the input box goes away.
- **↑** sends; it becomes **■** (stop) during an answer when the input box is empty.
- User messages are bubbles on the right. The agent's text uses the whole width, without a name above every message.
- Wide tables and code scroll inside their own frame. Scroll bars follow the theme.

### Input box

- **Enter sends, Shift+Enter starts a new line**, as in the other apps. Ctrl+Enter keeps sending. Enter never sends
  while an input method is composing, or while a completion menu is open.
- History (↑ ↓, Ctrl+R), `/` completion and pasted images work as today. Images show as small pictures above the
  text, each with ✕, instead of the text `[image:…]`.
- An unsent text belongs to its conversation: it is there again when the user comes back to it.

### Messages sent during an answer

They wait in a queue above the input box, in order, each with "edit" (back to the input box) and ✕. When the answer
ends, the next one is sent. If the answer was stopped or failed, nothing is sent by itself: the queue stays, with
"Send now". The queue belongs to the conversation and goes on in the background with it. A
background conversation that failed with messages waiting shows the dot in the list.

- **Stop** calls the agent's `cancel()`. If the answer still runs 3 seconds later, the dock cancels it itself.
- **Failed** means that `ask()` raised. In core, the ACP backend raises when the agent refuses or runs out of tokens
  (`stop_reason`). The Claude plugin raises when the final result is an error, such as a usage limit.
- **"Try again"** sends the same text, before the queue, and replaces the failed answer on screen.

### Permission

A card in Qt above the input box replaces the pop-up, for every agent (all of them call `BackendContext.confirm_cb`).

- It says what the agent wants in plain words, shows the code or the arguments in full (scrolling past 12 lines),
  and offers **Allow once**, **Allow for this conversation** and **No**.
- "For this conversation" covers that tool only, for that conversation, until it is closed or SciQLop quits. For
  `sciqlop_exec_python` the button says "Allow any code for this conversation". It is offered only when SciQLop's
  own tool server or handler asks, so when the tool is known for sure. The other tools of an agent get "Allow once".
- One call, one card: when an ACP agent asks about a SciQLop tool, the request goes through and SciQLop's tool server,
  which checks every call, asks.
- A request never counts as a SciQLop tool on its title alone.
- **Claude's own tools follow the mode**: refused in Read-only, asked in Asks first. The Claude CLI already decides
  which calls need a permission, so reading a file stays silent.
- The card never takes the keyboard focus. Enter in the input box can't answer it.
- Several requests wait in order, one card at a time. A request belongs to its conversation: another conversation on
  screen shows a one-line "Vibe is waiting for you: *title*" with "Show".
- Stop, closing the conversation and quitting answer No.
- When the dock is hidden or folded, SciQLop's status bar shows "Claude is waiting for you", a button that opens the
  dock. The questions of the agent (`QuestionCard`) use the same place, order and notice.

It is in Qt and not in the page on purpose: the page draws text that comes from the agent.

### What the agent did

- One line per step in plain words: "Searched products: *MMS1 FGM*", "Ran code". The words for SciQLop's tools are a
  table (tool → label, argument to show). An unknown tool shows its name without prefix and underscores.
- ✓ done, ✗ failed (red), a moving dot while running. A click opens the input and the result, whole up to 4,000
  characters. This replaces the "Activity" setting, which goes away.
- During an answer, steps show as they come. Once it is done, more than three steps in a row fold into one line that
  still tells failures: "7 steps, 1 failed".
- Thinking folds into one line, "Thought", once the text after it starts.
- The agent's plan is a check list in the message, updated in place.
- A failed answer offers "Try again". Hovering a message shows "Copy".

### Code in answers

Every block has **Copy**. Python blocks also have:

- **Run**: runs in SciQLop's kernel (`run_cell_capture`). The click is the permission. Text, errors and figures show
  under the block; the agent isn't told.
- **To notebook**: adds a cell at the end of a notebook picked in a short menu: the last one used, the others of the
  workspace, or a new one. Then opens it. It writes the file as the agent's notebook tools do. To check live: a notebook open in
  JupyterLab with unsaved changes must lose nothing.

The page sends the number of the block, never the code: Python takes the code from its own copy of the conversation.

### Empty conversation

Up to four suggestions that fill the input box, without sending. They come from a table (condition → text): a panel
is open, an event is selected, a notebook exists, nothing is open. "No assistant installed" keeps its notice.

### Cost (#155)

`Cost` gets `estimated: bool = False`: what the use would have cost at API prices, billed to nobody. An estimated cost
never shows next to the chat. The details say "About $3.42 at API prices. Your subscription covers it.", or "Part of it
may be billed as extra usage." once the subscription's limit is passed. The Claude plugin sets it from
`claude auth status --json`, which it already reads for the sign-in: a Claude account is a subscription, an API key is
not. ACP agents don't tell how they are billed: the details say "cost reported by opencode".

## Changes for plugins

All optional, all with defaults, so today's plugins keep working:

| | added | an old plugin shows |
|---|---|---|
| `ToolActivityBlock.failed` | `Optional[bool] = None` | the step without ✓ or ✗ |
| `PlanBlock(entries)`, entry = text and status | new `StreamBlock` | no plan |
| `Cost.estimated` | `bool = False` | the dollars, as today |

- ACP agents (opencode, kimi, vibe, antigravity) get failures and plans in core, from `ToolCallProgress.status` and
  `AgentPlanUpdate`. SciQLop's tools must report errors as errors (`isError`), Python exceptions in
  `sciqlop_exec_python` included.
- SciQLop's tool results carry both `isError` (MCP) and `is_error` (Claude SDK).
- **`sciqlop_claude` release**: failed steps, plan, estimated cost, errors raised, whole results (cut to 200 characters
  today), and its own tools asking.
- **`sciqlop_albert` and `sciqlop_copilot` releases**: they send no steps at all today. They send them with `failed`,
  and get a working `cancel()` that leaves their history usable.
- These releases need SciQLop 0.15. Older SciQLop versions keep the present plugin versions.

## What goes away

`TranscriptView`, `activity_group_html`, the settings `transcript_renderer` and `tool_verbosity`, and their tests. No
published plugin uses them. Old settings files that hold them must still load. Without the embedded browser
(`--no-webengine`), the dock says that the chat needs it.

## Structure

`chat_dock.py` is too big to take this. It keeps the dock and its wiring. The parts below become modules of
`agents/chat/`, each testable without the dock:

- the turns and their queue, without widgets;
- the requests waiting for the user (permissions, questions), without widgets, and their card;
- the input box with its bottom bar;
- the words for the steps, as data.

`AgentChatDock`, `ensure_agent_dock`, `draft_agent_conversation` and everything `agents/__init__.py` exports keep their
signatures.

## Order of the work

Each line can be released:

1. The bugs, each with its test: the lost message, the error after Albert's and Copilot's answers, the title that
   passes for a SciQLop tool, Claude's own tools. Then the conversation object, Stop and the queue.
2. The Qt fallback and `transcript_renderer` go away.
3. Permission and question cards.
4. Steps, failures, plan, thinking. `tool_verbosity` goes away here.
5. Layout: header, conversation list, input box.
6. Code buttons, suggestions, cost. Then the three plugin releases.

## Checks

- Unit tests for the queue, the requests, the step words and the message model. Dock tests with a fake agent. The page
  itself in the real browser test (`tests/test_web_transcript_browser.py`).
- Images of the dock at 400, 600 and 1,000 px, in the light and space themes, looked at before each part is done.
- One real conversation with opencode and one with Claude before the end: permission, stop, queue, failure, two
  conversations at once.
- Guides, tour, and texts that name the old buttons are updated with the layout.

## My calls, to check while reading

- Enter sends (today it starts a new line).
- The "Activity" setting goes away: a click on a step shows everything.
- Stop leaves the queue in place instead of sending it.
- "Allow for this conversation" is per tool, and "any code" for Python.
- Run doesn't tell the agent what came out.
- Permissions, drafts and queues last until SciQLop quits; unsent texts then go to the history.
- Albert and Copilot get a release too, so that they show steps.

## Left to the builder

Names, exact sizes and spacing, animations, the split into commits, the words of the suggestions and steps.
