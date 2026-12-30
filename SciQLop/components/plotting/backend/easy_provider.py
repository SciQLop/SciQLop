import re
import functools
import inspect
import warnings
import time

import numpy as np
from enum import Enum
from typing import Callable, List, Optional, Union, Tuple
from datetime import datetime, timezone
from speasy.products import SpeasyVariable, DataContainer, VariableTimeAxis, VariableAxis
from PySide6.QtGui import QIcon
from SciQLop.core.unique_names import make_simple_incr_name
from SciQLop.core.models import add_product_node, remove_product_node, ProductsModelNodeType
from SciQLop.core.extensions import ExtensionPoint, contribute_taking_over, declare
from SciQLop.user_api.threading import on_main_thread
from SciQLop.core.enums import ParameterType
from SciQLop.core.product_kinds import PRODUCT_KIND_KEY, PRODUCT_KINDS, kind_id_for
from SciQLop.components.plotting.backend.data_provider import (
    DATA_PROVIDERS, DataProvider, DataOrder, DataProviderReturnType,
)
from SciQLop.components.plotting.backend.color_axis import ColorAxis
from SciQLop.components.plotting.backend.remote.reduction import ensure_overlaps_request, epoch_seconds
from SciQLop.user_api.data_types import Colored
from SciQLop.components.plotting.backend.dependencies import (
    depends_marker, describe_target, extract_dependencies_from_callback, resolve_dependency,
)
from SciQLop.core import tracing
from SciQLop.core.istp_hints import istp_metadata_to_hints
from SciQLop.core.plot_hints import PlotHints
from SciQLop.core.source_kinds import VP
from SciQLop.core.speasy_hints import variable_as_istp_meta
from SciQLop.components.theming import register_icon
from SciQLop.components import sciqlop_logging
from inspect import signature

log = sciqlop_logging.getLogger(__name__)

register_icon("Python-logo-notext", QIcon(":/icons/Python-logo-notext.png"))

VirtualProductCallback = Callable[
    [Union[float, datetime, np.datetime64], Union[float, datetime, np.datetime64]], DataProviderReturnType]


def ensure_dt64(x_data):
    if isinstance(x_data, np.ndarray):
        if np.issubdtype(x_data.dtype, np.datetime64):
            return x_data.astype("datetime64[ns]", copy=False)
        if x_data.dtype == np.float64:
            return (x_data * 1e9).astype("datetime64[ns]")
    raise ValueError(
        "can't handle x axis: expected a datetime64 or float64 (epoch seconds) "
        f"numpy array, got {getattr(x_data, 'dtype', type(x_data))}")


class ArgumentsType(Enum):
    Float = 0
    Datetime = 1
    Datetime64 = 2
    Unknown = 3


def _positional_args_types(callback: VirtualProductCallback) -> List[type]:
    try:
        sig = signature(callback, eval_str=True)
    except NameError:
        sig = signature(callback)
    return [
        v.annotation for v in sig.parameters.values()
        if v.default == v.empty and depends_marker(v.annotation) is None
    ]


def _arguments_type(callback: VirtualProductCallback) -> ArgumentsType:
    pos_arg_types = _positional_args_types(callback)
    all_are = lambda types, expected: all(t is expected for t in types)
    if len(pos_arg_types) >= 2:
        if all_are(pos_arg_types[:2], float):
            return ArgumentsType.Float
        if all_are(pos_arg_types[:2], datetime):
            return ArgumentsType.Datetime
        if all_are(pos_arg_types[:2], np.datetime64):
            return ArgumentsType.Datetime64
    return ArgumentsType.Unknown


def _name_callable(callback: VirtualProductCallback) -> str:
    # simple function
    if hasattr(callback, "__name__"):
        return callback.__name__
    # callable object
    elif hasattr(callback, "__class__") and hasattr(callback.__class__, "__name__"):
        return callback.__class__.__name__
    # lambda function
    elif hasattr(callback, "__code__") and hasattr(callback.__code__, "co_name"):
        return f"{callback.__code__.co_name} from {callback.__module__} at {callback.__code__.co_firstlineno}"
    # unknown
    return f"unknown callable {callback}"


def _returns_speasy_variable(callback: VirtualProductCallback):
    return inspect.get_annotations(inspect.unwrap(callback)).get("return") == SpeasyVariable


def _unsupported_return(res, expected: str) -> TypeError:
    return TypeError(f"returned a {type(res).__name__}; expected {expected}, a SpeasyVariable or None")


def _to_datetime(start: float, stop: float) -> Tuple[datetime, datetime]:
    return datetime.fromtimestamp(start, tz=timezone.utc), datetime.fromtimestamp(stop, tz=timezone.utc)


def _to_datetime64(start: float, stop: float) -> Tuple[np.datetime64, np.datetime64]:
    return np.datetime64(int(start * 1e9), "ns"), np.datetime64(int(stop * 1e9), "ns")


_RANGE_CONVERTERS = {ArgumentsType.Datetime: _to_datetime, ArgumentsType.Datetime64: _to_datetime64}


def range_as_annotated(callback: VirtualProductCallback, start: float, stop: float) -> tuple:
    """*start* and *stop* (epoch seconds) in the time type the callback's annotations ask for."""
    convert = _RANGE_CONVERTERS.get(_arguments_type(callback))
    return convert(start, stop) if convert else (start, stop)


def _build_remote_callback(callback: VirtualProductCallback, range_stack: list,
                            knobs_model: Optional[type], knobs_kwarg_name: str) -> Callable:
    """Wrap *callback* for out-of-process execution: apply the same range-type
    conversion and knobs_model shaping that EasyProvider._invoke_callback does
    in-process, so the worker only ever needs to call cb(start, stop, **knobs).

    functools.wraps preserves __module__/__qualname__ so RemoteRegistry's
    plugin_key_for() still groups this product's worker with the rest of its
    plugin instead of with easy_provider itself.
    """
    @functools.wraps(callback)
    def _remote_call(start: float, stop: float, **knobs):
        rng = (start, stop)
        for fn in range_stack:
            rng = fn(rng)
        if knobs_model is not None:
            kwargs = {knobs_kwarg_name: knobs_model(**knobs)}
        else:
            kwargs = dict(knobs)
        return callback(*rng, **kwargs)
    return _remote_call


class EasyProvider(DataProvider):
    def __init__(self, path, callback: VirtualProductCallback, parameter_type: ParameterType, metadata: dict,
                 data_order=DataOrder.Y_FIRST,
                 cacheable=False, debug=False,
                 knobs_model: Optional[type] = None,
                 knobs_kwarg_name: str = "knobs",
                 out_of_process: Union[bool, int] = False,
                 display_name: Optional[str] = None,
                 color_axis: Optional[ColorAxis] = None,
                 columns: Optional[List[str]] = None):
        kind_id = kind_id_for(parameter_type)
        super(EasyProvider, self).__init__(name=make_simple_incr_name(_name_callable(callback)), data_order=data_order,
                                           cacheable=cacheable)
        from SciQLop.core.snippets import split_product_path
        self._path = split_product_path(path)
        normalized_path = "//".join(self._path)
        # The node NAME is the product's identity: `ProductsModel::node(path)`
        # resolves a path by matching it, so it must stay the path leaf. A
        # display name is presentation and is set separately below — swapping
        # the name for it doesn't relabel the product, it moves it, and every
        # path-based plot route (panel.plot, %plot, saved panels) stops
        # finding it.
        product_name = self._path[-1]
        product_path = self._path[:-1]

        # Extract and validate dependencies early, before any side effects
        dependency_specs = extract_dependencies_from_callback(callback)

        # Guard: out_of_process incompatibilities must be checked before add_product_node()
        if out_of_process:
            if debug:
                raise ValueError(
                    f"virtual product '{path}': out_of_process=True is incompatible with "
                    f"debug=True (debug diagnostics require the callback to run in-process)")
            if dependency_specs:
                dep_names = [s.name for s in dependency_specs]
                raise ValueError(
                    f"virtual product '{path}': out_of_process=True does not support "
                    f"Depends() dependencies (found on parameter(s) {dep_names}); "
                    f"resolve dependencies in-process or drop out_of_process")

        metadata = {
            "description": f"Virtual {parameter_type.name} product built from Python function: {self.name}",
            **metadata,
            "stable_id": normalized_path,
            **({PRODUCT_KIND_KEY: kind_id} if kind_id else {}),
            **({"remote": "True"} if out_of_process else {}),
        }
        self._callback = callback
        self._columns = columns
        self._parameter_type = parameter_type
        self._color_axis = color_axis
        self._debug = debug
        self._knobs_model = knobs_model
        self._knobs_kwarg_name = knobs_kwarg_name
        self._read_signature()

        if out_of_process:
            # Guards already checked earlier in __init__, so just register
            from SciQLop.components.plotting.backend.remote.registry import remote_registry
            remote_callback = _build_remote_callback(
                callback, self._range_stack, knobs_model, knobs_kwarg_name)
            arity = PRODUCT_KINDS.get(kind_id).arity
            remote_registry().register(path, remote_callback, arity, colored=color_axis is not None,
                                       parallel=max(1, int(out_of_process)))

        # The node announces the provider, GUI code may call it right away; the contribution comes after the
        # node so withdrawal followers always find one.
        add_product_node(product_path, product_name, self.name, metadata, ProductsModelNodeType.PARAMETER,
                         parameter_type, "", None, display_name=display_name)
        _contribute_virtual_product(self)

    @staticmethod
    def _compute_knob_specs(callback, knobs_model):
        from SciQLop.user_api.knobs import (
            extract_specs_from_callback, extract_specs_from_model,
        )
        if knobs_model is not None:
            return extract_specs_from_model(knobs_model)
        return extract_specs_from_callback(callback)

    def _read_signature(self):
        """What the callback asks for: its knobs, its dependencies and its time type.
        A re-run %%vp cell swaps the callback in place, then calls this again."""
        self._knob_specs = self._compute_knob_specs(self._callback, self._knobs_model)
        self._dependency_specs = extract_dependencies_from_callback(self._callback)
        self._range_stack = self._range_conversions()

    def _range_conversions(self) -> list:
        arguments_type = _arguments_type(self._callback)
        if arguments_type is ArgumentsType.Unknown:
            warnings.warn(f"""Can't determine arguments type for {self.name}, missing type hints, assuming float by default.
Please add type hints to the callback function to avoid this warning:
def {self.name}(start: float, stop: float) -> Optional[SpeasyVariable]:
    ...
            """)
        convert = _RANGE_CONVERTERS.get(arguments_type)
        return [lambda rng: convert(*rng)] if convert else []

    def get_knobs(self, product) -> list:
        return list(self._knob_specs)

    def _apply_range(self, start, stop):
        rng = (start, stop)
        for fn in self._range_stack:
            rng = fn(rng)
        return rng

    def _resolve_dependencies(self, start, stop) -> Optional[dict]:
        """Resolve declared dependencies into callback kwargs.

        Returns the kwargs dict, or ``None`` to signal the VP should yield no
        data: a dependency that resolves to ``None`` raises in debug mode (so the
        author sees it) but is discarded in normal mode (so a missing upstream
        does not crash the plot panel)."""
        out = {}
        for spec in self._dependency_specs:
            try:
                data = resolve_dependency(spec, start, stop)
            except Exception as e:
                raise RuntimeError(
                    f"failed to resolve dependency '{spec.name}' "
                    f"({describe_target(spec.target)}): {e}") from e
            if data is None:
                if self._debug:
                    raise RuntimeError(
                        f"dependency '{spec.name}' "
                        f"({describe_target(spec.target)}) resolved to no data")
                log.debug("%s: discarding result, dependency '%s' (%s) resolved to no data",
                          self.name, spec.name, describe_target(spec.target))
                return None
            out[spec.name] = data
        return out

    def _invoke_callback(self, start, stop, knobs):
        rng = self._apply_range(start, stop)
        if self._knobs_model is not None:
            model = self._knobs_model(**(knobs or {}))
            kwargs = {self._knobs_kwarg_name: model}
        else:
            kwargs = dict(knobs or {})
        n_knobs = len(kwargs)
        deps = self._resolve_dependencies(start, stop)
        if deps is None:
            return None
        kwargs.update(deps)
        with tracing.zone("vp.callback", cat="vp",
                          vp=self.name, n_knobs=n_knobs, n_deps=len(self._dependency_specs),
                          start=float(start), stop=float(stop)):
            if self._debug:
                return self._call_and_validate(start, stop, rng, kwargs)
            return self._callback(*rng, **kwargs)

    def _call_and_validate(self, start, stop, rng, kwargs):
        """Errors raise so they reach the plot's overlay; warnings go to the log.

        The validator gets the float range, not ``rng``: its coverage check
        compares against the returned timestamps, which are floats."""
        from SciQLop.user_api.virtual_products.validation import validate_with_data
        t0 = time.monotonic()
        data = self._callback(*rng, **kwargs)
        result = validate_with_data(data, self._parameter_type.name.lower(), self._columns,
                                    time.monotonic() - t0, start=float(start), stop=float(stop))
        errors = [d.message for d in result.diagnostics if d.level == "error"]
        if errors:
            # No name here: whoever shows this (the plot, %%vp) names the product itself.
            raise ValueError("\n".join(errors))
        for d in result.diagnostics:
            if d.level == "warning":
                log.warning(f"{self.name}: {d.message}")
        return result.data

    def get_data(self, product, start: float, stop: float, knobs=None) -> DataProviderReturnType:
        res = self._checked_colored(self._invoke_callback(start, stop, knobs))
        if res is None:
            return None
        if isinstance(res, Colored):
            return Colored(self._checked_variable(res.data, start, stop), res.color)
        return self._checked_variable(res, start, stop)

    def _checked_variable(self, res, start, stop):
        variable = self._to_variable(tuple(res) if isinstance(res, list) else res)
        if isinstance(variable, SpeasyVariable):
            ensure_overlaps_request(epoch_seconds(variable.time), start, stop)
        return variable

    def _to_variable(self, res):
        return res

    def _checked_colored(self, res):
        if res is None or (self._color_axis is not None) == isinstance(res, Colored):
            return res
        if isinstance(res, Colored):
            raise TypeError("returned Colored(...) but was not created with colored=True")
        raise TypeError("was created with colored=True but did not return Colored(data, color=...)")

    def color_axis(self, node) -> Optional[ColorAxis]:
        return self._color_axis

    @property
    def path(self):
        return self._path

    def drawn_as(self) -> tuple:
        """Two products with the same answer can be drawn by the same graph."""
        return self._parameter_type, self._color_axis is not None, len(self._columns or ())

    def labels(self, node) -> List[str]:
        return node.metadata().get("components", "").split(';')

    def python_setup_lines(self) -> list[str]:
        """Lines a snippet needs before plotting this product: the callback's import, or a comment saying
        to re-run the cell that registered it when it cannot be imported by name."""
        cb = self._callback
        mod_name, qualname = getattr(cb, "__module__", None), getattr(cb, "__qualname__", None)
        if cb is None or not (mod_name and qualname):
            return []
        from SciQLop.core.graph_context import _is_importable
        if _is_importable(mod_name, qualname, cb):
            return [f"from {mod_name} import {qualname.split('.')[0]}"]
        from SciQLop.core.snippets import comment_text, format_product_path
        return [f"# Virtual product '{comment_text(format_product_path(self._path))}': callback "
                f"'{comment_text(mod_name)}.{comment_text(qualname)}' "
                "is not importable from its module.",
                "# Re-execute the cell that registered it before running this snippet."]

    def python_snippets(self, ctx, graph=None) -> dict:
        setup_lines = self.python_setup_lines() if ctx.kind == VP else []
        if not setup_lines:
            return {}
        from SciQLop.core.snippets import render_snippet, format_product_path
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
            start_iso = datetime.fromtimestamp(t0, tz=timezone.utc).replace(microsecond=0).isoformat()
            stop_iso = datetime.fromtimestamp(t1, tz=timezone.utc).replace(microsecond=0).isoformat()
        else:
            now = datetime.now(timezone.utc).replace(microsecond=0)
            start_iso, stop_iso = (now - timedelta(days=1)).isoformat(), now.isoformat()

        product_path = format_product_path(ctx.product_path) or format_product_path(self._path)
        importable = not setup_lines[0].startswith("#")
        snippet = render_snippet(
            "vp_reproducer.j2",
            start_iso=start_iso,
            stop_iso=stop_iso,
            setup_lines=setup_lines,
            qualname=self._callback.__qualname__ if importable else None,
            product_path=product_path,
            knobs=repr(ctx.knobs) if ctx.knobs else None,
            knobs_kwarg=self._knobs_kwarg_name,
        )
        return {"Reproduce in SciQLop": snippet}

    def _corrected_if_computed(self, variable, meta: dict) -> dict:
        """Speasy names a calculation's result after its operations, and gives it its first input's metadata: the
        label is then the one this product declares, and the unit is dropped unless every operation keeps it."""
        operations = _operations_in(variable.name or "")
        if not operations:
            return meta
        declared = self._columns[0] if self._columns and len(self._columns) == 1 else self._path[-1]
        if not operations <= _KEEP_THE_UNIT:
            meta.pop("UNITS", None)
        return {**meta, "LABLAXIS": declared}

    def plot_hints_from_variable(self, node, variable) -> PlotHints:
        if not isinstance(variable, SpeasyVariable):
            return PlotHints()
        try:
            meta = self._corrected_if_computed(variable, variable_as_istp_meta(variable))
            if self._parameter_type == ParameterType.Spectrogram:
                meta.setdefault("DISPLAY_TYPE", "spectrogram")
            return istp_metadata_to_hints(meta)
        except Exception:
            log.debug("plot_hints_from_variable failed for %s", self.name, exc_info=True)
            return PlotHints()

    def extended_metadata(self, ctx) -> dict:
        return {
            "vp_path": "/".join(self._path),
            "callback": {
                "module": getattr(self._callback, "__module__", None),
                "qualname": getattr(self._callback, "__qualname__", None),
            },
            "knobs_schema": (
                self._knobs_model.model_json_schema()
                if self._knobs_model is not None else None
            ),
            "knob_specs": [s.model_dump() if hasattr(s, "model_dump") else s
                           for s in self._knob_specs],
            "dependencies": [
                {"name": s.name, "target": describe_target(s.target), "pad": s.pad}
                for s in self._dependency_specs
            ],
        }


_KEEP_THE_UNIT = frozenset({"norm", "add", "subtract", "negative", "absolute", "fabs", "maximum", "minimum", "fmax",
                            "fmin", "mean", "nanmean", "median", "nanmedian", "max", "min", "nanmax", "nanmin", "sum",
                            "nansum", "std", "nanstd", "clip", "abs"})


def _operations_in(name: str) -> set:
    """The numpy functions in a name like "divide(norm(imf), 2)"; none in a plain name, even "Bz(GSE)"."""
    return {f for f in re.findall(r"(\w+)\(", name) if hasattr(np, f) or hasattr(np.linalg, f)}


def _vp_key(provider) -> str:
    return "//".join(provider.path)


VIRTUAL_PRODUCTS = declare(ExtensionPoint(
    "sciqlop.virtual_products", EasyProvider, what="virtual product", key=_vp_key,
    doc="Virtual products by '//'-joined product path."))


@on_main_thread
def _contribute_virtual_product(provider: EasyProvider) -> None:
    contribute_taking_over(VIRTUAL_PRODUCTS, provider, log)


def _withdraw_virtual_product(provider: EasyProvider) -> None:
    """Redeclaring a path keeps the old provider registered (plotted graphs look it up by name);
    only a withdrawal drops it, and only while it is still the one under its name."""
    from SciQLop.components.plotting.backend.remote.registry import remote_registry
    remove_product_node(provider.path)
    if provider.name in DATA_PROVIDERS and DATA_PROVIDERS.get(provider.name) is provider:
        DATA_PROVIDERS.remove(provider.name)
    remote_registry().unregister(provider.path)


def follow_virtual_products() -> None:
    """Withdraw a virtual product's node, provider and remote spec when it leaves sciqlop.virtual_products.

    Main thread only. Marks the signals object it connected, so it is idempotent."""
    if not getattr(VIRTUAL_PRODUCTS.signals, "_withdrawal_follows", False):
        VIRTUAL_PRODUCTS.signals.removed.connect(_withdraw_virtual_product)
        VIRTUAL_PRODUCTS.signals._withdrawal_follows = True


class EasyScalar(EasyProvider):
    def __init__(self, path, get_data_callback: VirtualProductCallback, component_name: str, metadata: dict,
                 data_order: DataOrder = DataOrder.Y_FIRST, cacheable=False, debug=False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 color_axis: Optional[ColorAxis] = None, display_name: Optional[str] = None):
        super().__init__(path=path, callback=get_data_callback, parameter_type=ParameterType.Scalar,
                         metadata={**metadata, "components": component_name},
                         data_order=data_order, cacheable=cacheable, debug=debug,
                         knobs_model=knobs_model, knobs_kwarg_name=knobs_kwarg_name,
                         out_of_process=out_of_process, color_axis=color_axis,
                         display_name=display_name, columns=[component_name])

    def _to_variable(self, res):
        if isinstance(res, SpeasyVariable):
            return res
        elif type(res) is tuple:
            x, y = res
            return SpeasyVariable(axes=[VariableTimeAxis(ensure_dt64(x))],
                                  values=DataContainer(np.ascontiguousarray(y)),
                                  columns=self._columns)
        raise _unsupported_return(res, "an (x, y) tuple")


class EasyVector(EasyProvider):
    def __init__(self, path, get_data_callback: VirtualProductCallback, components_names: List[str], metadata: dict,
                 data_order: DataOrder = DataOrder.Y_FIRST, cacheable=False, debug=False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 color_axis: Optional[ColorAxis] = None, display_name: Optional[str] = None):
        super().__init__(path=path, callback=get_data_callback, parameter_type=ParameterType.Vector,
                         metadata={**metadata, "components": ';'.join(components_names)},
                         data_order=data_order, cacheable=cacheable, debug=debug,
                         knobs_model=knobs_model, knobs_kwarg_name=knobs_kwarg_name,
                         out_of_process=out_of_process, color_axis=color_axis,
                         display_name=display_name, columns=components_names)

    def _to_variable(self, res) -> Optional[DataProviderReturnType]:
        if isinstance(res, SpeasyVariable):
            return res
        elif type(res) is tuple and len(res) == 2:
            x, y = res
            return SpeasyVariable(axes=[VariableTimeAxis(ensure_dt64(x))],
                                  values=DataContainer(np.ascontiguousarray(y)),
                                  columns=self._columns)
        elif type(res) is tuple and len(res) >= 3:
            return res
        raise _unsupported_return(res, "an (x, y) tuple")


class EasyMultiComponent(EasyVector):
    def __init__(self, path, get_data_callback: VirtualProductCallback, components_names: List[str], metadata: dict,
                 data_order: DataOrder = DataOrder.Y_FIRST, cacheable=False, debug=False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 color_axis: Optional[ColorAxis] = None, display_name: Optional[str] = None):
        # Skip EasyVector.__init__ intentionally — same logic but with Multicomponents type
        EasyProvider.__init__(self, path=path, callback=get_data_callback,
                              parameter_type=ParameterType.Multicomponents,
                              metadata={**metadata, "components": ';'.join(components_names)},
                              data_order=data_order, cacheable=cacheable, debug=debug,
                              knobs_model=knobs_model, knobs_kwarg_name=knobs_kwarg_name,
                              out_of_process=out_of_process, color_axis=color_axis,
                              display_name=display_name, columns=components_names)


class EasySpectrogram(EasyProvider):
    def __init__(self, path, get_data_callback: VirtualProductCallback, metadata: dict,
                 data_order: DataOrder = DataOrder.Y_FIRST, cacheable=False, debug=False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 display_name: Optional[str] = None):
        super().__init__(path=path, callback=get_data_callback,
                         parameter_type=ParameterType.Spectrogram,
                         metadata={**metadata},
                         data_order=data_order,
                         cacheable=cacheable,
                         debug=debug,
                         knobs_model=knobs_model,
                         knobs_kwarg_name=knobs_kwarg_name,
                         out_of_process=out_of_process,
                         display_name=display_name)

    def _to_variable(self, res) -> Optional[DataProviderReturnType]:
        if isinstance(res, SpeasyVariable):
            return res
        elif type(res) is tuple and len(res) == 2:
            x, z = res
            return SpeasyVariable(axes=[VariableTimeAxis(ensure_dt64(x))],
                                  values=DataContainer(np.ascontiguousarray(z)))
        elif type(res) is tuple:
            x, y, z = res
            return SpeasyVariable(axes=[VariableTimeAxis(ensure_dt64(x)), VariableAxis(np.ascontiguousarray(y))],
                                  values=DataContainer(np.ascontiguousarray(z)))
        raise _unsupported_return(res, "an (x, z) or (x, y, z) tuple")
