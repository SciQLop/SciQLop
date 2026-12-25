"""Guide: write a virtual product in a notebook cell with %%vp, then plot it.

    python -m SciQLop.components.guides.authoring.core.write_a_virtual_product OUT_DIR      -> OUT_DIR/write-a-virtual-product.svg

Checked in the running app: Tools > Open JupyterLab opens the notebook as a tab beside the panels, so one
sees the notebook or the plots, never both. Running a %%vp cell registers its function as a virtual product
at the path given by --path, else at the function's name (user_api/virtual_products/magic.py): it shows at
the bottom of the Products tree and is dragged onto a panel like any product. The Products pane slides over
the panel. JupyterLab is simplified to its file tab and the cell; what the cell prints is left out.
"""
import html
import sys
from pathlib import Path

from SciQLop.components.guides.authoring import kit

P, T = "sqv", 14.0
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
clock = kit.Clock(T)
HOME, CELL, TAB, ICON, ROW, DROP = (600, 320), (560, 250), (92, 78), (35, 76), (128, 187), (470, 212)
RUN, SWITCH, OPEN, PRESS, RELEASE, RESET = 2.0, 4.0, 5.4, 6.9, 9.0, 13.2

LINES = kit.VP_CELL.splitlines()
CHAR = 6.3   # advance of the monospace font at 10.5 px, for the indents

STYLE = kit.base_style(P, f"{T:g}s") + f"""
/* Resting state = the result: the panel's tab, the product in the tree and plotted. */
.{P} .code text {{ font-family: monospace; font-size: 10.5px; }}
.{P} .cursor {{ animation-name: {P}-cursor; opacity: 0; }}
.{P} .ghost {{ animation-name: {P}-ghost; opacity: 0; }}
.{P} .lab {{ animation-name: {P}-lab; opacity: 0; }}
.{P} .panel {{ animation-name: {P}-panel; }}
.{P} .pane {{ animation-name: {P}-pane; }}
.{P} .tabhot {{ animation-name: {P}-tab; }}
.{P} .rowhot {{ animation-name: {P}-rowhot; opacity: 0; }}
.{P} .dzhot {{ animation-name: {P}-dzhot; opacity: 0; }}
.{P} .empty {{ animation-name: {P}-empty; opacity: 0; }}
.{P} .unrun {{ animation-name: {P}-unrun; opacity: 0; }}
.{P} .ran {{ animation-name: {P}-ran; }}
.{P} .key {{ animation-name: {P}-key; opacity: 0; }}
.{P} .wave {{ animation-name: {P}-wave; }}
""" + "".join(f".{P} .{n} {{ animation-name: {P}-{n}; }}\n" for n in ("run", "switch", "open", "press", "release", "s1", "s2", "s3")) \
    + kit.keyframes(f"{P}-cursor", clock.path([(0, HOME), (0.6, HOME), (1.6, CELL), (2.7, CELL), (3.8, TAB), (4.3, TAB), (5.2, ICON), (5.8, ICON),
                                               (6.7, ROW), (PRESS, ROW), (8.8, DROP), (12.4, DROP), (T, HOME)], lambda t: "opacity: 1;")) \
    + kit.keyframes(f"{P}-ghost", clock.path([(0, ROW), (PRESS - 0.05, ROW), (PRESS, ROW), (8.8, DROP), (RELEASE, DROP), (RELEASE + 0.3, DROP), (T, DROP)],
                                             lambda t: f"opacity: {1 if PRESS <= t <= RELEASE else 0};")) \
    + kit.keyframes(f"{P}-lab", clock.hidden((SWITCH, RESET + 0.4), fade=0.2)) \
    + kit.keyframes(f"{P}-panel", clock.shown((SWITCH, RESET + 0.4), fade=0.2)) \
    + kit.keyframes(f"{P}-pane", kit.pane_slide(clock, OPEN, RESET)) \
    + kit.keyframes(f"{P}-tab", clock.shown((OPEN - 0.1, RESET))) \
    + kit.keyframes(f"{P}-rowhot", clock.shown((6.6, RELEASE), fade=0.25)) \
    + kit.keyframes(f"{P}-dzhot", clock.shown((7.8, RELEASE))) \
    + kit.keyframes(f"{P}-empty", clock.hidden((RELEASE, RESET + 0.4))) \
    + kit.keyframes(f"{P}-unrun", clock.hidden((RUN, RESET))) \
    + kit.keyframes(f"{P}-ran", clock.shown((RUN, RESET))) \
    + kit.keyframes(f"{P}-key", clock.shown((RUN - 0.4, RUN + 0.6), fade=0.2)) \
    + kit.keyframes(f"{P}-wave", clock.shown((RELEASE + 0.2, RESET), fade=0.8)) \
    + "".join(kit.keyframes(f"{P}-{name}", clock.pulse(when)) for name, when in
              (("run", RUN), ("switch", SWITCH), ("open", OPEN), ("press", PRESS), ("release", RELEASE))) \
    + kit.keyframes(f"{P}-s1", clock.lit((0.5, 3.0))) + kit.keyframes(f"{P}-s2", clock.lit((3.3, RELEASE))) \
    + kit.keyframes(f"{P}-s3", clock.lit((RELEASE + 0.2, RESET - 0.3)))


def underline(x: float, width: float) -> str:
    return f'<line x1="{x}" y1="84" x2="{x + width}" y2="84" stroke="var(--accent)" stroke-width="2" stroke-linecap="round"/>'


CODE = "".join(f'<text x="{116 + CHAR * (len(line) - len(line.lstrip())):.1f}" y="{154 + 18 * i}">{html.escape(line.strip(), quote=False)}</text>'
               for i, line in enumerate(LINES) if line.strip())
LAB = f"""<g class="lab a">{underline(124, 118)}
  <rect x="60" y="96" width="624" height="256" rx="10" fill="none" stroke="var(--line)"/>
  <text x="76" y="115" class="small">my_products.ipynb</text><line x1="60" y1="124" x2="684" y2="124" stroke="var(--line)"/>
  <rect x="106" y="136" width="562" height="{18 * len(LINES) + 10}" rx="4" fill="var(--side)" stroke="var(--line)"/>
  <text x="76" y="154" class="small dim unrun a">[ ]:</text><text x="76" y="154" class="small dim ran a">[1]:</text>
  <g class="code">{CODE}</g></g>"""
PANEL = f"""<g class="panel a">{underline(66, 46)}
  <rect x="60" y="96" width="624" height="226" rx="10" fill="none" stroke="var(--line)"/>
  <g class="empty a">{kit.empty_panel(394)}</g>
  <rect class="dzhot a" x="76" y="109" width="592" height="200" rx="8" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="2"/>
  <g class="wave a">{kit.WAVE_FRAME}{kit.wave_plot(kit.VP_CYCLES)}</g>
  {kit.TIME_PILL}</g>"""
ROWS = ("".join(kit.tree_row(106 + 28 * i, 0, name, "closed") for i, name in enumerate(("Models", "Scenes", "speasy")))
        + kit.tree_row(190, 0, kit.VP_NAME))

BODY = f"""{kit.window(P, active="tree", tab_class="tabhot a")}
<text x="66" y="78" class="title">Panel 1</text><text x="124" y="78" class="title">{kit.ui("SciQLop JupyterLab")}</text>
{LAB}
{PANEL}
{kit.products_pane(ROWS, hot_y=190, pane_class="pane a")}
{kit.strip("tree", "tabhot a")}
{kit.ring("run", *CELL)}{kit.ring("switch", *TAB)}{kit.ring("open", ICON[0], ICON[1] - 3)}{kit.ring("press", ROW[0], ROW[1] - 3)}{kit.ring("release", *DROP)}
<g transform="translate({CELL[0]} {CELL[1]})">{kit.keycap("Shift+Enter", cls="key a")}</g>
{kit.ghost(kit.VP_NAME, width=98)}
{kit.CURSOR}
{kit.step(58, 1, "Run a %%vp cell in JupyterLab", "s1")}
{kit.step(290, 2, "Drag the new product onto a panel", "s2")}
{kit.step(560, 3, "It is plotted", "s3")}"""

SVG = kit.svg(P, "In the JupyterLab tab, run a notebook cell that starts with %%vp: its function becomes a product in the "
              "Products pane, under its own name. Go back to a panel's tab and drag the product onto it to plot it.", STYLE, BODY)
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "write-a-virtual-product.svg").write_text(SVG)
print(len(SVG))
