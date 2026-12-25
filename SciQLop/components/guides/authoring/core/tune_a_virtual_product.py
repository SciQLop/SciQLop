"""Guide: change a virtual product's adjustable inputs in the Properties pane.

    python -m SciQLop.components.guides.authoring.core.tune_a_virtual_product OUT_DIR      -> OUT_DIR/tune-a-virtual-product.svg

Verified in the code: each keyword argument with a default becomes an input (core/knobs/introspection.py),
listed under "Adjustable inputs" for the curve picked in the Properties pane's tree
(plotting/ui/knob_inspector/). A float input is a spin box, applied live after a short pause. Checked in the
running app: the tree is panel > plot > axes and curves, and typing 900 doubles the waves. The tree starts
folded there, and the curve's other details, above the inputs, are left out.
"""
import inspect
import sys
from pathlib import Path

from SciQLop.components.guides.authoring import kit
from SciQLop.components.plotting.ui.knob_inspector.extension import KnobInspectorExtension

P, T = "sqt", 13.0
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
clock = kit.Clock(T)
SECTION = inspect.signature(KnobInspectorExtension).parameters["title"].default   # "Adjustable inputs"
HOME, ICON, ROW, BOX = (600, 300), (35, 157), (140, 185), (176, 262)
OPEN, PICK, STEP, TYPED, RESET = 1.8, 3.6, 5.3, 6.2, 12.2


STYLE = kit.base_style(P, f"{T:g}s") + f"""
/* Resting state = the result: the curve picked, its period halved, the curve redrawn. */
.{P} .cursor {{ animation-name: {P}-cursor; opacity: 0; }}
.{P} .pane {{ animation-name: {P}-pane; }}
.{P} .tabhot {{ animation-name: {P}-tab; }}
.{P} .picked {{ animation-name: {P}-picked; }}
.{P} .inputs {{ animation-name: {P}-inputs; }}
.{P} .before {{ animation-name: {P}-before; opacity: 0; }}
.{P} .after {{ animation-name: {P}-after; }}
.{P} .focus {{ animation-name: {P}-focus; opacity: 0; }}
.{P} .old {{ animation-name: {P}-old; opacity: 0; }}
.{P} .new {{ animation-name: {P}-new; }}
""" + "".join(f".{P} .{n} {{ animation-name: {P}-{n}; }}\n" for n in ("open", "pick", "step", "s1", "s2", "s3")) \
    + kit.keyframes(f"{P}-cursor", clock.path([(0, HOME), (0.6, HOME), (1.5, ICON), (2.4, ICON), (3.3, ROW), (4.2, ROW), (5.0, BOX),
                                               (11.4, BOX), (T, HOME)], lambda t: "opacity: 1;")) \
    + kit.keyframes(f"{P}-pane", kit.pane_slide(clock, OPEN, RESET)) \
    + kit.keyframes(f"{P}-tab", clock.shown((OPEN - 0.1, RESET))) \
    + kit.keyframes(f"{P}-picked", clock.shown((PICK, RESET), fade=0.15)) \
    + kit.keyframes(f"{P}-inputs", clock.shown((PICK + 0.2, RESET))) \
    + kit.keyframes(f"{P}-focus", clock.shown((STEP, RESET - 0.5), fade=0.15)) \
    + kit.keyframes(f"{P}-before", clock.hidden((TYPED, RESET), fade=0.1)) \
    + kit.keyframes(f"{P}-after", clock.shown((TYPED, RESET), fade=0.1)) \
    + kit.keyframes(f"{P}-old", clock.hidden((TYPED + 0.5, RESET + 0.3), fade=0.6)) \
    + kit.keyframes(f"{P}-new", clock.shown((TYPED + 0.5, RESET), fade=0.6)) \
    + kit.keyframes(f"{P}-open", clock.pulse(OPEN)) + kit.keyframes(f"{P}-pick", clock.pulse(PICK)) + kit.keyframes(f"{P}-step", clock.pulse(STEP)) \
    + kit.keyframes(f"{P}-s1", clock.lit((0.5, 2.8))) + kit.keyframes(f"{P}-s2", clock.lit((3.0, 4.6))) \
    + kit.keyframes(f"{P}-s3", clock.lit((4.8, RESET - 0.3)))


def spin_box(y, name, values):
    """An input of the pane: its name, and under it the box."""
    texts = "".join(f'<text x="70" y="{y + 23}" class="small {cls}">{value}</text>' for cls, value in values)
    return (f'<text x="62" y="{y}" class="small">{name}</text>'
            f'<rect x="62" y="{y + 8}" width="168" height="22" rx="5" fill="var(--win)" stroke="var(--line)"/>{texts}'
            f'<path d="M216 {y + 17} l4 -4 l4 4 M216 {y + 21} l4 4 l4 -4" fill="none" stroke="var(--dim)" stroke-width="1.2"/>')


TREE = ((0, "Panel 1", "open"), (1, "Plot", "open"), (2, "X Axis", None), (2, "Y Axis", None), (2, kit.VP_NAME, "closed"))
ROWS = ("".join(kit.tree_row(104 + 21 * i, depth, name, arrow) for i, (depth, name, arrow) in enumerate(TREE))
        + '<line x1="57" y1="206" x2="233" y2="206" stroke="var(--line)"/>'
        + f'<g class="inputs a"><text x="62" y="227" class="title">{kit.ui(SECTION)}</text>'
        + spin_box(246, "period", [("before a", "1800.000000"), ("after a", "900")])
        + '<rect class="focus a" x="62" y="254" width="168" height="22" rx="5" fill="none" stroke="var(--accent)" stroke-width="2"/>'
        + spin_box(294, "amplitude", [("", "1.000000")]) + "</g>")

BODY = f"""{kit.window(P, active="plot_properties", tab_class="tabhot a")}
{kit.panel_frame()}
{kit.WAVE_FRAME}
{kit.wave_plot(kit.VP_CYCLES, "old a")}
{kit.wave_plot(2 * kit.VP_CYCLES, "new a")}
{kit.time_pill(474)}
{kit.pane(kit.ui("Properties"), ROWS, hot_y=188, pane_class="pane a", hot_class="picked a")}
{kit.strip("plot_properties", "tabhot a")}
{kit.ring("open", ICON[0], ICON[1] - 3)}{kit.ring("pick", ROW[0], ROW[1] - 3)}{kit.ring("step", *BOX)}
{kit.CURSOR}
{kit.step(58, 1, "Open the Properties pane", "s1")}
{kit.step(272, 2, "Pick the curve", "s2")}
{kit.step(430, 3, "Change an input: the curve follows", "s3")}"""

SVG = kit.svg(P, "Open the Properties pane from the left edge and pick a virtual product's curve: its keyword arguments "
              "are listed under Adjustable inputs. Change one and the curve is computed again.", STYLE, BODY)
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "tune-a-virtual-product.svg").write_text(SVG)
print(len(SVG))
