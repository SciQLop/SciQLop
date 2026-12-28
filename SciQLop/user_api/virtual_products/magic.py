# SciQLop/user_api/virtual_products/magic.py
"""%%vp cell magic — define and register virtual products from notebook cells."""
import ast
import dataclasses
import inspect
import time as _time
from datetime import datetime, timezone
from typing import Optional

import numpy as np
from IPython.core.error import UsageError
from IPython.core.magic import needs_local_scope

from SciQLop.user_api.virtual_products.registry import (
    MutableCallback, VPRegistry, RegistryEntry,
    _registry, _invoke_on_main_thread, _infer_multicomponent_labels,
    register_virtual_product as _register_virtual_product,
)

# Re-export for backward compatibility (tests import these from magic.py)
__all__ = [
    'vp_magic', '_vp_magic_impl', '_registry',
    'MutableCallback', 'VPRegistry', '_extract_function',
    '_infer_type_from_data', '_infer_multicomponent_labels',
    '_find_existing_debug_dock',
]


def _find_existing_debug_dock(mw):
    """Re-export from debug module."""
    from SciQLop.user_api.virtual_products.debug import _find_existing_debug_dock as _impl
    return _impl(mw)


def _find_knob_state(panel):
    if panel is None:
        return None
    for plot in panel.plots():
        for graph in plot.plottables():
            state = getattr(graph, "_knob_state", None)
            if state is not None:
                return state
    return None


class _NoDependencyData(Exception):
    """Internal signal: a Depends() target resolved to no data (not an error —
    mirrors EasyProvider's "no data yet" case). Carries the formatted spec
    identity so the --debug path can name it without re-importing
    describe_target."""

    def __init__(self, spec, description):
        super().__init__(f"dependency '{spec.name}' ({description}) resolved to no data")


def _resolve_vp_dependencies(func, start, stop):
    """Resolve Depends()-declared parameters into kwargs, same as
    ``EasyProvider._resolve_dependencies`` does at real fetch time — the
    smoke-test call below must match that or a dependency-using callback
    fails with a missing-argument TypeError. Raises ``_NoDependencyData`` if
    any dependency resolves to no data, mirroring EasyProvider's "no data
    yet" signal instead of running the callback on a garbage input."""
    from SciQLop.components.plotting.backend.dependencies import (
        extract_dependencies_from_callback, resolve_dependency, describe_target,
    )
    kwargs = {}
    for spec in extract_dependencies_from_callback(func):
        try:
            data = resolve_dependency(spec, start, stop)
        except Exception as e:
            raise RuntimeError(
                f"{func.__name__}: failed to resolve dependency '{spec.name}' "
                f"({describe_target(spec.target)}): {e}") from e
        if data is None:
            raise _NoDependencyData(spec, describe_target(spec.target))
        kwargs[spec.name] = data
    return kwargs


def _persisted_knob_values(entry):
    panel = getattr(entry, "panel", None) if entry is not None else None
    if panel is None:
        return {}
    try:
        from SciQLop.user_api.virtual_products.debug import _snapshot_knob_values
        return _snapshot_knob_values(panel)
    except Exception:
        return {}


def _parse_args(line: str):
    import argparse
    import shlex
    parser = argparse.ArgumentParser(prog="%%vp", add_help=False)
    parser.add_argument("--path", type=str, default=None)
    parser.add_argument("--debug", action="store_true", default=False)
    parser.add_argument("--start", type=str, default=None)
    parser.add_argument("--stop", type=str, default=None)
    parser.add_argument("--cachable", action="store_true", default=False)
    return parser.parse_args(shlex.split(line))


def _extract_function(cell: str, user_ns: dict) -> callable:
    """Run the cell and return the VP function.

    Rules:
    - Top-level ``def _foo(...)`` are treated as private helpers and skipped.
    - Exactly one public top-level ``def`` is expected; zero or more than one
      raises ``UsageError`` with guidance (prefix helpers with ``_``).
    """
    exec(cell, user_ns)
    tree = ast.parse(cell)
    public, private = [], []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            (private if node.name.startswith("_") else public).append(node.name)
    if not public:
        if private:
            raise UsageError(
                "%%vp: no public function defined in cell — all top-level "
                f"defs start with '_' ({', '.join(private)}). Rename the "
                "virtual-product callback without the leading underscore."
            )
        raise UsageError("%%vp: no function definition found in cell")
    if len(public) > 1:
        raise UsageError(
            "%%vp: cell defines multiple public functions "
            f"({', '.join(public)}). Keep one VP callback per cell and "
            "rename helpers with a leading underscore (e.g. `def _helper(...)`)."
        )
    return user_ns[public[0]]


def _resolve_time_range(args, func):
    """Resolve debug/inference time range from flags, defaults, view, or fallback."""
    from SciQLop.user_api.magics.completions import _parse_time as _parse_time_arg

    if args.start is not None and args.stop is not None:
        return _parse_time_arg(args.start), _parse_time_arg(args.stop)

    sig = inspect.signature(func)
    params = list(sig.parameters.values())
    if len(params) >= 2 and params[0].default != inspect.Parameter.empty and params[1].default != inspect.Parameter.empty:
        start, stop = params[0].default, params[1].default
        if isinstance(start, datetime):
            return start.timestamp(), stop.timestamp()
        if isinstance(start, np.datetime64):
            return start.astype("datetime64[ns]").astype(np.int64) / 1e9, stop.astype("datetime64[ns]").astype(np.int64) / 1e9
        return float(start), float(stop)

    try:
        def _get_panel_time_range():
            from SciQLop.user_api.gui import get_main_window
            mw = get_main_window()
            panels = mw.plot_panels()
            if panels:
                panel = mw.plot_panel(panels[0])
                if panel is not None:
                    tr = panel.time_range
                    return tr.start(), tr.stop()
            return None
        result = _invoke_on_main_thread(_get_panel_time_range)
        if result is not None:
            return result
    except Exception:
        pass

    now = datetime.now(tz=timezone.utc).timestamp()
    return now - 86400, now


def _get_log():
    from SciQLop.components import sciqlop_logging
    return sciqlop_logging.getLogger(__name__)


def _infer_type_from_data(data):
    """Infer product type from callback return value shape."""
    from SciQLop.user_api.virtual_products.types import VPTypeInfo, Colored
    if isinstance(data, Colored):
        return dataclasses.replace(_infer_type_from_data(data.data), colored=True)
    if isinstance(data, (tuple, list)) and len(data) >= 2:
        y = data[1]
        if isinstance(y, np.ndarray):
            if y.ndim == 1:
                return VPTypeInfo(product_type="scalar", labels=None)
            elif y.ndim == 2:
                if y.shape[1] == 3:
                    return VPTypeInfo(product_type="vector", labels=None)
                else:
                    return VPTypeInfo(product_type="multicomponent", labels=None)
    return VPTypeInfo(product_type="scalar", labels=None)


def _inject_type_names(user_ns: dict):
    """Make VP type names available in the user namespace for annotations."""
    from SciQLop.user_api.virtual_products.types import Scalar, Vector, MultiComponent, Spectrogram, Colored
    user_ns.setdefault("Scalar", Scalar)
    user_ns.setdefault("Vector", Vector)
    user_ns.setdefault("MultiComponent", MultiComponent)
    user_ns.setdefault("Spectrogram", Spectrogram)
    user_ns.setdefault("Colored", Colored)


def _is_contributed(path: str) -> bool:
    """False after remove_virtual_product: the cell's re-run must register the product again."""
    from SciQLop.components.plotting.backend.easy_provider import VIRTUAL_PRODUCTS
    from SciQLop.core.snippets import split_product_path
    return "//".join(split_product_path(path)) in VIRTUAL_PRODUCTS


@needs_local_scope
def vp_magic(line: str, cell: str, local_ns=None):
    """%%vp cell magic — define a virtual product from a function in the cell."""
    from SciQLop.user_api.virtual_products.types import extract_vp_type_info, VPTypeInfo

    user_ns = local_ns if local_ns is not None else {}
    _inject_type_names(user_ns)

    args = _parse_args(line)
    func = _extract_function(cell, user_ns)
    func_name = func.__name__
    # Keyed by product path, not function name: notebooks sharing one kernel
    # may reuse a function name for different products.
    vp_key = args.path or func_name

    try:
        return_ann = inspect.get_annotations(inspect.unwrap(func), eval_str=True).get("return")
        type_info = extract_vp_type_info(return_ann)
    except Exception:
        type_info = None

    # Evaluate callback when type must be inferred or debug is requested
    cached_data = None
    eval_error = None
    eval_elapsed = 0.0
    deps = {}
    needs_eval = type_info is None or args.debug

    if needs_eval:
        from SciQLop.components.plotting.backend.easy_provider import range_as_annotated
        start, stop = _resolve_time_range(args, func)
        preserved = _persisted_knob_values(_registry.get(vp_key))
        from SciQLop.user_api.virtual_products.registry import _resolve_range_defaults
        preserved = _resolve_range_defaults(func, start, stop, preserved)
        t0 = _time.monotonic()
        try:
            try:
                deps = _resolve_vp_dependencies(func, start, stop)
                typed_range = range_as_annotated(func, start, stop)
                try:
                    cached_data = func(*typed_range, **preserved, **deps)
                except TypeError:
                    cached_data = func(*typed_range, **deps)
            except _NoDependencyData as no_data:
                if not args.debug:
                    cached_data = None
                else:
                    raise RuntimeError(f"{func_name}: {no_data}") from None
        except Exception as e:
            eval_error = e
            cached_data = None
            if not args.debug:
                _get_log().error(f"Cannot evaluate {func_name}: {e}", exc_info=True)
                raise UsageError(
                    f"%%vp: cannot evaluate `{func_name}` over "
                    f"[{start}, {stop}]: {type(e).__name__}: {e}. "
                    "Add `--debug` to see the full traceback and intermediate "
                    "data, or add a return annotation (e.g. `-> Scalar`, "
                    "`-> Vector[\"Bx\", \"By\", \"Bz\"]`) to skip the test call."
                ) from e
        eval_elapsed = _time.monotonic() - t0

    # Infer type from data if annotation was missing
    if eval_error is None and type_info is None:
        type_info = _infer_type_from_data(cached_data)
        _get_log().info(f"Inferred type: {type_info.product_type} — add return annotation to make explicit")

    # Fallback type for debug panel when eval failed
    if type_info is None:
        type_info = VPTypeInfo(product_type="scalar", labels=None)

    # Register (or hot-reload) the virtual product
    is_new = vp_key not in _registry._entries or not _is_contributed(vp_key)
    entry = _registry.register(vp_key, func, type_info.product_type, type_info.labels,
                               colored=type_info.colored)

    if is_new or entry.signature_changed:
        _register_virtual_product(func_name, entry.wrapper, type_info.product_type,
                                  type_info.labels, args.path, cached_data=cached_data,
                                  cachable=args.cachable, colored=type_info.colored)
    else:
        from SciQLop.components.plotting.backend.data_provider import providers
        provider = next((p for p in list(providers.values())
                         if getattr(p, "_callback", None) is entry.wrapper), None)
        if provider is not None:
            if hasattr(provider, "_read_signature"):
                provider._read_signature()
            from SciQLop.components.plotting.ui.time_sync_panel import refetch_graphs_for_vp
            refetch_graphs_for_vp("/".join(provider.path))

    if args.debug:
        from SciQLop.user_api.virtual_products.debug import handle_debug
        if not needs_eval:
            start, stop = _resolve_time_range(args, func)
        handle_debug(args, func, func_name, entry, type_info,
                     start, stop,
                     cached_data=cached_data, eval_error=eval_error,
                     eval_elapsed=eval_elapsed, inputs=deps)

        try:
            from SciQLop.user_api.virtual_products.ipywidgets_binding import (
                display_widgets_for_state,
            )
            from SciQLop.user_api.knobs import extract_specs_from_callback
            from IPython.display import display

            state = _find_knob_state(entry.panel)
            specs = state.specs if state is not None else extract_specs_from_callback(func)
            if not specs:
                _get_log().info(
                    "no tunable parameters on %s — give a kwarg a default "
                    "(e.g. gain=1.0) to get a widget", func_name)
            else:
                if state is None:
                    from SciQLop.components.plotting.backend.graph_knobs import GraphKnobState
                    state = GraphKnobState(specs)
                box = display_widgets_for_state(state)
                if box is None:
                    _get_log().info(
                        "ipywidgets not available; `pip install ipywidgets` "
                        "to get interactive knobs in --debug mode")
                else:
                    display(box)
        except Exception:
            _get_log().warning("ipywidgets binding failed", exc_info=True)

    return func, args, type_info


def _vp_magic_impl(line: str, cell: str, local_ns=None, **kwargs):
    """Backward-compatible entry point used by integration tests."""
    return vp_magic(line, cell, local_ns=local_ns)
