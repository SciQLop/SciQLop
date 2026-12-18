"""A particle distribution's phase space density f as a differential energy flux, J_E = 2 E² f / m², the quantity
instruments' omni spectrograms show (Wüest, Evans & von Steiger, ISSI SR-007, 2007, chapter 2). Without a
particle it is f E² in the data's units: the same picture, no mass to guess. Only pure numpy and speasy here, so
an exported notebook can import it."""
from __future__ import annotations

from typing import Optional

import numpy as np

OP = "energy_flux"
FLUX_UNIT = "keV/(cm^2 s sr keV)"
_EV = 1.602176634e-19
SPECIES = {"proton": 1.67262192e-27, "electron": 9.1093837e-31, "alpha": 6.6446573e-27, "oxygen+": 2.6567626e-26}
_TO_S3_PER_M6 = {"s^3/cm^6": 1e12, "s^3/m^6": 1.0, "s^3/km^6": 1e-18}
_TO_JOULE = {"ev": _EV, "kev": 1e3 * _EV, "mev": 1e6 * _EV}
_PER_M2_TO_PER_CM2 = 1e-4


def _normalized(unit: Optional[str]) -> str:
    return (unit or "").replace(" ", "").replace("**", "^").lower()


def can_show_energy_flux(values_unit: Optional[str], axis_unit: Optional[str]) -> bool:
    return _normalized(values_unit) in _TO_S3_PER_M6 and _normalized(axis_unit) in _TO_JOULE


def _energy_axis(variable):
    axes = variable.axes[1:]
    if len(axes) != 1 or not can_show_energy_flux(variable.unit, getattr(axes[0], "unit", None)):
        raise ValueError("an energy flux needs a phase space density (like s^3/cm^6) with only its energy axis kept")
    return axes[0]


def _scale(variable, energy, species: Optional[str]):
    e = np.asarray(energy.values, dtype=float)
    if species is None:
        return e ** 2, f"{variable.unit} × {energy.unit}^2"
    if species not in SPECIES:
        raise ValueError(f"unknown particle {species!r}: expected one of {', '.join(SPECIES)}")
    joules = e * _TO_JOULE[_normalized(energy.unit)]
    f_si = _TO_S3_PER_M6[_normalized(variable.unit)]
    return 2.0 * joules ** 2 / SPECIES[species] ** 2 * f_si * _PER_M2_TO_PER_CM2, FLUX_UNIT


def energy_flux(variable, species: Optional[str] = None):
    """``variable``: time and one energy axis, the energy kept by a reduction. Returns a new variable."""
    scale, unit = _scale(variable, _energy_axis(variable), species)
    flux = variable.astype(np.float64)
    flux.values[:] = flux.values * scale
    flux.meta["UNITS"] = unit
    return flux
