# SciQLop 0.15 and Speasy 1.12: checks for an agent inside SciQLop

This list is for an AI agent running in SciQLop's chat. It covers what automatic tests don't: real data, the real
window, and whether the result makes sense. How to start it: in a **new, throwaway workspace**, open the agent chat and write

> Read docs/testing/release-0.15-agent-checks.md and do parts 1 to 4. Follow its rules. Then do part 5 with me.

with the file dropped into the chat.

## Rules for the agent

1. Touch only what you create. Every panel, product and catalogue you make has a name starting with `t015`.
   Never edit, move or delete a catalogue, project, workspace, notebook or setting that was there before.
2. Never write in a shared project or a public catalogue. Never sign in or out, install, update or restart yourself.
3. Watch the memory (`sciqlop_memory`) before and after each part. Stop and say so if less than 4 GB is left. Don't
   open a catalogue of more than 10,000 events.
4. An error message is a result: copy it whole. Don't work around it, and don't retry more than once.
5. Look at a screenshot before you call a plot good. "No error" is not a pass.
6. Verdicts: **PASS**, **FAIL**, **ODD** (works, but slow, ugly, confusing or not what you expected) or **BLOCKED**
   (couldn't be tested: say why). ODD is the most useful one, be generous with it.
7. If SciQLop freezes for more than a second, note what you had just done.
8. Write the results in `t015-report.md` in the workspace as you go, so that a crash doesn't lose them: one line per
   check with its number, the verdict, what you saw and how long it took. For a FAIL, add the shortest code or steps
   that show it again. Don't open bug reports; the user decides which ones to send.

Start with this, and put its output at the top of the report:

```python
import importlib.metadata as metadata, platform, sys
print(platform.platform(), sys.version.split()[0])
for package in ("sciqlop", "speasy", "SciQLopPlots", "speasy-inventory-store", "cocat-rs", "pyside6", "pycdfpp", "pysciqlop-cache"):
    print(package, metadata.version(package))
```

## 1. Speasy 1.12

**1.1 The native inventory is on, and complete enough to use.**

```python
import speasy as spz
from speasy.config import inventories
print("backend:", inventories.backend.get())
for name in ("amda", "cda", "ssc", "csa"):
    print(name, len(getattr(spz.inventories.flat_inventories, name).parameters), "parameters")
```

Expected: `native`. AMDA and CDA have thousands of parameters. An archive with none is a FAIL, unless its server is
down.

**1.2 One product per archive.** Run the block twice: the second time, each answer comes from the cache in well under a
second.

```python
import time
import speasy as spz
for product in ("amda/imf", "cda/AC_H2_MFI/BGSEc", "ssc/ace"):
    begin = time.time()
    data = spz.get_data(product, "2016-06-02", "2016-06-03")
    print(product, data.shape, data.unit, data.columns, f"{time.time() - begin:.2f} s")
```

Then check the physics. Both fields are ACE's: averaged over an hour, the first must match the second within a few
nT. ACE must be about 1.5 million km from Earth.

**1.3 Products that were missing.** Ask for `cda/WI_ELSP_3DP/FLUX` and `cda/AC_K0_MFI/BGSEc`. They need an inventory
built by Speasy 1.12. As long as Speasy's proxy runs an older one, they are unknown: BLOCKED, not FAIL.

**1.4 Several requests at once.** They must all give the same data, without an error or a missing piece.

```python
import speasy as spz
from concurrent.futures import ThreadPoolExecutor

def ace(_):
    return spz.get_data("cda/AC_H2_MFI/BGSEc", "2016-07-01", "2016-07-04")

with ThreadPoolExecutor(8) as pool:
    print({(len(v), str(v.time[0]), str(v.time[-1])) for v in pool.map(ace, range(8))})
```

Expected: a single entry in the set.

**1.5 Answers without data.** Ask for a range before the mission started, a product that doesn't exist, and a stop
before the start. Each must say clearly what is wrong, or return nothing. None may hang.

**1.6 Explore.** With `sciqlop_speasy_inventory`, pick five products from different missions and kinds (a spectrogram,
one with a virtual dimension or several components, one at high cadence). Fetch an hour of each. Compare units,
labels and fill values with what the instrument should give.

## 2. Products and plots

**2.1 Search.** Find ACE's magnetic field in the products tree with `sciqlop_products_tree`, once by words and once by
`provider:amda`. The first answers must be the ones a physicist would want.

**2.2 A first plot.**

```python
from SciQLop.user_api.plot import create_plot_panel, TimeRange
panel = create_plot_panel("t015 plots")
panel.time_range = TimeRange("2016-06-02", "2016-06-03")
panel.plot_product("speasy//amda//Parameters//ACE//MFI//final / prelim//b_gse", plot_index=0)
print("data came:", panel.wait_for_data(30), "| plots:", len(panel.plots))
```

If the path is refused, find the right one with `sciqlop_products_tree`, and note the difference: products move when
an archive reorganises itself. Take a screenshot: units on the axis, a legend, three curves.

**2.3 Move in time.** Step forward ten times, go to 2010, back to 2016, zoom to ten minutes, then to a month. After
each, wait for the data and compare the plotted range with the one asked. No gap may stay after the data came.

**2.4 A panel like a paper's figure.** Build one with `sciqlop_build_panel`: magnetic field, ion density, ion velocity
and an energy spectrogram, MMS1, 2015-10-16 from 13:00 to 13:10. The magnetopause crossing near 13:07 must show in
all of them. Then move a plot, remove a curve, remove a plot, and look at the panel after each.

**2.5 A range without data.** Move to a time before the mission. The plot must say there is no data, not stay blank or
keep the old curve.

**2.6 Export and templates.** Look at each file: is the image what the panel shows?

```python
import tempfile
from pathlib import Path
from SciQLop.user_api import templates
folder = Path(tempfile.mkdtemp(prefix="t015"))
panel.save(str(folder / "panel.png"))
panel.save(str(folder / "panel.pdf"))
panel.save_template(str(folder / "panel.json"))
print({f.name: f.stat().st_size for f in sorted(folder.iterdir())})
print("template read back:", templates.load(str(folder / "panel.json")) is not None)
```

**2.7 Close the panels** you made, with `panel.close()`. The memory should not grow by more than a few hundred MB over
the whole part.

## 3. Virtual products

**3.1 Make one, plot it, change it.**

```python
import numpy as np
import speasy as spz
from SciQLop.user_api.plot import create_plot_panel, TimeRange
from SciQLop.user_api.virtual_products import create_virtual_product, VirtualProductType

def field_strength(start: float, stop: float):
    b = spz.get_data("amda/imf", start, stop)
    return None if b is None else (b.time, np.linalg.norm(b.values, axis=1))

create_virtual_product("t015//field_strength", field_strength, VirtualProductType.Scalar, labels=["|B|"])
vp_panel = create_plot_panel("t015 virtual")
vp_panel.time_range = TimeRange("2016-06-02", "2016-06-03")
vp_panel.plot_product("t015//field_strength", plot_index=0)
print("data came:", vp_panel.wait_for_data(30))
```

It must be in the products tree at once, and in `sciqlop_list_virtual_products`. Then define it again with
`2 * |B|` under the same path: does the plot follow?

**3.2 One that fails.** Make a virtual product that raises an error for part of the day. The plot must say so, SciQLop
must not. Moving back to a good range must bring the curve back.

**3.3 Adjustable inputs.** Read `sciqlop_api_reference` on knobs, then make a running mean whose window is an input.
Change the input from Python: the plot must follow.

**3.4 The debug plot.** In a notebook cell, run `%%vp --debug` on a virtual product, and put the same product in another
panel. Move the other panel: the message on the debug plot must not change.

**3.5 Remove yours** with `remove_virtual_product`. They must leave the tree. What does a panel that still shows one do?

## 4. Catalogues, notebooks and the agent's own tools

**4.1 Make a catalogue, change it, search it.**

```python
from SciQLop.user_api.catalogs import catalogs
from speasy.products.catalog import Catalog, Event
name = "Catalogs (cocat-rs)//t015 events"
events = [Event(f"2016-06-02T{h:02d}:00:00", f"2016-06-02T{h:02d}:20:00", {"kind": "shock" if h % 2 else "sheath"}) for h in range(6)]
catalogs.create(name, Catalog(name="t015 events", events=events))
print("made:", len(catalogs.get(name)))
catalogs.add_events(name, [Event("2016-06-02T08:00:00", "2016-06-02T08:30:00", {"kind": "shock"})])
print("after one more:", len(catalogs.get(name)))
print("shocks:", len(catalogs.filter(name, "shock")))
```

Expected: 6, 7, 4. The catalogue must show in the Catalogs panel under your own catalogues.

**4.2 A smart catalogue** over that one with `catalogs.create_smart`. Add an event that fits its search: it must join
by itself within a few seconds. A search with a mistake must give an error that says where the mistake is.

**4.3 On a panel.** Put the catalogue on a panel (`panel.add_catalog_overlay`), try the `"view"`, `"jump"` and `"edit"`
values of `panel.catalog_mode`, and take a screenshot. Seven spans, at the right times.

**4.4 Data per event.** Get the mean field strength of each event with Speasy and save it as an attribute of the event.
Read the catalogue again: attributes kept, times unchanged to the second.

**4.5 Notebooks.** Create `t015.ipynb`, write three cells (one plots with matplotlib, one uses `await`, one raises an
error), run each, read the results back, and delete one cell. Then run the tutorials that come with SciQLop, cell by
cell, in a copy named `t015-…`.

**4.6 Each of your tools once.** Go through the list of your `sciqlop_…` tools and use every one you haven't used yet.
Leave out `sciqlop_install_package`, `sciqlop_open_bug_report` and `sciqlop_interrupt_kernel`. For each: did it do
what its description says? Was the description enough to use it right the first time?

**4.7 Clean up.** Remove your catalogues with `catalogs.remove`, your panels and your notebooks. Check nothing named
`t015` is left, except the report.

## 5. With the user

You can't click or see the whole window, so ask the user. One check at a time: say what to do and what should happen,
wait for the answer, write it down in their words.

1. Drag a product from the tree onto a panel: in the middle of a plot, then near its top and bottom edge.
2. Right-click a plot, a curve, an event, and a projection plot. Each has a menu that fits.
3. Draw an event in Edit mode (Shift+click, move, click), resize it, move it, delete it.
4. Drag the border between a plot and the welcome page: the plot gets wider.
5. Open a second conversation, with another agent if there is one. Switch between the two while one answers.
6. Ask for something, then look at another window: a notification comes, and the chat's icon has a mark.
7. Change one of your plots from the chat, then press Undo under the answer.
8. Switch between a light and a dark theme with a panel, the chat, the Store and the settings open.
9. Sign out of the shared catalogues and in again. Nothing is lost, nothing freezes.
10. Start the guided tour and follow it to the end, doing exactly what it says.
11. In the Plugin Store, install a small plugin, restart, and remove it.
12. Update a copy of a 0.14.2 workspace to this version: panels, templates, virtual products and catalogues are there.
13. Close SciQLop with a panel open and an answer running. It closes within a few seconds and leaves no process behind.

## 6. At the end

Give the user a short summary: the FAILs first, then the ODDs, then what was BLOCKED and why, then how much memory
SciQLop took at the start and at the end. Say which checks you skipped.
