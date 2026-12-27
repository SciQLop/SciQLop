from collections.abc import MutableMapping
from operator import attrgetter
from typing import Optional, Tuple, List, Union

import numpy as np

from SciQLop.core import TimeRange
from SciQLop.core.enums import DataOrder, GraphType
from SciQLop.core.plot_hints import PlotHints
from SciQLop.core import tracing
from SciQLop.components import sciqlop_logging
from speasy.products import SpeasyVariable, VariableAxis
from speasy.core import datetime64_to_epoch
from SciQLop.core.extensions import ExtensionPoint, NotRegistered, contribute_taking_over, declare
from SciQLop.user_api.data_types import Colored
from SciQLop.user_api.threading import on_main_thread
from .color_axis import ColorAxis
from .axes_reduction import NeedsReduction, axes_of
from .energy_flux import OP as ENERGY_FLUX, energy_flux

log = sciqlop_logging.getLogger(__name__)

DataProviderReturnType = Union[
    SpeasyVariable, Tuple[np.ndarray, np.ndarray], Tuple[np.ndarray, np.ndarray, np.ndarray], List[np.ndarray]]

DATA_PROVIDERS = declare(ExtensionPoint(
    "sciqlop.data_providers", object, what="data provider", key=attrgetter("name"),
    doc="Data providers by name; a product-tree node names its provider."))


class _ProvidersView(MutableMapping):
    """The historical `providers` dict, read and written through sciqlop.data_providers."""

    def __getitem__(self, name):
        try:
            return DATA_PROVIDERS.get(name)
        except NotRegistered:
            raise KeyError(name) from None

    def __setitem__(self, name, provider):
        if getattr(provider, "name", None) != name:
            raise ValueError(f"provider {provider!r} is named {getattr(provider, 'name', None)!r}, not {name!r}")
        register_provider(provider)

    def __delitem__(self, name):
        if name not in DATA_PROVIDERS:
            raise KeyError(name)
        DATA_PROVIDERS.remove(name)

    def __iter__(self):
        return iter([p.name for p in DATA_PROVIDERS.list()])

    def __len__(self):
        return len(DATA_PROVIDERS.list())


providers = _ProvidersView()


def provider_of(node):
    """The data provider serving a products-tree node, None when there is none. A product of Speasy's inventory names
    its archive (cda, amda...): Speasy serves them all."""
    if node is None:
        return None
    provider = providers.get(node.provider())
    if provider is None and node.metadata("speasy_id"):
        return providers.get("Speasy")
    return provider


@on_main_thread
def register_provider(provider) -> None:
    """A provider re-created under its name replaces the old one, as the `providers` dict always did (spec §7);
    taking over another owner's name is logged, because the spec's raise would break virtual-product re-runs."""
    contribute_taking_over(DATA_PROVIDERS, provider, log)


def _ensure_contiguous(v):
    return np.ascontiguousarray(v)


def _has_zero_width_component(arrays) -> bool:
    """True if any array has a zero-length component dimension (e.g. ``(N, 0)``).
    Such a buffer makes ``stride == 0`` in the C++ row-major multi data source,
    tripping ``Q_ASSERT(stride > 0)`` and aborting the process. An empty time
    vector (``rows == 0``) is fine — only non-leading dimensions matter here."""
    return any(
        getattr(a, "ndim", 0) >= 2 and 0 in getattr(a, "shape", ())[1:]
        for a in arrays
    )


def _node_label(node) -> str:
    try:
        path = node.path()
        if path:
            return "/".join(path) if isinstance(path, (list, tuple)) else str(path)
    except Exception:
        pass
    try:
        return str(node.name())
    except Exception:
        return object.__repr__(node)  # not repr(): it raises for a node that left the tree


def _variable_volume(v) -> tuple:
    try:
        return int(len(v.time)), int(v.values.nbytes)
    except Exception:
        return 0, 0


def _filter_axis_numeric_axes(axes: List[VariableAxis]) -> List[VariableAxis]:
    return [
        axis for axis in axes if np.issubdtype(axis.values.dtype, np.number)
    ]


_EPOCH_CHUNK = 1 << 20


def epoch_in_place(time: np.ndarray) -> np.ndarray:
    """datetime64[ns] -> float64 epoch seconds in the same buffer (both are 8 bytes wide).
    Chunked: one whole-array in-place multiply makes numpy copy the overlapping input
    first, which is the very allocation this avoids. Other layouts get a copy."""
    if time.dtype != np.dtype("datetime64[ns]") or not time.flags.c_contiguous \
            or not time.flags.writeable:
        return datetime64_to_epoch(time)
    ticks = time.view(np.int64)
    seconds = ticks.view(np.float64)
    for start in range(0, len(ticks), _EPOCH_CHUNK):
        chunk = slice(start, start + _EPOCH_CHUNK)
        np.multiply(ticks[chunk], 1e-9, out=seconds[chunk], casting="unsafe")
    return seconds


def _is_time_sorted(time: np.ndarray) -> bool:
    """True if `time` is non-decreasing along the last axis (matches np.diff's
    default axis). Avoids np.diff's subtraction pass -- ~2x faster."""
    return bool(np.all(time[..., :-1] <= time[..., 1:]))


def _sort_axis_by_time(axis: VariableAxis, sorted_indices) -> VariableAxis:
    if axis.is_time_dependent:
        axis.values[:] = axis.values[sorted_indices]
    return axis


def _sort_variable_by_time(variable: SpeasyVariable) -> SpeasyVariable:
    sorted_indices = np.argsort(variable.time)
    for i in range(len(variable.axes)):
        _sort_axis_by_time(variable.axes[i], sorted_indices)
    variable.values[:] = variable.values[sorted_indices]
    return variable


_said_no_reduce: set[str] = set()
REDUCE_OPS = ("isel", "sel", "sum", "mean", "integrate")  # speasy.plotting.sciqlop_template.OPERATIONS


def _checked_op_names(operations) -> None:
    """Said even when this speasy cannot reduce: a template naming an op nobody has is wrong anywhere."""
    known = REDUCE_OPS + (ENERGY_FLUX,)
    for op in operations:
        name = op.get("op") if isinstance(op, dict) else None
        if name not in known:
            raise ValueError(f"unknown reduce operation {name!r}: expected one of {', '.join(known)}")


def split_energy_flux(operations) -> tuple[list, Optional[dict]]:
    """speasy's operations, and SciQLop's energy flux conversion, applied after them, if any."""
    flux = [op for op in operations if op.get("op") == ENERGY_FLUX]
    if len(flux) > 1:
        raise ValueError("a reduction converts to an energy flux once at most")
    return [op for op in operations if op.get("op") != ENERGY_FLUX], (flux[0] if flux else None)


def _speasy_apply_operations():
    """speasy's own template code (SciQLop/speasy#446), so SciQLop reduces exactly as speasy's quicklooks do;
    None with an older speasy (no speasy.signal.reduction.dimension, no n-dimension indexing either)."""
    try:
        from speasy.plotting.sciqlop_template import apply_operations
        from speasy.signal.reduction import dimension  # noqa: F401
    except ImportError:
        return None
    return apply_operations


def _unreduced(variable, product: str, why: str):
    if product not in _said_no_reduce:
        _said_no_reduce.add(product)
        log.warning(f"{product}: the template asks to reduce it, but {why}; plotting it unreduced")
    return variable


def reduced(variable, operations, product: str):
    """``variable`` after a template's ``reduce`` operations, applied by speasy's template code. An older
    speasy, or data that is not a SpeasyVariable, is drawn as it is, said once per product."""
    if not operations or variable is None:
        return variable
    _checked_op_names(operations)
    apply_operations = _speasy_apply_operations()
    if apply_operations is None:
        return _unreduced(variable, product, "this speasy cannot reduce (a newer one, with SciQLop/speasy#446, can)")
    if not isinstance(variable, SpeasyVariable):
        return _unreduced(variable, product, "its data is not a SpeasyVariable")
    speasy_ops, flux = split_energy_flux(operations)
    variable = apply_operations(variable, speasy_ops) if speasy_ops else variable
    return energy_flux(variable, flux.get("species")) if flux else variable


def _drawable(variable, source):
    """``variable`` when a plot can show it: time plus at most one axis. Otherwise the user chooses a reduction
    of ``source``, the variable before any; with a speasy that cannot reduce, it is drawn as it is."""
    too_many_axes = isinstance(variable, SpeasyVariable) and variable.values.ndim > 2
    if too_many_axes and _speasy_apply_operations() is not None:
        raise NeedsReduction(axes_of(source))
    return variable


def _tell_source_axes(variable, on_source_axes) -> None:
    if on_source_axes is not None and isinstance(variable, SpeasyVariable) and variable.values.ndim > 1:
        on_source_axes(axes_of(variable))


class DataProvider:
    def __init__(self, name: str, data_order: DataOrder = DataOrder.X_FIRST, cacheable: bool = False,
                 owns_fetched_variables: bool = False):
        self._name = name
        self._data_order = data_order
        self._cacheable = cacheable
        # True when get_data returns a fresh variable nobody else keeps, so its buffers
        # may be reused (the time array becomes the epoch array). A virtual product may
        # return a variable it keeps, hence the default.
        self._owns_fetched_variables = owns_fetched_variables
        register_provider(self)

    @property
    def name(self) -> str:
        return self._name

    @property
    def data_order(self) -> DataOrder:
        return self._data_order

    @property
    def cacheable(self) -> bool:
        """True when get_data returns full-resolution data whatever the range: each
        key-axis graph then prefetches 2x its view and SciQLopPlots serves pans inside it
        from its own cache (``time_sync_panel._apply_prefetch_margin``, read via
        getattr). SciQLop keeps no result cache of its own."""
        return self._cacheable

    def labels(self, node) -> List[str]:
        pass

    def graph_type(self, node) -> GraphType:
        pass

    def plot_hints(self, node) -> PlotHints:
        return PlotHints()

    def plot_hints_from_variable(self, node, variable) -> PlotHints:
        """Compute extra hints from a successfully fetched data variable.

        Called at most once per plot, after the first fetch that returned
        non-empty data. Defaults to no extra hints.
        """
        return PlotHints()

    def data_meta_from_variable(self, node, variable) -> dict:
        """Return JSON-friendly metadata read off a fetched data variable.

        Called at most once per plot, after the first successful fetch, to
        enrich the graph's context with stream-level metadata (the inventory
        only knows what it advertises). Defaults to none. Implementations must
        return QVariant/JSON-friendly values (see speasy_hints.jsonable_meta).
        """
        return {}

    def coverage(self, node) -> Optional[TimeRange]:
        """The product's time coverage as its inventory states it, or None when
        unknown. Defaults to unknown."""
        return None

    def get_knobs(self, product) -> list:
        """Return a list of KnobSpec for this product (empty = not parameterized)."""
        return []

    def _get_data(self, node, start, stop, on_variable=None, knobs=None, reduce=None, on_source_axes=None) -> Union[
        List[np.ndarray], Tuple[np.ndarray, np.ndarray], Tuple[np.ndarray, np.ndarray, np.ndarray]]:
        product = _node_label(node)
        try:
            with tracing.zone("provider._get_data", cat="data",
                              provider=self._name, product=product,
                              start=float(start), stop=float(stop)):
                with tracing.zone("provider.get_data", cat="data",
                                  provider=self._name, product=product,
                                  start=float(start), stop=float(stop)):
                    v = self.get_data(node, start, stop, knobs=knobs) if knobs is not None \
                        else self.get_data(node, start, stop)
                _tell_source_axes(v, on_source_axes)
                v = _drawable(reduced(v, reduce, product), v)
                if v is not None and on_variable is not None:
                    try:
                        on_variable(v.data if isinstance(v, Colored) else v)
                    except Exception:
                        log.debug("on_variable callback failed", exc_info=True)
                if isinstance(v, Colored):
                    return self._colored_buffers(node, product, v)
                return self._to_buffers(node, product, v, by_shape=bool(reduce))
        except Exception:
            # Not logged here: _get_data's only caller (_ProductCallbackBase._fetch,
            # in time_sync_panel.py) records it as the graph's last_error and logs
            # it with its traceback. Re-raised instead of swallowed to [] for that.
            raise

    def _colored_buffers(self, node, product, c: Colored):
        try:
            c = c.checked()
        except ValueError as e:
            log.error(f"{product}: dropping batch, bad colour values: {e}")
            return []
        data = self._to_buffers(node, product, c.data)
        if not len(data):
            return []
        return {"data": list(data), "color": c.color}

    def _to_buffers(self, node, product, v, by_shape: bool = False):
        """``by_shape``: a line or a spectrogram as the data's axes say, not as the product's type says (a reduced
        distribution, a spectrogram integrated over its energies)."""
        if v is None:
            tracing.counter("provider.points", 0, cat="data")
            return []
        if isinstance(v, list) or isinstance(v, tuple):
            if _has_zero_width_component(v):
                log.warning(f"{product}: dropping data with a zero-width "
                            f"component (shapes {[getattr(a, 'shape', None) for a in v]})")
                return []
            return v
        n_points, n_bytes = _variable_volume(v)
        tracing.counter("provider.points", n_points, cat="data")
        tracing.counter("provider.bytes", n_bytes, cat="data")
        with tracing.zone("provider.post_process", cat="data",
                          provider=self._name, product=product,
                          n_points=n_points, n_bytes=n_bytes):
            if not _is_time_sorted(v.time):
                v = _sort_variable_by_time(v)
            time = epoch_in_place(v.time) if self._owns_fetched_variables \
                else datetime64_to_epoch(v.time)
            axes = _filter_axis_numeric_axes(v.axes[1:])
            as_lines = not by_shape and self.graph_type(node) in (GraphType.MultiLines, GraphType.SingleLine)
            if len(axes) == 0 or as_lines:
                result = [time, _ensure_contiguous(v.values)]
            else:
                result = [time, _ensure_contiguous(axes[0].values), _ensure_contiguous(v.values)]
            if _has_zero_width_component(result):
                log.warning(f"{product}: dropping data with a zero-width "
                            f"component (shapes {[a.shape for a in result]})")
                return []
            return result

    def color_axis(self, node) -> Optional[ColorAxis]:
        return None

    def get_data(self, node, start: float, stop: float, knobs=None) -> DataProviderReturnType:
        pass

    def python_snippets(self, ctx, graph=None) -> dict:
        """Return a {label: snippet} dict of paste-ready Python variants
        that reproduce this graph's data fetch and plot.

        `graph` is the live SciQLopPlots graph (when available), so the
        provider can read the panel's current time range. Default returns
        {} — the consumer adds no actions. Providers override to offer
        named variants like "Reproduce in SciQLop" and "Notebook (matplotlib)".
        The panel menu shows "Reproduce in SciQLop" only when the plot has no
        reproducer of its own, which covers it.
        """
        return {}

    def python_notebook_part(self, ctxs: list):
        """A ``SciQLop.core.snippets.NotebookPart`` drawing all of ``ctxs`` (this
        provider's curves of one plot) on the matplotlib axes ``ax``, or None
        when this provider has no notebook version of them. SciQLop builds the
        figure around it, for one plot or for the whole panel.
        """
        return None

    def extended_metadata(self, ctx) -> dict:
        """Return rich metadata about the graph's source. Format is
        per-provider; consumers (inspector dialog, tooltip) treat it as
        opaque.
        """
        return {}
