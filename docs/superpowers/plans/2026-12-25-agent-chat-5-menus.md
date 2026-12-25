# Agent chat, step 2: the `/`, `@` and `#` menus

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** name anything of SciQLop in a message without typing its path: the agent gets the exact path, the user reads a
short name.

## Design

| Typed | Menu | Told to the agent |
|---|---|---|
| `/` at the start of a message | the agent's commands | the command, as today |
| `@` + words | products (the search of an empty panel, smart search included), catalogues, workspace files | path of the product, of the catalogue, of the file |
| `#` | what is on screen or in the session: current panel, other panels, its time range, selected event, variables | panel name, exact times, event with its catalogue |

- The menu lies over the conversation, just above the input box. ↑ ↓ move, Enter or Tab pick, Esc closes it for this
  word. The keyboard never leaves the input box. A click picks.
- Picking puts a short name in the text: `@FGM b_gse`, `#Panel0`. It stays plain text: it can be edited or deleted.
- On sending, a note after the message explains each name still in the text. The chat never shows the note, also not
  when the conversation is loaded again.
- Two things with the same short name: the second gets "(2)".
- A recalled prompt (↑) keeps its meanings until SciQLop quits.
- Words that find nothing show no menu, so `@` and `#` in ordinary text don't get in the way ("# Title", "a@b.c").

Rejected: chips inside the text (QTextEdit has no editable inline widgets; plain text also survives copy and history);
full paths in the text (unreadable: `speasy//amda//Parameters//MMS//…`).

**Files:** `products/search.py` (`ProductSearch`, taken out of the empty panel's search box, which uses it too),
`chat/references.py` (tokens, names, note; no Qt), `chat/suggestions.py` (what each menu lists), `chat/suggestion_menu.py`
(the list and its keys), `chat/input_box.py`, `chat/conversation.py` (`Message.references`), `chat_dock.py`.

## Review Focus

- Emoji before the word: Qt counts UTF-16 units, Python characters.
- Enter with the menu open picks; Ctrl+Enter sends. A name just picked must not open the menu again.
- 100,000 products: typing stays smooth; a late answer for an older word is dropped.
- A panel closed, or a product tree rebuilt, while the menu is open.
- Queue, draft, "Try again", ↑: the meanings stay with their message.
- Notes and loaded conversations; a user text that contains the note's first line.

### Task 1: `ProductSearch` shared with the empty panel
### Task 2: references: tokens, names, notes, `Message.references`
### Task 3: what each menu lists
### Task 4: the menu, its keys, the dock; pictures
