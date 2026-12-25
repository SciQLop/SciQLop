"""Guide: plot a product from an empty panel's search box.

    python -m SciQLop.components.guides.authoring.core.search_and_plot OUT_DIR      -> OUT_DIR/search-and-plot.svg

Verified in the running application (plotting/ui/product_search_overlay.py): results come while typing,
one line each with the product's whole path, and a click on one plots it in the panel. The four lines
drawn are the first ones for this search with AMDA's products.
"""
import sys
from pathlib import Path

from SciQLop.components.guides.authoring import kit

P, T = "sqf", 12.0
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
clock = kit.Clock(T)
CX, LEFT = 372, 222                                  # the panel's middle, and the search box's left edge
TYPED = (("ace", 2.4), ("ace mfi", 3.2), ("ace mfi final", 4.0))
FOUND = [f"amda/Parameters/ACE/{end}" for end in ("MFI/final / prelim/|b|", "MFI/final / prelim/b_gse", "MFI/final / prelim/b_gsm", "SWEPAM/sw : final/v_gse")]
ROW_Y = [188 + 24 * i for i in range(len(FOUND))]
HOME, BOX, RESULT = (575, 318), (300, 155), (400, ROW_Y[1] - 3)
FOCUS, LISTED, PICK, RESET = 1.7, 4.4, 6.6, 11.4

STYLE = kit.base_style(P, f"{T:g}s") + f"""
/* Resting state = the result: the product plotted. */
.{P} .cursor {{ animation-name: {P}-cursor; opacity: 0; }}
.{P} .empty {{ animation-name: {P}-empty; opacity: 0; }}
.{P} .hint {{ animation-name: {P}-hint; }}
.{P} .focus {{ animation-name: {P}-focus; opacity: 0; }}
.{P} .found {{ animation-name: {P}-found; opacity: 0; }}
.{P} .zone {{ animation-name: {P}-zone; }}
.{P} .rowhot {{ animation-name: {P}-rowhot; opacity: 0; }}
.{P} .plot {{ animation-name: {P}-plot; }}
""" + "".join(f".{P} .w{i} {{ animation-name: {P}-w{i}; opacity: 0; }}\n" for i in range(len(TYPED))) \
    + "".join(f".{P} .{name} {{ animation-name: {P}-{name}; }}\n" for name in ("k0", "k1", "s1", "s2", "s3", "t0", "t1", "t2")) \
    + kit.keyframes(f"{P}-cursor", clock.path([(0, HOME), (0.6, HOME), (1.5, BOX), (4.8, BOX), (6.0, RESULT), (7.4, RESULT), (8.4, HOME), (T, HOME)],
                                              lambda t: "opacity: 1;")) \
    + kit.keyframes(f"{P}-empty", clock.hidden((PICK + 0.1, RESET + 0.2))) \
    + kit.keyframes(f"{P}-hint", clock.hidden((TYPED[0][1] - 0.1, RESET), fade=0.1)) \
    + kit.keyframes(f"{P}-focus", clock.shown((FOCUS, PICK), fade=0.15)) \
    + "".join(kit.keyframes(f"{P}-w{i}", clock.shown((start, TYPED[i + 1][1] if i + 1 < len(TYPED) else PICK + 0.3), fade=0.02))
              for i, (_, start) in enumerate(TYPED)) \
    + kit.keyframes(f"{P}-found", clock.shown((LISTED, PICK + 0.1))) \
    + kit.keyframes(f"{P}-zone", clock.hidden((LISTED - 0.2, RESET), fade=0.2)) \
    + kit.keyframes(f"{P}-rowhot", clock.shown((5.8, PICK + 0.1), fade=0.2)) \
    + kit.keyframes(f"{P}-plot", clock.shown((PICK + 0.4, RESET))) \
    + "".join(kit.keyframes(f"{P}-t{i}", clock.drawn(PICK + 0.6 + 0.35 * i)) for i in range(3)) \
    + kit.keyframes(f"{P}-k0", clock.pulse(FOCUS)) + kit.keyframes(f"{P}-k1", clock.pulse(PICK)) \
    + kit.keyframes(f"{P}-s1", clock.lit((0.5, 4.9))) + kit.keyframes(f"{P}-s2", clock.lit((5.2, PICK + 0.2))) \
    + kit.keyframes(f"{P}-s3", clock.lit((PICK + 0.6, RESET - 0.3)))

SEARCH = (f'<text x="{LEFT + 12}" y="157" class="small dim hint a">{kit.ui("Search products")}…</text>'
          + "".join(f'<text x="{LEFT + 12}" y="157" class="w{i} a">{words}</text>' for i, (words, _) in enumerate(TYPED))
          + f'<rect class="focus a" x="{LEFT}" y="141" width="300" height="24" rx="6" fill="none" stroke="var(--accent)" stroke-width="2"/>')
RESULTS = (f'<g class="found a"><rect x="{LEFT}" y="168" width="300" height="102" rx="6" fill="var(--win)" stroke="var(--line)"/>'
           f'<rect class="rowhot a" x="{LEFT + 4}" y="{ROW_Y[1] - 15}" width="292" height="22" rx="5" fill="var(--accent-soft)"/>'
           + "".join(f'<text x="{LEFT + 12}" y="{y}" class="small">{path}</text>' for y, path in zip(ROW_Y, FOUND)) + "</g>")

BODY = f"""{kit.window(P)}
{kit.panel_frame()}
<g class="empty a">{kit.empty_panel(CX, SEARCH, "zone a")}{RESULTS}</g>
<g class="plot a">{kit.field_plot(108, "a")}</g>
{kit.time_pill(474)}
{kit.ring("k0", BOX[0], BOX[1] - 3)}{kit.ring("k1", *RESULT)}
{kit.CURSOR}
{kit.step(66, 1, "Type what you look for", "s1")}
{kit.step(276, 2, "Click a result", "s2")}
{kit.step(460, 3, "The data is plotted", "s3")}"""

SVG = kit.svg(P, "Type a mission, an instrument or a parameter in an empty panel's search box, then click a result to plot it.", STYLE, BODY)
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "search-and-plot.svg").write_text(SVG)
print(len(SVG))
