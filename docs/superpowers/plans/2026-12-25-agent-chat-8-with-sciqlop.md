# Agent chat, part 8: the chat and the rest of SciQLop

> REQUIRED SUB-SKILL: superpowers:executing-plans, inline on `main`.

**Goal:** what the user sees in SciQLop goes to the chat in one gesture, and what the agent says or does comes back
to the plots in one click.

**Spec:** docs/superpowers/specs/2026-12-25-agent-chat-step-1-design.md (names, notes, page) and the accepted list
"step 3": drag and drop, links to times and products, ask about a plot, undo.

## Task 1: drop things into the chat
- `chat/dropped.py`: `dropped(mime) -> List[Suggestion]`: products (a folder says it is one), events, catalogues, a time
  range, files of the workspace. An event drag also holds a time range: the events win.
- `ChatInput.canInsertFromMimeData` / `insertFromMimeData`: their names go where they are dropped.
- The whole conversation pane takes a drop, not only the box; names then go at the end.
- More than 20 things: refused with a sentence, nothing half written.

## Task 2: times and products in an answer are links
- `chat/places.py`: `places(markdown) -> tuple[Place(text, href)]`. Times: `2015-10-16T13:05(:30(.5))(Z)`, intervals of
  two times, the second maybe without its date, or two dates. Products: a `//` path that is in the products tree.
- Finished answers only; code blocks and existing links stay as they are.
- `sciqlop:time?start=&stop=` goes to the current panel; one instant keeps the width on screen, centred on it.
  `sciqlop:product?path=` opens the menu of the products tree (plot in…).
- The agent can write such a link itself: a bad or strange one is refused with a sentence.

## Task 3: ask about what is on screen
- Command `sciqlop.agents.ask` placed in the right-click menus of a panel (with the plot under the mouse), of an event
  and of a product. It opens the chat, names the thing in the box, sends nothing.
- Hidden while no agent is installed.

## Task 4: undo what the agent changed on the panels
- `agents/panel_changes.py`: what each call of a gated tool changed, by comparing the panels before and after: plots and
  graphs added, removed, moved, the time range, log axes, panels made.
- Under the finished answer: "Changed Panel0, made Panel1" and **Undo**. It reverts exactly that, last call first: what
  the user did since stays.
- What can't be brought back (a plot of data that only Python had) is said, never dropped in silence.

## Review focus
- a name with quotes, brackets or line breaks dropped or linked;
- a panel closed by the user between the answer and Undo;
- two agents that answer at once: each undoes its own changes;
- times without a zone are UTC; an impossible date is no link;
- a drop while an answer is running.
