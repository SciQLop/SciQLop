<p align="center">
<img src="SciQLop/resources/icons/SciQLop.png" alt="sciqlop_logo" width="200"/>
</p>

<h1 align="center">SciQLop — the in-situ space physics IDE</h1>

<p align="center">
<a href="https://pypi.org/project/sciqlop/"><img src="https://img.shields.io/pypi/v/sciqlop" alt="PyPI version"/></a>
<a href="https://pypi.org/project/sciqlop/"><img src="https://img.shields.io/pypi/pyversions/sciqlop" alt="Python versions"/></a>
<a href="COPYING"><img src="https://img.shields.io/badge/license-GPL--3.0-blue" alt="License: GPL-3.0"/></a>
<a href="https://doi.org/10.5281/zenodo.7379012"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.7379012.svg" alt="DOI"/></a>
<a href="https://github.com/SciQLop/SciQLop/actions/workflows/tests.yml"><img src="https://github.com/SciQLop/SciQLop/actions/workflows/tests.yml/badge.svg" alt="Tests"/></a>
</p>

# What Is SciQLop?

**SciQLop** (**SCI**entific **Q**t application for **L**earning from **O**bservations of **P**lasmas) is a powerful and
user-friendly tool designed for the visualization and analysis of in-situ space plasma data: browse, plot, label,
script, and extend — all in one tool.

Using SciQLop will let you:

- have super easy access to tens of thousands of products from the top main data archives in the world — MMS,
  THEMIS/ARTEMIS, Cluster, Solar Orbiter, Parker Solar Probe, Wind, ACE and many more, served by AMDA, NASA CDAWeb,
  ESA CSA and SSCWeb,
- explore multivariate time series effortlessly, with lightning-fast and transparent downloads as you scroll, zoom in,
  and zoom out,
- visualize custom products with simple Python code executed on-the-fly,
- see orbits in space with the magnetopause and the bow shock of Earth, Mars or Mercury,
- easily label time intervals and make or edit catalogs of events graphically and rapidly,
- collaborate on catalog editing in real time with other users,
- analyze your data in Jupyter notebooks side by side with interactive plots,
- make plots from a script, without a window,
- extend SciQLop with community plugins from the built-in Plugin Store,
- get help from an AI assistant that can plot products, fetch data, and inspect your workspace.

<p align="center">
<img src="pictures/sciqlop_screenshot.png" alt="SciQLop main window" width="80%"/>
</p>

Heliophysicists now benefit from decades of space exploration through many spacecraft missions.
Exploring this massive amount of data to find events of interest, build catalogs, and conduct statistical multi-mission
data analysis can be a daunting task without the right tool.

SciQLop aims at being this tool! A simple lightweight yet powerful graphical interface coupled to the limitless options
brought by the Jupyter notebook integration, that focuses on providing users with the easiest possible way to explore,
label and analyze huge amounts of data.
SciQLop is also the right tool for teaching space physics and in-situ spacecraft data handling to students
effortlessly — a built-in guided tour takes new users from their first plot to their first event.

# Try It Now

Grab a ready-to-run build from the [latest release](https://github.com/SciQLop/SciQLop/releases/latest) page:

- **Windows** — installer
- **macOS** — app bundle (ARM64 for Apple silicon, x86_64 for Intel)
- **Linux** — AppImage

See [How to Install SciQLop](#how-to-install-sciqlop) for details.

# Main Features

## Interactive and Responsive Plotting

SciQLop can handle millions of data points without compromising on interactivity.
Users can scroll, zoom, move, and export plots with ease.

<img src="https://github.com/SciQLop/SciQLopMedia/blob/main/screencasts/SciQLop_MMS.gif" alt="SciQLop smooth navigation" width="80%"/>

## Data Access Made Easy

Accessing data in SciQLop is as simple as a drag and drop from the tens of thousands of products readily available.
New empty panels show a built-in search overlay where you can type to find any product instantly, or drop one from the
product tree. The sidebar smart search goes further: it combines full-text and semantic ranking, so "magnetic field
mms burst" finds the right products even when your words don't match the catalog naming exactly.

<img src="https://github.com/SciQLop/SciQLopMedia/blob/main/screencasts/SciQLop_DragAndDrop.gif" alt="SciQLop drag and drop" width="80%"/>

## Jupyter Notebook Integration

SciQLop embeds a full IPython kernel and can launch a JupyterLab server connected to it.
Create and manipulate plots, define virtual products, and manage catalogs directly from your notebooks.
Dedicated IPython magics make common operations one-liners:

- `%plot <product>` — fuzzy-search and plot any product
- `%%vp` — define a virtual product from a cell function
- `%timerange` — get or set the time range of a panel
- `%install <packages>` — install packages into the workspace venv
- `%workspace` — inspect and manage the current workspace
- `%job` — submit, inspect, and cancel background jobs
- `%restart` — restart SciQLop in the same workspace

<p align="center">
<img src="pictures/sciqlop_jupyterlab_plot_side_by_side.png" alt="SciQLop Jupyter integration" width="80%"/>
</p>

## Catalogs

SciQLop provides a powerful catalog system for labeling and browsing events in your data:

- **One tree, three sections**: My catalogues (your own), Shared (projects shared with others) and Reference
  (public catalogues, AMDA, plugin lists), whichever provider they come from
- **Visual overlays**: catalogs are displayed as color-coded vertical spans on your plots
- **Color mapping**: color events by any metadata column (categorical or continuous with matplotlib colormaps)
- **Graphical editing**: in Edit mode, Shift+click where an event starts and click where it stops, then drag its edges
  to resize it; in Jump mode, pick an event to go to it
- **Smart catalogs**: save a search such as `tag:shock confidence:>=0.7` and the catalog fills itself
- **Full API from notebooks**: `catalogs.list()`, `catalogs.get()`, `catalogs.create()`, `catalogs.save()`,
  `catalogs.add_events()`, `catalogs.remove_events()`, `catalogs.filter()`, `catalogs.create_smart()` and more

<p align="center">
<img src="pictures/sciqlop_catalogs.png" alt="SciQLop catalogs" width="80%"/>
</p>

## Collaborative Catalog Editing

Sign in to a CoCat server and your catalogs follow you, and you can share projects: multiple users co-edit
catalogs in real time via [cocat-rs](https://github.com/SciQLop/cocat-rs) (CRDT-based synchronization). Create,
edit and delete events simultaneously — all changes are merged conflict-free across all connected clients.
Signed out, your catalogs stay on your computer.

Catalogs from older SciQLop versions (tscat, "My Catalogs") are imported at the first start.

## AI Assistant

SciQLop ships an agent chat dock with pluggable AI backends — Claude Code, Mistral Vibe, GitHub Copilot, OpenCode,
Kimi and Albert — installable from the Plugin Store. The assistant has access to dedicated tools: it can plot products,
fetch and describe data, run notebook cells, and inspect your workspace, all under your control.

- Name things with `@` (products, catalogs, files), `#` (what is on screen) and `/` (commands), or drag them into the chat.
- It asks before it changes anything, and what it did to your plots can be undone.
- The times and products it mentions are links to your plots, and its Python code runs where you read it.
- Several conversations can work at once, each in its tab, with the same agent or with different ones.

## Command Palette

Press **Ctrl+K** (**Cmd+K** on macOS) to open the command palette. It fuzzy-searches all available actions and supports multi-step argument
chains (e.g., select "Plot product" then pick the product). An LRU history boosts your most-used commands.

<p align="center">
<img src="pictures/sciqlop_command_palette.png" alt="SciQLop command palette" width="80%"/>
</p>

## Workspaces

SciQLop organizes your work into **workspaces**, each with its own isolated Python environment (managed by
[uv](https://github.com/astral-sh/uv)), installed packages, enabled plugins, and examples. Workspaces are described
by `.sciqlop` TOML manifests and managed from the welcome page.

<p align="center">
<img src="pictures/sciqlop_welcome.png" alt="SciQLop welcome page" width="80%"/>
</p>

## Plugin Store

Browse and install community plugins directly from within SciQLop. The built-in Plugin Store fetches a
[live registry](https://github.com/SciQLop/sciqlop-appstore), shows descriptions, tags, and GitHub stars, and
handles installation and updates via uv. A new plugin is loaded into the running application; an update needs a restart.

<p align="center">
<img src="pictures/sciqlop_appstore.png" alt="SciQLop Plugin Store" width="80%"/>
</p>

## Virtual Products

Define custom products with simple Python functions. Virtual products behave exactly like built-in products — they
respond to scroll and zoom with on-the-fly computation. The `%%vp` cell magic lets you define them right from a
notebook cell with type annotations for automatic axis configuration.

```python
import numpy as np
from SciQLop.user_api.virtual_products import create_virtual_product, VirtualProductType
import speasy as spz

def ace_b_magnitude(start: float, stop: float) -> spz.SpeasyVariable:
    b_gse = spz.get_data(spz.inventories.tree.amda.Parameters.ACE.MFI.ace_imf_all.imf, start, stop)
    return np.sqrt(b_gse["bx"] ** 2 + b_gse["by"] ** 2 + b_gse["bz"] ** 2)

ace_b_magnitude_virtual_prod = create_virtual_product(
    path='my_virtual_products/ace_b_magnitude',
    product_type=VirtualProductType.Scalar,
    callback=ace_b_magnitude,
    labels=["|b|"]
)
```

## Planetary Scenes

`panel.plot_scene("Earth environment")` draws a planet with its magnetopause and bow shock. Drop a spacecraft position
on it to add its orbit. Earth, Mars and Mercury are built in, and the boundaries of Earth can follow the measured solar
wind.

## Scripts Without a Window

`sciqlop --batch script.py` runs a Python script inside SciQLop without a window, for example to save quicklooks from a
container or a cron job:

```python
from SciQLop.user_api import TimeRange
from SciQLop.user_api.plot import create_plot_panel

panel = create_plot_panel()
panel.time_range = TimeRange("2015-10-16T13:00", "2015-10-16T13:10")
panel.plot("speasy/cda/MMS/MMS1/FGM/MMS1_FGM_SRVY_L2/mms1_fgm_b_gse_srvy_l2")
panel.settle()
panel.save("quicklook.png")
```

## Panel Templates

Save and restore complete plot layouts (time range, products, axis settings, markers) as templates.
Templates are stored as YAML files and can be shared, imported, or instantiated from the welcome page with one click.

## Theming

SciQLop ships with eight built-in themes, light and dark, that can be switched at runtime from the
settings panel. Icons automatically adapt to the current background color.

<p align="center">
<img src="pictures/sciqlop_theme.png" alt="SciQLop themes" width="80%"/>
</p>

## Speasy Plot Backend

SciQLop registers as a [speasy](https://github.com/SciQLop/speasy) plot backend, so calling `speasy.plot()` from
any notebook renders directly into SciQLop panels.

# Learn SciQLop

- **Guided tour**: on first use, SciQLop offers to take you from your first plot to your first event.
- **Guides**: short animations, each showing one thing to do, under Help › Guides.
- **Tutorials**: step-by-step tutorials (plotting, catalogs, virtual products, templates, scenes, scripts)
  are available on the [SciQLop website](https://sciqlop.github.io/tutorials/).
- **Bundled examples**: a growing list of Jupyter notebooks demonstrating common tasks, browsable from the welcome
  page and installed into your workspace on first use — see the [examples](SciQLop/examples) folder.
- **Workshlop**: our annual hands-on training workshop — see the page of the
  [2026 edition](https://sciqlop.github.io/workshlops/Workshlop-2026).

# How to Install SciQLop

## Windows Users

Download the installer from the [latest release](https://github.com/SciQLop/SciQLop/releases/latest) page and run it.

## Mac Users

Since SciQLop 0.7.1 we produce a Mac App Bundle that you can download from
the [latest release](https://github.com/SciQLop/SciQLop/releases/latest) page — pick the
right architecture for your Mac (ARM64 for Apple M1/2/3/4 chips and x86_64 for Intel).

## Linux Users

Download the AppImage from the
[latest release](https://github.com/SciQLop/SciQLop/releases/latest) and run it (after making it executable).

A [Flatpak manifest](scripts/flatpak) is also maintained (not yet published on Flathub).

## From Sources (for developers)

The installers and AppImages above are the recommended way to use SciQLop. If you want to work on SciQLop
itself, clone the repository and run it with [uv](https://github.com/astral-sh/uv), which handles the
virtualenv and dependencies automatically:

```bash
git clone https://github.com/SciQLop/SciQLop
cd SciQLop
uv run sciqlop
```

# Python User API Examples

SciQLop has a public API that allows users to create custom products and plots from the embedded Jupyter console or
any connected notebook.

- Creating plot panels:

```python
from SciQLop.user_api import TimeRange
from SciQLop.user_api.plot import create_plot_panel
from datetime import datetime

# all plots are stacked
p = create_plot_panel()
p.time_range = TimeRange(datetime(2015, 10, 22, 6, 4, 30), datetime(2015, 10, 22, 6, 6, 0))
p.plot("speasy/cda/MMS/MMS1/FGM/MMS1_FGM_BRST_L2/mms1_fgm_b_gsm_brst_l2")
p.plot("speasy/cda/MMS/MMS1/DIS/MMS1_FPI_BRST_L2_DIS_MOMS/mms1_dis_bulkv_gse_brst")
p.plot("speasy/cda/MMS/MMS1/DIS/MMS1_FPI_BRST_L2_DIS_MOMS/mms1_dis_energyspectr_omni_brst")

# tha_peif_sc_pot and tha_peif_en_eflux will share the same plot
p2 = create_plot_panel()
p2.plot("speasy/cda/THEMIS/THA/L2/THA_L2_ESA/tha_peif_en_eflux")
p2.plots[0].plot("speasy/cda/THEMIS/THA/L2/THA_L2_ESA/tha_peif_sc_pot")
p2.plot("speasy/cda/THEMIS/THA/L2/THA_L2_ESA/tha_peif_velocity_dsl")
```

> **_NOTE:_**  An easy way to get product paths is to drag a product from the Products Tree to any text zone or even
> your Python terminal.

- Using IPython magics (shorter):

```python
# Plot a product by fuzzy name
%plot mms1_fgm_b_gsm_brst

# Define a virtual product from a cell
%%vp --path my_products/b_magnitude
def b_mag(start: float, stop: float) -> "Scalar":
    import speasy as spz
    import numpy as np
    b = spz.get_data("amda/imf", start, stop)
    return np.sqrt(b["bx"]**2 + b["by"]**2 + b["bz"]**2)
```

- Working with catalogs from the console:

```python
from datetime import datetime, timezone
from SciQLop.user_api.catalogs import catalogs

# Create a new catalog with events, in your default project; it is stored at once
catalogs.create("Catalogs (cocat-rs)//my_events", [
    (datetime(2015, 10, 22, 6, 0, tzinfo=timezone.utc),
     datetime(2015, 10, 22, 7, 0, tzinfo=timezone.utc),
     {"type": "magnetopause_crossing"}),
])

# List all catalogs
for c in catalogs.list():
    print(c)

# Get the catalog back
cat = catalogs.get("Catalogs (cocat-rs)//my_events")
```

More examples can be found in the [examples](SciQLop/examples) folder — they are also available from the welcome screen.

# SciQLop Ecosystem

SciQLop is built on top of several libraries developed within the [SciQLop GitHub organization](https://github.com/SciQLop):

```
SciQLop
├── SciQLopPlots      — Scientific plotting widgets with Python bindings
│   └── NeoQCP        — C++ Qt6 rendering engine (QCustomPlot fork)
├── Speasy            — Space physics data access (AMDA, CDAWeb, CSA, SSCWeb)
│   ├── CDFpp         — High-performance CDF file reader (C++)
│   ├── SciQLop-cache — High-performance caching backend
│   └── speasy_proxy  — Caching proxy server for shared Speasy data access
└── cocat-rs          — Collaborative catalogs via CRDT (Rust, with Python bindings)
```

| Repository | Description | Language |
|------------|-------------|----------|
| [SciQLopPlots](https://github.com/SciQLop/SciQLopPlots) | High-level plotting widgets with Shiboken6/PySide6 bindings | C++/Python |
| [NeoQCP](https://github.com/SciQLop/NeoQCP) | Low-level rendering engine, QCustomPlot fork with QRhi GPU backend | C++ |
| [Speasy](https://github.com/SciQLop/speasy) | Unified access to space physics data archives | Python |
| [CDFpp](https://github.com/SciQLop/CDFpp) | Fast CDF (Common Data Format) reader/writer | C++ |
| [SciQLop-cache](https://github.com/SciQLop/SciQLop-cache) | High-performance caching layer for data requests | C++/Python |
| [speasy_proxy](https://github.com/SciQLop/speasy_proxy) | Caching proxy server for shared Speasy data access | Python |
| [cocat-rs](https://github.com/SciQLop/cocat-rs) | Collaborative catalog editing via CRDT, with a server | Rust/Python |
| [tscat](https://github.com/SciQLop/tscat) | The catalog library of older SciQLop versions, read once to import their catalogs | Python |

# Citing SciQLop

If you use SciQLop in your research, please cite it via its Zenodo DOI
([10.5281/zenodo.7379012](https://doi.org/10.5281/zenodo.7379012), covering all versions):

```bibtex
@software{sciqlop,
  author    = {Jeandet, Alexis and Aunai, Nicolas and Renard, Benjamin and Génot, Vincent and André, Nicolas},
  title     = {SciQLop},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.7379012},
  url       = {https://doi.org/10.5281/zenodo.7379012}
}
```

Citation metadata is also available in [CITATION.cff](CITATION.cff) (GitHub's "Cite this repository" button).

# Getting Help

- **Bug reports and feature requests**: [GitHub issues](https://github.com/SciQLop/SciQLop/issues)
- **Contact**: see the [contact page](https://sciqlop.github.io/Contact) on the website

# How to Contribute

Fork the repository, make your changes and submit a pull request. We will be happy to review and merge your changes.
Reports of bugs and feature requests are also welcome. Do not forget to star the project if you like it!

# License

SciQLop is free software, released under the [GNU General Public License v3.0](COPYING).

# Credits

The development of SciQLop is supported by the [CDPP](http://www.cdpp.eu/).<br />
We acknowledge support from the federation [Plas@Par](https://www.plasapar.sorbonne-universite.fr)

# Thanks

We would like to thank the developers of the following libraries that SciQLop depends on:

- [PySide6](https://doc.qt.io/qtforpython-6/index.html) for the GUI framework and Qt bindings.
- [QCustomPlot](https://www.qcustomplot.com/) for providing the plotting library.
- [uv](https://github.com/astral-sh/uv) for fast, reliable Python package management.
- [The Jupyter project](https://jupyter.org/) for providing the Jupyter notebook integration.
- [NumPy](https://numpy.org/) for providing a fast Python array library.
