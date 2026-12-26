# Big catalogues: 20 s of frozen window at start, 13 GB of memory

Found on 2026-12-26 with a real account, SciQLop main and cocat-rs 0.13.27. The freeze is fixed in
SciQLop. A closed project gives its memory back since cocat-rs 0.13.33. An open one still takes as much.

## What people saw

SciQLop's window showed, then froze for 5 s, 14 s and 4 s. The welcome page stayed empty meanwhile.
Memory went to 4.6 GB. With the six biggest public catalogues open, it reached 14 GB.

## What happened

1. Someone opens a public catalogue once. SciQLop then "follows" it.
2. At each later start, SciQLop opened every followed catalogue again, on the window's thread.
3. It read all their events, on the same thread.
4. Each sync read them all again.

Many of the followed catalogues had never been chosen by anyone:

1. A public catalogue is selected in the catalogue tree.
2. Its row leaves the list: sign-out, reconnection, "Unfollow", or a search typed above the tree.
3. Qt selects the row below instead.
4. Selecting a catalogue opens it, and opening it follows it for good.
5. That row leaves too, and so on down the folder.

This was found while checking a review of the first fix, by running the real browser: neither the
review nor the tests had seen it. Fixed in `catalog_browser.py`: when the selected row leaves, nothing
is selected.

## The four causes

| Cause | Where | Measured | State |
|---|---|---|---|
| Followed catalogues opened and read at every start | SciQLop, `sciqlop_cocat/public.py`, `provider.py` | 26 s frozen, 4.5 GB with three followed; now 1.1 s, 0.76 GB | fixed |
| A closed project is never freed | cocat-rs, `cocat-client/src/room.rs`, `Drop for Inner` | 471, 941, 1410, 1880 MB after opening and closing one catalogue 1 to 4 times; now flat | fixed in 0.13.33 |
| Opening a project blocks all of Python | cocat-rs, `cocat-py/src/lib.rs`, `Project.open` kept the GIL; SciQLop opened on the window's thread | 0.9 s for a 50 MB file; now the window stops 3 ms at most (60,000 events) | fixed in 0.13.33 and `sciqlop_cocat/opening.py` |
| Read-only catalogues are loaded as editable documents, then copied | both | 126,883 events, a 38 MB file: 427 MB in cocat-rs, about 440 MB more in SciQLop | open |

### The leak

Fixed in cocat-rs 0.13.33: the document is destroyed first, which takes it out of the undo manager.
What happened before:

A project keeps an undo manager. Dropping it can panic (yrs 0.28 unwraps a lock it does not wait
for), so the code forgets it on purpose. The comment beside it says this "costs a few small maps per
room opened". But the undo manager holds a handle on the document, so the whole document stays.

It happens at each sign-out, each reconnection after being offline, and each "Unfollow".

### Where the memory of one catalogue goes (126,883 events)

| Part | MB |
|---|---|
| cocat-rs's document | 427 |
| the arrays of the last read, kept to compare with the next one | 164 |
| one Qt object per event | 168 |
| one signal connection and one dict per event | 102 |
| rows made while reading | 52 |

The biggest catalogue (314,560 events) takes 2.2 GB as a document, for about 15 MB of dates and
attributes.

## Why nobody noticed

- Tests used made-up catalogues of at most 100,000 events, and measured freezes, never memory.
- The memory review of early December looked at the start of an account that followed no public
  catalogue. It blamed the products tree, and stopped there.
- Nothing opened and closed a project twice while looking at memory.
- The comment on the leak gave a cost that nobody had measured. It read as settled.
- The freeze was on a user's machine, with that person's catalogues. Ours did not show it.

## How to check for it again

- Leak: open and close the same project four times. Memory must stay flat after the first.
- Size: read one catalogue of 100,000 events or more, and divide the memory by the number of events.
- Freeze: start with `SCIQLOP_STARTUP_TIMINGS=1`. It names the code behind each freeze, and the memory
  gained meanwhile. That line is what gave the answer here.

## What tools would have helped

In the order of what they would have saved:

1. **"Do it N times" with the memory left after each round.** The leak shows in the first try.
2. **Memory by line of code, across Python and native code**, as a flame graph of what is *still*
   held, not only of what was allocated.
3. **"Who keeps this alive?"** for a type or an object: undo manager → its state → the document.
   Shown beside every `mem::forget`, `Box::leak` and `into_raw`, it contradicts the comment at once.
4. **Freezes with their cause**: which call kept the window's thread waiting, which thread held the
   GIL, and the memory gained meanwhile.
5. **Cost per item**: run with N, 2N and 4N items, and give the bytes and the time for each.
6. **Memory budgets in tests**, charted over commits like the durations.
7. **The size of the test data beside the size of real data**: 100,000 events against 314,560.
8. **A memory limit on every measurement that an agent starts.** One of ours went to 14 GB.
