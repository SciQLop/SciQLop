# Agent chat, part 6: buttons on code, suggestions of an empty conversation

**Goal:** the code of an answer can be copied, run and put in a notebook; an empty conversation offers a start.
**Spec:** docs/superpowers/specs/2026-12-25-agent-chat-step-1-design.md

## Global constraints
- The page sends the id of a block, never code. Python and the page parse the same markdown (markdown-it-py is a port of
  the page's markdown-it); the page gives buttons to a block only when both found the same code there.
- Buttons come once the message is finished. Run and To notebook are for ``python`` blocks of the agent.
- The agent isn't told about a run. A notebook open in JupyterLab keeps its unsaved changes: Lab itself adds the cell.

## Tasks
1. `chat/code_blocks.py`: `code_blocks(markdown) -> tuple[CodeBlock(language, code)]`, `CodeBlock.is_python`,
   `shown_output(captured) -> list` of `{"type": "text"|"image"}`. `TextBlock.id`. `render_model`: `codes` in a text part.
2. `chat/code_runs.py`: `CodeRuns(kernel)`: `toggle(id, code)` runs, or stops what runs; `of(id) -> Run|None`; `changed`.
   `KernelManager.run_cell_capture(code, on_start=None)`: Stop before the start cancels, after it interrupts.
3. `chat/to_notebook.py`: `notebooks(last)`, `add_code(kernel, rel_path, code, done)`; `KernelManager.add_cell_in_lab`.
4. `chat/starters.py`: table (kind of thing on screen → text), `starters(suggestions) -> at most 4`.
5. Page: toolbar and output of a block, starters. Bridge: `copy_code`, `run_code`, `code_to_notebook`, `pick_starter`.
6. Live: a notebook open in JupyterLab with unsaved changes loses nothing. Pictures. Changelog.

## Review focus
- A code block in a list, two blocks alike, a block cut by Stop, an unlabelled block.
- Stop pressed while another cell keeps the kernel busy must not interrupt that other cell.
- The dock closed while a cell runs.
- A broken notebook file; a notebook deleted since the menu was shown.
- A starter picked while a draft is written: the draft stays.
