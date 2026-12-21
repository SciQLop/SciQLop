import asyncio
import os
import time
import traceback
from typing import List, Optional
from PySide6.QtGui import QIcon
import threading
import speasy as spz
from speasy.core.inventory.indexes import ParameterIndex, ComponentIndex, CatalogIndex, TimetableIndex, ArgumentListIndex
from speasy.products import SpeasyVariable

from SciQLop.user_api.knobs import KnobSpec, ChoiceKnob, IntKnob, FloatKnob, BoolKnob, StringKnob
from SciQLop.components.theming import register_icon, get_icon
from SciQLop.components import sciqlop_logging
from SciQLop.core.enums import ParameterType, GraphType
from SciQLop.components.plotting.backend.data_provider import DataProvider, DataOrder
from SciQLop.core import products_loading, startup_timing, tracing, TimeRange
from SciQLop.core.plot_hints import PlotHints
from SciQLop.core.source_kinds import SPEASY
from SciQLop.core.istp_hints import istp_metadata_to_hints
from SciQLop.core.speasy_hints import variable_as_istp_meta, jsonable_meta
from SciQLop import __version__ as sciqlop_version
from SciQLopPlots import ProductsModel, ProductsModelNode, ProductsModelNodeType

log = sciqlop_logging.getLogger(__name__)

# Plugins that depend on this one wait for its products under this name (see products_loading).
_PLUGIN_NAME = "speasy_provider"

__here__ = os.path.dirname(__file__)

def _register_icons():
    register_icon("speasy", QIcon(":/icons/logo_speasy.png"))
    register_icon("nasa", QIcon(":/icons/NASA.jpg"))
    register_icon("amda", QIcon(":/icons/amda.png"))
    register_icon("cluster", QIcon(":/icons/Cluster_mission_logo_pillars.jpg"))
    register_icon("archive", QIcon(":/icons/theme/dataSourceRoot.png"))
    register_icon("uiowaephtool", QIcon(f"{__here__}/../../resources/icons/Iowa_Hawkeyes_logo.svg"))


# speasy's ProviderInventory._register_nodes walks the provider inventory tree
# recursively. Deep trees can exhaust the C stack (SIGSEGV), and cyclic
# back-references in the inventory make it recurse forever. Replace it with an
# iterative, cycle-safe traversal before we trigger provider initialisation.
_speasy_register_nodes_patched = False


def _patch_speasy_inventory_registration():
    global _speasy_register_nodes_patched
    if _speasy_register_nodes_patched:
        return
    from speasy.core.inventory import ProviderInventory, SpeasyIndex

    def _register_nodes_iterative(self, node):
        stack = [node]
        visited = set()
        while stack:
            current = stack.pop()
            if not isinstance(current, SpeasyIndex):
                continue
            node_id = id(current)
            if node_id in visited:
                continue
            visited.add(node_id)
            for child in current.__dict__.values():
                self._type_lookup.get(type(child), lambda _: None)(child)
                stack.append(child)

    ProviderInventory._register_nodes = _register_nodes_iterative
    _speasy_register_nodes_patched = True


# Trajectory providers: x/y/z position time series whose per-request options
# (coordinate frame) are top-level `spz.get_data` kwargs rather than AMDA-style
# `product_inputs`. speasy doesn't model those options as ArgumentListIndex,
# so the knobs are synthesized here; the table maps knob name → converter to
# the value speasy expects. 3DView's `sampling` is deliberately not exposed:
# the speasy proxy drops it, so it would silently do nothing.
_TRAJECTORY_PROVIDERS = ("ssc", "UiowaEphTool", "cdpp3dview")
_PROVIDER_KWARGS = {
    "ssc": {"coordinate_system": str},
    "cdpp3dview": {"coordinate_frame": str},
}
_SSC_COORDINATE_KNOB = ChoiceKnob(
    name="coordinate_system", label="Coordinate system", default="gse",
    choices=(("GSE", "gse"), ("GSM", "gsm"), ("SM", "sm"), ("GEO", "geo"), ("GM", "gm"),
             ("GEI_TOD", "gei_tod"), ("GEI_J_2000", "gei_j_2000")),
)
_3DVIEW_FALLBACK_FRAMES = ("J2000", "ECLIPJ2000", "HEE", "HEEQ", "HCI", "GSE", "GSM", "SM", "MAG",
                           "GEO", "MSO", "VSO", "JSO", "KSO")


def _speasy_provider(name: str):
    """The live provider instance, or None when disabled or down.
    Not getattr(spz, name): speasy binds spz.<name> at import, and SciQLop
    inits the providers later, so those stay None."""
    from speasy.core.requests_scheduling.request_dispatch import PROVIDERS
    return PROVIDERS.get(name)


def _3dview_frames() -> list:
    """Live frame list from the 3DView service, falling back to the usual
    frames when the service (or the provider) is unavailable."""
    provider = _speasy_provider("cdpp3dview")
    try:
        frames = provider.get_frames() if provider is not None else []
    except Exception:
        frames = []
    return list(frames) or list(_3DVIEW_FALLBACK_FRAMES)


def _3dview_frame_knob() -> ChoiceKnob:
    return ChoiceKnob(name="coordinate_frame", label="Coordinate frame", default="J2000",
                      choices=tuple((f, f) for f in _3dview_frames()))


def _provider_knobs(index) -> List[KnobSpec]:
    provider = index.spz_provider()
    if provider == "ssc":
        return [_SSC_COORDINATE_KNOB]
    if provider == "cdpp3dview":
        return [_3dview_frame_knob()]
    return []


def speasy_kwargs(speasy_id: str, knobs: Optional[dict]) -> dict:
    """Split knob values into `spz.get_data` kwargs: provider options go
    top-level (converted), everything else is an AMDA template parameter
    under `product_inputs`."""
    converters = _PROVIDER_KWARGS.get(str(speasy_id).split("/", 1)[0], {})
    values = dict(knobs or {})
    kwargs = {k: conv(values.pop(k)) for k, conv in converters.items() if k in values}
    if values:
        kwargs["product_inputs"] = values
    return kwargs


def _find_argument_list(index) -> Optional[ArgumentListIndex]:
    if isinstance(index, ArgumentListIndex):
        return index
    for child in getattr(index, "__dict__", {}).values():
        if isinstance(child, ArgumentListIndex):
            return child
    return None


def _argument_to_knob(arg) -> Optional[KnobSpec]:
    key = getattr(arg, "key", None) or getattr(arg, "name", None) \
        or getattr(arg, "spz_name", lambda: "")()
    if not key:
        return None
    label = getattr(arg, "name", "") or key
    arg_type = (getattr(arg, "type", "") or "").lower()
    default = getattr(arg, "default", None)

    if arg_type in ("list", "generated-list"):
        raw_choices = getattr(arg, "choices", []) or []
        choices = []
        for c in raw_choices:
            if isinstance(c, tuple) and len(c) == 2:
                choices.append((str(c[0]), c[1]))
            else:
                choices.append((str(c), c))
        return ChoiceKnob(name=key, label=label, default=default,
                          choices=tuple(choices))

    if arg_type == "bool":
        return BoolKnob(name=key, label=label,
                        default=bool(default) if default is not None else False)
    if arg_type in ("int", "integer"):
        return IntKnob(name=key, label=label,
                       default=int(default) if default is not None else 0)
    if arg_type in ("float", "double"):
        return FloatKnob(name=key, label=label,
                         default=float(default) if default is not None else 0.0)
    if arg_type in ("string", "str", ""):
        return StringKnob(name=key, label=label,
                          default=str(default) if default is not None else "")
    return None


def _current_thread_id():
    return threading.get_native_id()


class ThreadStorage:
    """Drop-in replacement for threading.local() that survives thread death.

    Works around https://github.com/grantjenks/python-diskcache/issues/295:
    diskcache stores per-thread SQLite connections on `_cache._data._local`,
    and recycled pool threads (same native id, fresh threading.local state)
    cause connection thrash and SQLite lock races. Keying off
    threading.get_native_id() in a process-global dict lets the connection
    persist across thread death and be reused.

    diskcache only sets `pid` and `con` here — that's all the surface needed.
    """

    def __init__(self):
        object.__setattr__(self, "_storage", {})

    def __getattr__(self, item):
        return self._storage.get(_current_thread_id(), {}).get(item)

    def __setattr__(self, key, value):
        self._storage.setdefault(_current_thread_id(), {})[key] = value

    def __delattr__(self, key):
        self._storage.get(_current_thread_id(), {}).pop(key, None)


def get_components(param: ParameterIndex) -> Optional[List[str]]:
    import ast
    if param.spz_provider() == 'amda':
        components = list(
            map(lambda p: p.spz_name(), filter(lambda n: type(n) is ComponentIndex, param.__dict__.values())))
        if len(components) > 0:
            return components
        elif hasattr(param, 'display_type') and param.display_type.lower() == 'timeseries':
            return [param.spz_name()]
    if hasattr(param, 'LABL_PTR_1'):
        if type(param.LABL_PTR_1) is str:
            try:
                return ast.literal_eval(param.LABL_PTR_1)
            except (ValueError, SyntaxError):
                return param.LABL_PTR_1.split(',')
        elif type(param.LABL_PTR_1) is list:
            return param.LABL_PTR_1
    if hasattr(param, 'LABLAXIS') and type(param.LABLAXIS) is str:
        if param.LABLAXIS.startswith('['):
            return param.LABLAXIS.split(',')
        return [param.LABLAXIS]
    if param.spz_provider() in _TRAJECTORY_PROVIDERS:
        return ['x', 'y', 'z']
    return [param.spz_name()]


def count_components(param: ParameterIndex, labels: Optional[List[str]]):
    if labels is not None:
        return len(labels)
    if hasattr(param, "size"):
        return int(param.size)
    if hasattr(param, 'array_dimension') and param.array_dimension != "":
        return int(param.array_dimension.split(':')[-1])
    return 0


def data_serie_type(param: ParameterIndex, components: Optional[List[str]] = None):
    """``components``: get_components(param), when the caller already has them."""
    if hasattr(param, "display_type"):
        display_type = param.display_type
    elif hasattr(param, "DISPLAY_TYPE"):
        display_type = param.DISPLAY_TYPE
    elif param.spz_provider() in _TRAJECTORY_PROVIDERS:
        display_type = 'timeseries'
    else:
        display_type = None
    components_cnt = count_components(param, components if components is not None else get_components(param))
    if display_type is not None or components_cnt != 0:
        if (display_type or '').lower().strip().startswith('spectrogram'):
            return ParameterType.Spectrogram
        else:
            if components_cnt == 0 or components_cnt == 1:
                return ParameterType.Scalar
            if components_cnt == 3:
                return ParameterType.Vector
            return ParameterType.Multicomponents
    if 'amda' in param.spz_provider().lower():
        return ParameterType.Multicomponents  # should be a safe backup
    return ParameterType.NotAParameter


def get_node_meta(node):
    meta = {}
    for name, child in node.__dict__.items():
        if name.startswith("_"):
            continue
        if isinstance(child, (str, int, float)):
            meta[name] = child
        elif isinstance(child, (list, tuple)) and all(
            isinstance(v, (str, int, float)) for v in child
        ):
            meta[name] = list(child)
    return meta


def make_product(name, node: ParameterIndex, provider, instrument_description: str = ""):
    components = get_components(node)
    p_type = data_serie_type(node, components)
    meta = get_node_meta(node)
    meta["uid"] = node.spz_uid()
    meta["components"] = components
    meta["provider"] = node.spz_provider()
    meta["speasy_id"] = f"{node.spz_provider()}/{node.spz_uid()}"
    meta["stable_id"] = meta["speasy_id"]
    if instrument_description:
        meta["instrument_description"] = instrument_description
    return ProductsModelNode(name, provider, meta, ProductsModelNodeType.PARAMETER, p_type)


def explore_nodes(inventory_node, product_node: ProductsModelNode, provider, instrument_description: str = ""):
    """instrument_description accumulates every ancestor folder's own
    "description" (mission/spacecraft/instrument/dataset) down to each leaf.
    CDAWeb leaf metadata (CATDESC/FIELDNAM) only ever spells out an
    instrument's full name inconsistently -- e.g. MMS's Search Coil
    Magnetometer leaves say only "SCM" -- while speasy's own inventory
    already carries the spelled-out name on the ancestor SCM folder node,
    previously used only for that folder's own tooltip and otherwise
    discarded. Folding it into the leaf's metadata makes it searchable."""
    for _ in _explore_steps(inventory_node, product_node, provider, instrument_description):
        pass


# Read by scenes.frames for frame rotations (as "cdpp3dview/Transforms/<frame>"): 3x3 matrices, nothing to plot.
_NOT_PRODUCTS = ("cdpp3dview/Transforms/",)


def _not_a_product(index) -> bool:
    return f"{index.spz_provider()}/{index.spz_uid()}".startswith(_NOT_PRODUCTS)


def _explore_steps(inventory_node, product_node: ProductsModelNode, provider, instrument_description: str = ""):
    """explore_nodes, pausing after each product and folder: see _in_slices."""
    for name, child in inventory_node.__dict__.items():
        if name and child:
            if hasattr(child, "name") and child.name != "AMDA":
                name = child.name
            if isinstance(child, (CatalogIndex, TimetableIndex)):
                continue
            elif isinstance(child, ParameterIndex):
                if _not_a_product(child):
                    continue
                product_node.add_child(make_product(
                    name, child, provider=provider,
                    instrument_description=instrument_description))
                yield
            elif hasattr(child, "__dict__"):
                desc = getattr(child, "desc", None) or getattr(child, "description", None)
                meta = {"description": desc} if desc else {}
                cur_prod = ProductsModelNode(name, meta)
                child_instrument_description = (
                    f"{instrument_description} {desc}".strip() if desc else instrument_description)
                yield from _explore_steps(child, cur_prod, provider, child_instrument_description)
                if cur_prod.children_count() > 0:
                    product_node.add_child(cur_prod)
                yield


def _resolve_iso_range(graph) -> tuple:
    """Return (start_iso, stop_iso) for the snippet. Reads the live time-
    axis range from the graph's parent plot when available, falling back
    to "now − 1d → now" UTC.
    """
    from datetime import datetime, timedelta, timezone
    rng = None
    if graph is not None:
        try:
            from SciQLop.core.graph_context import graph_time_range
            rng = graph_time_range(graph)
        except Exception:
            rng = None
    if rng is not None:
        t0, t1 = rng
        start = datetime.fromtimestamp(t0, tz=timezone.utc).replace(microsecond=0).isoformat()
        stop = datetime.fromtimestamp(t1, tz=timezone.utc).replace(microsecond=0).isoformat()
        return start, stop
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return (now - timedelta(days=1)).isoformat(), now.isoformat()


def _speasy_sciqlop_snippet(ctx, graph=None) -> str:
    """Snippet that recreates the panel + plot inside SciQLop using the
    live panel time range when available."""
    from SciQLop.core.snippets import render_snippet, format_product_path
    start_iso, stop_iso = _resolve_iso_range(graph)
    product_path = format_product_path(ctx.product_path) or ctx.speasy_id
    return render_snippet(
        "sciqlop_reproducer.j2",
        start_iso=start_iso,
        stop_iso=stop_iso,
        product_path=product_path,
        knobs=repr(ctx.knobs) if ctx.knobs else None,
    )


def _get_data_call(ctx) -> str:
    """A reduced curve (a distribution drawn as a spectrogram) is reduced as SciQLop does, by speasy's template code."""
    kwargs = speasy_kwargs(ctx.speasy_id, ctx.knobs)
    extra = "".join(f", {k}={v!r}" for k, v in kwargs.items())
    from SciQLop.core.snippets import py_str
    call = f'spz.get_data({py_str(ctx.speasy_id)}, start, stop{extra})'
    if not ctx.reduce:
        return call
    from SciQLop.components.plotting.backend.data_provider import split_energy_flux
    speasy_ops, flux = split_energy_flux(ctx.reduce)
    call = f"apply_operations({call}, {speasy_ops!r})" if speasy_ops else call
    return f"energy_flux({call}, {flux.get('species')!r})" if flux else call


_APPLY_OPERATIONS_IMPORT = "from speasy.plotting.sciqlop_template import apply_operations"
_ENERGY_FLUX_IMPORT = "from SciQLop.components.plotting.backend.energy_flux import energy_flux"


def _reduce_imports(ctxs) -> list[str]:
    ops = [op.get("op") for ctx in ctxs for op in (ctx.reduce or [])]
    return ([_APPLY_OPERATIONS_IMPORT] if any(op != "energy_flux" for op in ops) else []) + (
        [_ENERGY_FLUX_IMPORT] if "energy_flux" in ops else [])


def _speasy_notebook_part(ctxs):
    """speasy.get_data for each ctx, all drawn on the axes ``ax``."""
    from SciQLop.core.snippets import NotebookPart
    imports = ["import speasy as spz"] + _reduce_imports(ctxs)
    if len(ctxs) == 1:
        lines = [f"v = {_get_data_call(ctxs[0])}", "v.plot(ax=ax)"]
    else:
        lines = ["variables = [", *(f"    {_get_data_call(ctx)}," for ctx in ctxs), "]",
                 "for v in variables:", "    v.plot(ax=ax)"]
    return NotebookPart(imports=imports, lines=lines)


def _speasy_matplotlib_snippet(ctxs, graph=None) -> str:
    """Standalone notebook snippet: speasy.get_data for each ctx, all plotted on one matplotlib axes."""
    from SciQLop.core.snippets import render_notebook
    return render_notebook([("", _speasy_notebook_part(ctxs))], *_resolve_iso_range(graph))


def _index_to_dict(index) -> dict:
    """Best-effort flatten of a speasy ParameterIndex into a JSON-friendly dict.

    Walks public attributes; skips callables and underscore-prefixed names.
    Falls back to `{"__repr__": repr(index)}` if attribute access raises.
    """
    out = {}
    try:
        for attr in dir(index):
            if attr.startswith("_"):
                continue
            try:
                value = getattr(index, attr)
            except Exception:
                continue
            if callable(value):
                continue
            if isinstance(value, (str, int, float, bool, list, dict, type(None))):
                out[attr] = value
    except Exception:
        out["__repr__"] = repr(index)
    return out


DATA_ARCHIVE_DESCRIPTIONS = {
    "amda": "AMDA — Automated Multi-Dataset Analysis (CDPP, France)",
    "cda": "CDAWeb — NASA Coordinated Data Analysis Web",
    "csa": "CSA — ESA Cluster Science Archive",
    "ssc": "SSCWeb — NASA Satellite Situation Center (orbits)",
    "archive": "Local archive files",
    "cdpp3dview": "3DView (CDPP) orbits and ephemeris",
    "uiowaephtool": "University of Iowa ephemeris tool",
}


_ARCHIVE_ICONS = {
    "amda": "amda",
    "ssc": "nasa",
    "cdaweb": "nasa",
    "cda": "nasa",
    "csa": "cluster",
    "archive": "archive",
    "uiowaephtool": "uiowaephtool",
}
_SLICE_S = 0.02


async def fill_in_products(providers, start_provider, tree, under: list[str]) -> None:
    """Start each speasy provider in a worker, one after another (speasy starts them under one lock),
    and add each archive to the products tree as soon as its inventory is in *tree*."""
    loop, shown = asyncio.get_running_loop(), set()
    for provider in providers:
        with startup_timing.phase(f"speasy provider {provider} started (in a worker)"):
            await loop.run_in_executor(None, _start, start_provider, provider)
        for name, inventory in _new_archives(tree, shown):
            with startup_timing.phase(f"speasy archive {name} in the products tree (in slices)"):
                node = _archive_root(name)
                await _in_slices(_explore_steps(inventory, node, provider="Speasy"))
                ProductsModel.instance().add_node(under, node)


def fill_in_products_now(providers, start_provider, tree, under: list[str]) -> None:
    """fill_in_products when no event loop runs (the test suite builds its window outside one)."""
    shown = set()
    for provider in providers:
        _start(start_provider, provider)
        for name, inventory in _new_archives(tree, shown):
            node = _archive_root(name)
            explore_nodes(inventory, node, provider="Speasy")
            ProductsModel.instance().add_node(under, node)


def _start(start_provider, provider) -> None:
    try:
        start_provider(provider)
    except Exception:
        log.error(f"speasy provider {provider} did not start: {traceback.format_exc()}")


def _new_archives(tree, shown: set):
    """The archives of *tree* not yet in *shown*, which they join."""
    for name, inventory in list(vars(tree).items()):
        if name not in shown:
            shown.add(name)
            yield name, inventory


def _archive_root(name) -> ProductsModelNode:
    description = DATA_ARCHIVE_DESCRIPTIONS.get(name)
    return ProductsModelNode(name, metadata={"description": description} if description else {},
                             icon=_ARCHIVE_ICONS.get(name))


async def _in_slices(steps) -> None:
    """Give the GUI its turn every _SLICE_S: cdaweb alone is 50 000 products, about 2 s of work."""
    deadline = time.perf_counter() + _SLICE_S
    for _ in steps:
        if time.perf_counter() > deadline:
            await asyncio.sleep(0)
            deadline = time.perf_counter() + _SLICE_S


def _speasy_index(speasy_id):
    if not speasy_id:
        return None
    try:
        provider, uid = speasy_id.split("/", 1)
        provider_fi = getattr(spz.inventories.flat_inventories, provider, None)
        if provider_fi is None:
            return None
        return provider_fi.parameters.get(uid)
    except Exception:
        return None


def speasy_coverage(speasy_id) -> Optional[TimeRange]:
    """Inventory-only (no request). An empty range, as datasets without data
    advertise (1970 → 1970), is unknown coverage rather than "no data ever"."""
    index = _speasy_index(speasy_id)
    if index is None:
        return None
    try:
        dt_range = _speasy_provider(speasy_id.split("/", 1)[0]).parameter_range(index)
        start, stop = dt_range.start_time.timestamp(), dt_range.stop_time.timestamp()
    except Exception:
        return None
    return TimeRange(start, stop) if stop > start else None


def _event_loop_runs() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _speasy_catalog_provider():
    from .speasy_catalog_provider import SpeasyCatalogProvider
    return SpeasyCatalogProvider()


class SpeasyPlugin(DataProvider):
    def __init__(self):
        super(SpeasyPlugin, self).__init__(name="Speasy", data_order=DataOrder.Y_FIRST, cacheable=True,
                                          owns_fetched_variables=True)
        import speasy.core.http as http
        http.USER_AGENT = f"SciQLop/{sciqlop_version}/{http.USER_AGENT}"
        _patch_speasy_inventory_registration()
        self._catalog_provider = None
        self._loading = None
        ProductsModel.instance().add_node([], ProductsModelNode("speasy", icon="speasy"))
        if _event_loop_runs():
            self._loading = asyncio.ensure_future(self._load_products())  # asyncio keeps tasks weakly
            products_loading.start(_PLUGIN_NAME)
        else:
            fill_in_products_now(*self._speasy_providers(), under=["speasy"])
            self._catalog_provider = _speasy_catalog_provider()

    def close(self):
        """Quitting while speasy still starts its providers."""
        if self._loading is not None:
            self._loading.cancel()

    async def _load_products(self):
        """After the window shows: a server that is slow or down (5 tries of 5 s each) held it back."""
        try:
            await fill_in_products(*self._speasy_providers(), under=["speasy"])
            self._catalog_provider = _speasy_catalog_provider()
        finally:
            products_loading.finish(_PLUGIN_NAME)
            startup_timing.mark("speasy products loaded")

    @staticmethod
    def _speasy_providers():
        from speasy.core.requests_scheduling.request_dispatch import init_provider, registered_providers
        return list(registered_providers()), init_provider, spz.inventories.tree

    def _resolve_index(self, product):
        if hasattr(product, "metadata"):
            speasy_id = product.metadata("speasy_id")
        else:
            speasy_id = product
        return _speasy_index(speasy_id)

    def coverage(self, node) -> Optional[TimeRange]:
        return speasy_coverage(node.metadata("speasy_id"))

    def get_knobs(self, product) -> list:
        index = self._resolve_index(product)
        if index is None:
            return []
        out = _provider_knobs(index)
        args_node = _find_argument_list(index)
        if args_node is not None:
            for arg in args_node:
                spec = _argument_to_knob(arg)
                if spec is not None:
                    out.append(spec)
        return out

    def get_data(self, product, start, stop, knobs=None):
        # Fetch errors propagate: DataProvider._get_data logs the backtrace
        # and the graph records them as last_error; returning None here would
        # make a failure look like "no data in range".
        speasy_id = product.metadata("speasy_id") if hasattr(product, "metadata") else product
        kwargs = speasy_kwargs(speasy_id, knobs)
        with tracing.zone("speasy.get_data", cat="speasy",
                          speasy_id=str(speasy_id),
                          start=float(start), stop=float(stop),
                          n_seconds=float(stop) - float(start)):
            v: SpeasyVariable = spz.get_data(speasy_id, start, stop, **kwargs)
        n_points = int(len(v)) if v is not None else 0
        n_bytes = int(v.values.nbytes) if v is not None else 0
        tracing.counter("speasy.points", n_points, cat="speasy")
        tracing.counter("speasy.bytes", n_bytes, cat="speasy")
        if not v:
            return None
        with tracing.zone("speasy.fill_nan", cat="speasy",
                          speasy_id=str(speasy_id),
                          n_points=n_points, n_bytes=n_bytes):
            return v.replace_fillval_by_nan(inplace=True, convert_to_float=True)

    def labels(self, node: ProductsModelNode) -> List[str]:
        return node.metadata("components")

    def graph_type(self, node: ProductsModelNode) -> GraphType:
        param_type: ParameterType = node.parameter_type()
        if param_type == ParameterType.Scalar:
            return GraphType.SingleLine
        if param_type == ParameterType.Vector:
            return GraphType.MultiLines
        if param_type == ParameterType.Spectrogram:
            return GraphType.ColorMap
        return GraphType.Unknown

    def plot_hints(self, node: ProductsModelNode) -> PlotHints:
        try:
            return istp_metadata_to_hints(node.metadata())
        except Exception:
            log.debug("plot_hints failed for %s", node, exc_info=True)
            return PlotHints()

    def plot_hints_from_variable(self, node: ProductsModelNode, variable: SpeasyVariable) -> PlotHints:
        try:
            meta = variable_as_istp_meta(variable)
            if self.graph_type(node) == GraphType.ColorMap:
                meta.setdefault("DISPLAY_TYPE", "spectrogram")
            return istp_metadata_to_hints(meta)
        except Exception:
            log.debug("plot_hints_from_variable failed for %s", node, exc_info=True)
            return PlotHints()

    def data_meta_from_variable(self, node: ProductsModelNode,
                                variable: SpeasyVariable) -> dict:
        try:
            return jsonable_meta(variable_as_istp_meta(variable))
        except Exception:
            log.debug("data_meta_from_variable failed for %s", node, exc_info=True)
            return {}

    def python_snippets(self, ctx, graph=None) -> dict:
        if ctx.kind != SPEASY or not ctx.speasy_id:
            return {}
        return {
            "Reproduce in SciQLop": _speasy_sciqlop_snippet(ctx, graph),
            "Notebook (matplotlib)": _speasy_matplotlib_snippet([ctx], graph),
        }

    def python_notebook_part(self, ctxs):
        own = [ctx for ctx in ctxs if ctx.kind == SPEASY and ctx.speasy_id]
        return _speasy_notebook_part(own) if own else None

    def extended_metadata(self, ctx) -> dict:
        if ctx.kind != SPEASY or not ctx.speasy_id:
            return {}
        index = self._resolve_index(ctx.speasy_id)
        if index is None and not ctx.data_meta:
            return {}
        payload = {"speasy_id": ctx.speasy_id}
        if index is not None:
            payload["inventory"] = _index_to_dict(index)
            payload["parameter_type"] = (str(getattr(index, "parameter_type", ""))
                                          or None)
        if ctx.data_meta:
            payload["data"] = ctx.data_meta
        return payload


def load(*args):
    from speasy.core.cache import _cache
    _cache._data._local = ThreadStorage()
    _register_icons()
    plugin = SpeasyPlugin()
    _register_plot_backend()
    return plugin


def _register_plot_backend():
    try:
        import speasy.plotting as splt
        from SciQLop.user_api.plot._speasy_backend import SciQLopBackend
        from SciQLop.components.settings.backend.plot_backend_settings import PlotBackendSettings

        splt.__backends__["sciqlop"] = SciQLopBackend
        if PlotBackendSettings().default_speasy_backend == "sciqlop":
            splt.__backends__[None] = SciQLopBackend
    except Exception as e:
        from SciQLop.components.sciqlop_logging import getLogger
        getLogger(__name__).debug(f"Could not register SciQLop plot backend: {e}")
