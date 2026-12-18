"""What a reduction editor needs: the extra axes of a variable (besides time), one choice per axis, and the
speasy ``reduce`` list those choices make (speasy.plotting.sciqlop_template). A plot shows time plus at most one
axis: keeping one axis gives a spectrogram, keeping none gives a line."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional, Sequence

import numpy as np

from SciQLop.components.plotting.backend.energy_flux import OP as ENERGY_FLUX, can_show_energy_flux

Mode = Literal["keep", "value", "sum", "mean", "integrate"]
MODES: tuple[Mode, ...] = ("keep", "value", "sum", "mean", "integrate")
_REDUCING = ("sum", "mean", "integrate")


@dataclass(frozen=True)
class AxisInfo:
    name: str
    unit: str
    lo: float
    hi: float
    size: int
    energy_flux: bool = False  # the values can be shown as an energy flux when this axis is the one kept


@dataclass(frozen=True)
class AxisChoice:
    mode: Mode = "mean"
    value: Optional[float] = None                  # for "value": the closest one is picked
    range: Optional[tuple[float, float]] = None    # for the others: only this part of the axis


class NeedsReduction(ValueError):
    """The data has more axes besides time than a plot can show."""

    def __init__(self, axes: Sequence[AxisInfo]):
        self.axes = tuple(axes)
        names = ", ".join(a.name or "unnamed" for a in self.axes)
        super().__init__(f"this product has {len(self.axes)} axes besides time ({names}): "
                         f"choose how to reduce it (right-click › Reduce)")


def _bounds(values) -> tuple[float, float]:
    try:
        values = np.asarray(values, dtype=float)
        with np.errstate(all="ignore"):
            return float(np.nanmin(values)), float(np.nanmax(values))
    except (TypeError, ValueError):
        return float("nan"), float("nan")


def axes_of(variable) -> tuple[AxisInfo, ...]:
    """The axes besides time, one per dimension of the values after the first."""
    axes = list(variable.axes[1:])
    if len(axes) != variable.values.ndim - 1:
        return ()
    return tuple(AxisInfo(name=a.name or "", unit=getattr(a, "unit", "") or "", lo=_bounds(a.values)[0],
                          hi=_bounds(a.values)[1], size=int(np.shape(a.values)[-1]),
                          energy_flux=can_show_energy_flux(variable.unit, getattr(a, "unit", None))) for a in axes)


def kept(choices: Sequence[AxisChoice]) -> int:
    return sum(c.mode == "keep" for c in choices)


def _looks_like_energy(axis: AxisInfo) -> bool:
    return "energ" in axis.name.lower() or axis.unit.strip().lower() in ("ev", "kev", "mev")


def default_choices(axes: Sequence[AxisInfo]) -> list[AxisChoice]:
    """Keep the energy axis (else the last one), average the others: an energy spectrogram for most particle
    distributions. Only where the editor starts: the user chooses."""
    keep = next((i for i, a in enumerate(axes) if _looks_like_energy(a)), len(axes) - 1)
    return [AxisChoice("keep" if i == keep else "mean") for i in range(len(axes))]


def _axis_key(axes: Sequence[AxisInfo], dimension: int):
    """The name when it is unique, else the dimension: operations run from the last axis to the first, so the
    dimensions of the axes not yet reduced never move."""
    name = axes[dimension - 1].name
    return name if name and [a.name for a in axes].count(name) == 1 else dimension


def _axis_operations(axis, choice: AxisChoice) -> list[dict]:
    if choice.mode == "value":
        return [{"op": "sel", "axis": axis, "value": choice.value, "method": "nearest"}]
    narrowed = [{"op": "sel", "axis": axis, "value": list(choice.range)}] if choice.range else []
    return narrowed + ([{"op": choice.mode, "axis": axis}] if choice.mode in _REDUCING else [])


def operations(axes: Sequence[AxisInfo], choices: Sequence[AxisChoice]) -> list[dict]:
    dimensions = range(len(axes), 0, -1)
    return [op for d in dimensions for op in _axis_operations(_axis_key(axes, d), choices[d - 1])]


def _choice(ops: list[dict]) -> Optional[AxisChoice]:
    """The choice that made these operations on one axis, None when the editor cannot make them."""
    sel = [op for op in ops if op["op"] == "sel"]
    rest = [op for op in ops if op["op"] != "sel"]
    if len(sel) > 1 or len(rest) > 1 or (rest and rest[0]["op"] not in _REDUCING) or any(
            set(op) - {"op", "axis", "value", "method"} for op in ops):
        return None
    value = sel[0]["value"] if sel else None
    if isinstance(value, (list, tuple)):
        if len(value) != 2 or None in value:
            return None
        return AxisChoice(rest[0]["op"] if rest else "keep", range=(float(value[0]), float(value[1])))
    if value is not None:
        return None if rest else AxisChoice("value", value=float(value))
    return AxisChoice(rest[0]["op"] if rest else "keep")


def show_as_from(ops: Sequence[dict]) -> Optional[str]:
    """How the editor shows the values: None as they are, "e2" times E², else an energy flux for that particle."""
    flux = next((op for op in ops if op.get("op") == ENERGY_FLUX), None)
    return None if flux is None else flux.get("species") or "e2"


def show_as_operations(show_as: Optional[str]) -> list[dict]:
    if show_as is None:
        return []
    return [{"op": ENERGY_FLUX}] if show_as == "e2" else [{"op": ENERGY_FLUX, "species": show_as}]


def choices_from(axes: Sequence[AxisInfo], ops: Sequence[dict]) -> Optional[list[AxisChoice]]:
    """The editor's choices that give ``ops``, None when it cannot show them (an isel, weights, edges, ...)."""
    ops = [op for op in ops if op.get("op") != ENERGY_FLUX]
    keys = [_axis_key(axes, d) for d in range(1, len(axes) + 1)]
    if any(op.get("axis") not in keys for op in ops):
        return None
    choices = [_choice([op for op in ops if op.get("axis") == key]) for key in keys]
    return None if None in choices else choices
