"""Guide: save a panel as an image from a plot's right-click menu.

    python -m SciQLop.components.guides.authoring.core.export_a_panel OUT_DIR      -> OUT_DIR/export-a-panel.svg

Verified in the running application (plotting/ui/time_sync_panel.py): the menu's entries, their order and
the Export submenu's. A file dialog asks where to save the image. JPEG, BMP and the web viewer are left out.
"""
import sys
from pathlib import Path

from SciQLop.components.guides.authoring import kit

P, T = "sqr", 12.0
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
clock = kit.Clock(T)
MENU, SUB, WIDTH = (250, 130), (396, 196), 150
ENTRIES = ("Catalogs", "Crosshair", "Autoscale", "Properties", "Export", "Panel templates")
SHOWN = [kit.ui(name) for name in ENTRIES]
SHOWN[2] += " &amp; Layout"
FORMATS = [f"{kit.ui('Export as')} PNG…", f"{kit.ui('Export as')} PDF…", kit.ui("Copy Python code")]
row = lambda menu, i: menu[1] + 14 + 22 * i
HOME, PLOT = (575, 318), (250, 130)
EXPORT, PNG = (320, row(MENU, 4)), (450, row(SUB, 0))
OPEN, HOVER, PICK, RESET = 1.9, 4.0, 6.8, 11.2

STYLE = kit.base_style(P, f"{T:g}s") + f"""
/* Resting state = the menu open on Export: what the guide is about. */
.{P} .cursor {{ animation-name: {P}-cursor; opacity: 0; }}
.{P} .badge {{ animation-name: {P}-badge; opacity: 0; }}
.{P} .menu {{ animation-name: {P}-menu; }}
.{P} .exporthot {{ animation-name: {P}-exporthot; }}
.{P} .sub {{ animation-name: {P}-sub; }}
.{P} .pnghot {{ animation-name: {P}-pnghot; opacity: 0; }}
.{P} .saved {{ animation-name: {P}-saved; opacity: 0; }}
""" + "".join(f".{P} .{name} {{ animation-name: {P}-{name}; }}\n" for name in ("k0", "k1", "s1", "s2", "s3")) \
    + kit.keyframes(f"{P}-cursor", clock.path([(0, HOME), (0.6, HOME), (1.7, PLOT), (2.6, PLOT), (3.8, EXPORT), (4.8, EXPORT),
                                               (5.3, (400, EXPORT[1])), (6.2, PNG), (7.4, PNG), (T, HOME)], lambda t: "opacity: 1;")) \
    + kit.keyframes(f"{P}-badge", clock.shown((1.5, 2.6), fade=0.2)) \
    + kit.keyframes(f"{P}-menu", clock.shown((OPEN, PICK), fade=0.15)) \
    + kit.keyframes(f"{P}-exporthot", clock.shown((HOVER - 0.3, PICK), fade=0.15)) \
    + kit.keyframes(f"{P}-sub", clock.shown((HOVER, PICK), fade=0.2)) \
    + kit.keyframes(f"{P}-pnghot", clock.shown((6.0, PICK), fade=0.15)) \
    + kit.keyframes(f"{P}-saved", clock.shown((PICK + 0.6, RESET))) \
    + kit.keyframes(f"{P}-k0", clock.pulse(OPEN)) + kit.keyframes(f"{P}-k1", clock.pulse(PICK)) \
    + kit.keyframes(f"{P}-s1", clock.lit((0.5, 3.0))) + kit.keyframes(f"{P}-s2", clock.lit((3.3, 5.4))) \
    + kit.keyframes(f"{P}-s3", clock.lit((5.8, RESET - 0.2)))

ARROWS = "".join(f'<path d="M{MENU[0] + WIDTH - 16} {row(MENU, i) - 4} l5 4 l-5 4 z" fill="var(--dim)"/>' for i in (0, 2, 3, 4, 5))
hot = lambda cls, menu, i: f'<rect class="{cls} a" x="{menu[0] + 4}" y="{menu[1] + 5 + 22 * i}" width="{WIDTH - 8}" height="20" rx="5" fill="var(--accent-soft)"/>'
SAVED = (f'<g class="saved a"><rect x="290" y="190" width="184" height="38" rx="19" fill="var(--win)" stroke="var(--accent)" stroke-width="1.5"/>'
         f'<path d="M308 209 l6 6 l11 -12" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
         f'<text x="336" y="213.5">Panel saved as PNG</text></g>')

BODY = f"""{kit.window(P)}
{kit.panel_frame()}
{kit.static_plot(76, 104, 592, {"bx": "c1", "by": "c2", "bz": "c3"})}
{kit.static_plot(76, 214, 592, {"density": "c3"})}
{kit.time_pill(474)}
<g class="menu a">{kit.popup(*MENU, WIDTH, SHOWN)}{ARROWS}</g>
{hot("exporthot", MENU, 4)}
<g class="sub a">{kit.popup(*SUB, WIDTH, FORMATS)}</g>
{hot("pnghot", SUB, 0)}
{SAVED}
<g transform="translate({PLOT[0]} {PLOT[1] - 56})">{kit.keycap("Right-click", cls="badge a")}</g>
{kit.ring("k0", PLOT[0], PLOT[1])}{kit.ring("k1", PNG[0], PNG[1] - 3)}
{kit.CURSOR}
{kit.step(66, 1, "Right-click a plot", "s1")}
{kit.step(250, 2, "Open Export", "s2")}
{kit.step(400, 3, "Pick an image or the Python code", "s3")}"""

SVG = kit.svg(P, "Right-click a plot and open Export: save the panel as a PNG or PDF, or copy the Python code that makes it again.", STYLE, BODY)
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "export-a-panel.svg").write_text(SVG)
print(len(SVG))
