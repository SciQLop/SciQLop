from .fixtures import *
import pytest
import numpy as np


VP_CELL_SCALAR = """
def sine_wave(start: float, stop: float) -> Scalar:
    import numpy as np
    x = np.linspace(start, stop, 100)
    return x, np.sin(x)
"""

VP_CELL_VECTOR = """
def field(start: float, stop: float) -> Vector["Bx", "By", "Bz"]:
    import numpy as np
    x = np.linspace(start, stop, 100)
    y = np.column_stack([np.sin(x), np.cos(x), np.zeros_like(x)])
    return x, y
"""

VP_CELL_NO_ANNOTATION = """
def mystery(start: float, stop: float):
    import numpy as np
    x = np.linspace(start, stop, 100)
    return x, np.sin(x)
"""


def test_vp_magic_registers_scalar(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry
    from SciQLop.user_api.plot import create_plot_panel, TimeRange

    _vp_magic_impl("", VP_CELL_SCALAR)

    panel = create_plot_panel()
    panel.time_range = TimeRange(0., 10.)
    from SciQLop.user_api.virtual_products import VirtualProductType
    entry = _registry.get("sine_wave")
    assert entry is not None
    assert entry.product_type == "scalar"


def test_vp_magic_registers_vector(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    _vp_magic_impl("", VP_CELL_VECTOR)

    entry = _registry.get("field")
    assert entry is not None
    assert entry.product_type == "vector"
    assert entry.labels == ["Bx", "By", "Bz"]


def test_vp_magic_rerun_swaps_callback(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    _vp_magic_impl("", VP_CELL_SCALAR)
    wrapper1 = _registry.get("sine_wave").wrapper

    _vp_magic_impl("", VP_CELL_SCALAR)
    wrapper2 = _registry.get("sine_wave").wrapper

    assert wrapper1 is wrapper2  # same wrapper, callback swapped


def test_vp_magic_infers_scalar_from_shape(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    _vp_magic_impl("--start 0 --stop 10", VP_CELL_NO_ANNOTATION)

    entry = _registry.get("mystery")
    assert entry is not None
    assert entry.product_type == "scalar"


@pytest.mark.parametrize("annotation, expected", [
    ("float", "float"), ("datetime", "datetime"), ("np.datetime64", "datetime64")])
def test_vp_magic_test_call_gets_the_annotated_time_type(qtbot, qapp, main_window, annotation, expected):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    received = []
    cell = f"""
from datetime import datetime
import numpy as np

def typed_{expected}(start: {annotation}, stop: {annotation}):
    received.append((type(start).__name__, type(stop).__name__))
    return np.linspace(0., 10., 100), np.zeros(100)
"""
    _vp_magic_impl("--start 0 --stop 10", cell, local_ns={"received": received})
    assert received[0] == (expected, expected)


def _provider_of(path):
    from SciQLop.components.plotting.backend.easy_provider import VIRTUAL_PRODUCTS
    return VIRTUAL_PRODUCTS.get("//".join(path.split("/")))


def test_vp_magic_rerun_follows_a_changed_time_type(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    received = []
    cell = """
from datetime import datetime

def retyped(start: {0}, stop: {0}) -> Scalar["y"]:
    received.append(type(start).__name__)
    return np.linspace(0., 10., 100), np.zeros(100)
"""
    for time_type in ("float", "datetime"):
        _vp_magic_impl('--path "rerun/retyped"', cell.format(time_type), local_ns={"received": received, "np": np})
        _provider_of("rerun/retyped").get_data(None, 0., 10.)
    assert received == ["float", "datetime"]


def test_vp_magic_rerun_follows_a_changed_dependency(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    received = []
    cell = """
from typing import Annotated
from SciQLop.user_api.virtual_products import Depends

def redepends(start: float, stop: float, b: Annotated[object, Depends({0})]) -> Scalar["y"]:
    received.append(b)
    return np.linspace(0., 10., 100), np.zeros(100)
"""
    namespace = {"received": received, "np": np,
                 "first": lambda start, stop: "first", "second": lambda start, stop: "second"}
    for dependency in ("first", "second"):
        _vp_magic_impl('--path "rerun/redepends"', cell.format(dependency), local_ns=dict(namespace))
        _provider_of("rerun/redepends").get_data(None, 0., 10.)
    assert received == ["first", "second"]


def test_vp_magic_custom_path(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    _vp_magic_impl('--path "custom/path/sine"', VP_CELL_SCALAR)
    entry = _registry.get("custom/path/sine")
    assert entry is not None


def _vp_callback_at(path):
    from SciQLop.components.plotting.backend.data_provider import providers
    return next(p._callback for p in list(providers.values())
                if "/".join(getattr(p, "path", [])) == path)


def _constant_cell(value):
    return (
        "def shared_name(start: float, stop: float) -> Scalar:\n"
        "    import numpy as np\n"
        "    x = np.linspace(start, stop, 10)\n"
        f"    return x, np.full_like(x, {value})\n"
    )


def test_vp_magic_same_function_name_different_paths_do_not_collide(qtbot, qapp, main_window):
    """Two notebooks sharing one kernel may reuse a function name; --path must
    keep them as two independent products instead of hot-swapping the first."""
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    _vp_magic_impl('--path "nb_a/shared_name"', _constant_cell(1.0))
    _vp_magic_impl('--path "nb_b/shared_name"', _constant_cell(2.0))

    _, y_a = _vp_callback_at("nb_a/shared_name")(0., 1.)
    _, y_b = _vp_callback_at("nb_b/shared_name")(0., 1.)
    assert np.all(y_a == 1.0)
    assert np.all(y_b == 2.0)


def test_vp_magic_eval_failure_raises_usage_error(qtbot, qapp, main_window):
    """Without --debug, a failing callback (no return annotation) must surface
    via UsageError so the notebook cell shows a red traceback instead of a
    silent log line."""
    from IPython.core.error import UsageError
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    cell = (
        "def broken(start, stop):\n"
        "    raise RuntimeError('boom')\n"
    )
    with pytest.raises(UsageError, match="boom"):
        _vp_magic_impl("--start 0 --stop 10", cell)


def test_vp_magic_resolves_depends_during_eval(qtbot, qapp, main_window):
    """A Depends()-annotated parameter must be resolved before the smoke-test
    call the magic makes to infer the type / render --debug. Without a return
    annotation (or with --debug), `needs_eval` is True and `vp_magic` used to
    call the raw callback directly, skipping dependency resolution entirely —
    crashing with a missing-positional-argument TypeError instead of running
    the callback, unlike the real EasyProvider fetch path which does resolve
    Depends()."""
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    cell = (
        "from typing import Annotated\n"
        "from SciQLop.user_api.virtual_products import Depends\n"
        "\n"
        "def _dep_source(start, stop):\n"
        "    import numpy as np\n"
        "    x = np.linspace(start, stop, 10)\n"
        "    return x, np.ones(10)\n"
        "\n"
        "def with_dependency(start: float, stop: float,\n"
        "                     series: Annotated[object, Depends(_dep_source)]):\n"
        "    return series\n"
    )
    _vp_magic_impl("--start 0 --stop 10", cell)

    entry = _registry.get("with_dependency")
    assert entry is not None
    assert entry.product_type == "scalar"


def test_vp_magic_depends_failure_raises_usage_error_with_context(qtbot, qapp, main_window):
    """A Depends() target that fails to resolve must surface with the
    dependency name/target in the message — matching EasyProvider's
    RuntimeError wrapping (`easy_provider.py::_resolve_dependencies`) instead
    of a bare traceback from the target callable."""
    from IPython.core.error import UsageError
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    cell = (
        "from typing import Annotated\n"
        "from SciQLop.user_api.virtual_products import Depends\n"
        "\n"
        "def _broken_dep(start, stop):\n"
        "    raise RuntimeError('upstream boom')\n"
        "\n"
        "def with_broken_dependency(start: float, stop: float,\n"
        "                           series: Annotated[object, Depends(_broken_dep)]):\n"
        "    return series\n"
    )
    with pytest.raises(UsageError, match="failed to resolve dependency 'series'"):
        _vp_magic_impl("--start 0 --stop 10", cell)


def test_vp_magic_debug_flags_dependency_with_no_data(qtbot, qapp, main_window):
    """--debug on a Depends()-using VP whose dependency resolves to no data
    must record that as an eval error for the debug panel (matching
    EasyProvider's debug-mode behavior), not silently call the callback with
    `series=None` and infer a type from garbage."""
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    cell = (
        "from typing import Annotated\n"
        "from SciQLop.user_api.virtual_products import Depends\n"
        "\n"
        "def _empty_dep(start, stop):\n"
        "    return None\n"
        "\n"
        "def with_empty_dependency(start: float, stop: float,\n"
        "                          series: Annotated[object, Depends(_empty_dep)]) -> Scalar:\n"
        "    return series\n"
    )
    _vp_magic_impl("--start 0 --stop 10 --debug", cell)

    entry = _registry.get("with_empty_dependency")
    assert entry is not None


def test_vp_magic_debug_prints_the_error_in_the_cell_output(qtbot, qapp, main_window, capsys):
    """--debug catches the callback's exception to draw it on the debug panel;
    it used to print nothing, so an agent (or a user reading the cell output)
    saw a silent success."""
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    cell = (
        "def debug_raises(start: float, stop: float) -> Scalar:\n"
        "    raise ValueError('kaboom in the callback')\n"
    )
    _vp_magic_impl("--start 0 --stop 10 --debug", cell)
    out = capsys.readouterr().out
    assert "error: ValueError: kaboom in the callback" in out


def test_vp_magic_debug_prints_inputs_and_result(qtbot, qapp, main_window, capsys):
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    cell = (
        "from typing import Annotated\n"
        "import numpy as np\n"
        "from SciQLop.user_api.virtual_products import Depends\n"
        "\n"
        "def _source(start, stop):\n"
        "    x = np.linspace(start, stop, 50)\n"
        "    return x, np.sin(x)\n"
        "\n"
        "def debug_doubled(start: float, stop: float,\n"
        "                  series: Annotated[object, Depends(_source)]) -> Scalar:\n"
        "    x, y = series\n"
        "    return x, 2 * y\n"
    )
    _vp_magic_impl("--start 0 --stop 10 --debug", cell)
    out = capsys.readouterr().out
    assert "debug_doubled" in out
    assert "series:" in out
    assert "result:" in out and "(50,)" in out


def test_vp_magic_none_dependency_without_annotation_registers_as_scalar(qtbot, qapp, main_window):
    """Without --debug or a return annotation, a Depends() target resolving
    to no data must short-circuit the eval (no callback call, no TypeError)
    and still register with a scalar fallback type — matching EasyProvider's
    silent 'no data yet' behavior in non-debug mode."""
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    cell = (
        "from typing import Annotated\n"
        "from SciQLop.user_api.virtual_products import Depends\n"
        "\n"
        "def _empty_dep(start, stop):\n"
        "    return None\n"
        "\n"
        "def with_empty_dependency_unannotated(start: float, stop: float,\n"
        "                                       series: Annotated[object, Depends(_empty_dep)]):\n"
        "    return series\n"
    )
    _vp_magic_impl("--start 0 --stop 10", cell)

    entry = _registry.get("with_empty_dependency_unannotated")
    assert entry is not None
    assert entry.product_type == "scalar"


def test_vp_magic_skips_underscore_helpers(qtbot, qapp, main_window):
    """A cell with helper `_foo` and a public `vp` should register `vp`."""
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    cell = (
        "def _scale(x):\n"
        "    import numpy as np\n"
        "    return np.asarray(x) * 2\n"
        "def with_helper(start: float, stop: float) -> Scalar:\n"
        "    import numpy as np\n"
        "    x = np.linspace(start, stop, 50)\n"
        "    return x, _scale(x)\n"
    )
    _vp_magic_impl("", cell)
    entry = _registry.get("with_helper")
    assert entry is not None
    assert entry.product_type == "scalar"


def test_vp_magic_multiple_public_functions_raises(qtbot, qapp, main_window):
    from IPython.core.error import UsageError
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl

    cell = (
        "def a(start: float, stop: float) -> Scalar:\n"
        "    import numpy as np\n"
        "    x = np.linspace(start, stop, 10); return x, x\n"
        "def b(start: float, stop: float) -> Scalar:\n"
        "    import numpy as np\n"
        "    x = np.linspace(start, stop, 10); return x, x\n"
    )
    with pytest.raises(UsageError, match="multiple public functions"):
        _vp_magic_impl("", cell)


def test_vp_magic_sees_user_namespace(qtbot, qapp, main_window):
    """Verify that the function can see variables from the user's namespace."""
    from SciQLop.user_api.virtual_products.magic import _vp_magic_impl, _registry

    user_ns = {"MY_CONST": 42}
    cell = """
def ns_test(start: float, stop: float) -> Scalar:
    import numpy as np
    x = np.linspace(start, stop, MY_CONST)
    return x, np.sin(x)
"""
    _vp_magic_impl("", cell, local_ns=user_ns)
    entry = _registry.get("ns_test")
    assert entry is not None
    # Verify the function actually used MY_CONST (42 points)
    data = entry.wrapper(0.0, 1.0)
    assert len(data[0]) == 42


@pytest.mark.parametrize("options", ["", " --debug --start 0 --stop 10"])
def test_a_vp_cell_shows_no_internal_values(qtbot, qapp, main_window, options):
    """The cell's result was the function, the parsed options and the type description:
    a dozen lines of internals under every %%vp cell."""
    from IPython.core.interactiveshell import InteractiveShell
    from SciQLop.user_api.virtual_products.magic import vp_magic

    shell = InteractiveShell()
    shell.register_magic_function(vp_magic, magic_kind="cell", magic_name="vp")
    result = shell.run_cell(f"%%vp{options}\n{VP_CELL_SCALAR.lstrip()}")

    assert result.success
    assert result.result is None
