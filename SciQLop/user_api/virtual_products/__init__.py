"""Virtual products: callbacks computed on demand for the visible time range.

Preferred form — declare inputs with ``Depends`` and annotate the return type::

    from typing import Annotated
    from speasy.products import SpeasyVariable
    from SciQLop.user_api.virtual_products import Depends, create_virtual_product, VirtualProductType
    from SciQLop.user_api.virtual_products.types import Scalar

    FGM = "speasy//cda//MMS//MMS1//FGM//MMS1_FGM_SRVY_L2"

    def bt2(start: float, stop: float,
            b: Annotated[SpeasyVariable, Depends(FGM + "//mms1_fgm_b_gse_srvy_l2", pad=30.0)],
            ) -> Scalar["|B|^2"]:
        return None if b is None else b["Bt"] ** 2

    create_virtual_product("mms/bt2", bt2, VirtualProductType.Scalar)

In a notebook, the ``%%vp --path "mms/bt2"`` cell magic registers the same
function with hot reload; ``Scalar``/``Vector``/``MultiComponent``/``Spectrogram``
are injected into the cell. Keep the arithmetic on ``SpeasyVariable`` (NumPy
protocols keep the time axis and units) so the plot gets labels for free.
"""
from typing import List, Optional, Union
from enum import Enum

from SciQLop.components.plotting.backend.easy_provider import EasyVector as _EasyVector, EasyScalar as _EasyScalar, \
    EasySpectrogram as _EasySpectrogram, EasyMultiComponent as _EasyMultiComponent, VirtualProductCallback
from SciQLop.components.plotting.backend.dependencies import Depends
from SciQLop.user_api.threading import on_main_thread


class VirtualProductType(Enum):
    Vector = 0
    Scalar = 1
    MultiComponent = 2
    Spectrogram = 3


def _validate_path(path) -> None:
    if not isinstance(path, str):
        raise TypeError(
            f"virtual product path must be a str, got {type(path).__name__}")
    from SciQLop.core.snippets import split_product_path
    segments = split_product_path(path)
    if not segments or not all(seg.strip() for seg in segments):
        raise ValueError(
            f"virtual product path must be a non-empty product-tree path "
            f"(e.g. 'my_products//density'), got {path!r}")


def _validate_callback(callback) -> None:
    if not callable(callback):
        raise TypeError(f"{callback!r} is not a callable object")


class VirtualProduct:
    def __init__(self, path: str, callback: VirtualProductCallback, product_type: VirtualProductType):
        _validate_path(path)
        _validate_callback(callback)
        self._path = path
        self._callback = callback
        self._product_type = product_type

    @property
    def path(self) -> str:
        return self._path

    @property
    def product_type(self) -> VirtualProductType:
        return self._product_type


class VirtualScalar(VirtualProduct):
    def __init__(self, path: str, callback: VirtualProductCallback, label: str,
                 debug: Optional[bool] = False, cachable: Optional[bool] = False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 color_axis=None, display_name: Optional[str] = None):
        super(VirtualScalar, self).__init__(path, callback, VirtualProductType.Scalar)
        if not isinstance(label, str) or not label.strip():
            raise ValueError("Scalar virtual products need exactly one non-empty label")
        self._impl = _EasyScalar(path, callback, component_name=label, metadata={},
                                 debug=debug, cacheable=cachable,
                                 knobs_model=knobs_model, knobs_kwarg_name=knobs_kwarg_name,
                                 out_of_process=out_of_process, color_axis=color_axis,
                                 display_name=display_name)


class VirtualVector(VirtualProduct):
    def __init__(self, path: str, callback: VirtualProductCallback, labels: List[str],
                 debug: Optional[bool] = False, cachable: Optional[bool] = False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 color_axis=None, display_name: Optional[str] = None):
        super(VirtualVector, self).__init__(path, callback, VirtualProductType.Vector)
        if not isinstance(labels, (list, tuple)) or len(labels) != 3:
            raise ValueError("Vector virtual products need exactly three labels")
        self._impl = _EasyVector(path, callback, components_names=labels, metadata={},
                                 debug=debug, cacheable=cachable,
                                 knobs_model=knobs_model, knobs_kwarg_name=knobs_kwarg_name,
                                 out_of_process=out_of_process, color_axis=color_axis,
                                 display_name=display_name)


class VirtualMultiComponent(VirtualProduct):
    def __init__(self, path: str, callback: VirtualProductCallback, labels: List[str],
                 debug: Optional[bool] = False, cachable: Optional[bool] = False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 color_axis=None, display_name: Optional[str] = None):
        super(VirtualMultiComponent, self).__init__(path, callback, VirtualProductType.MultiComponent)
        if not isinstance(labels, (list, tuple)) or not labels:
            raise ValueError("MultiComponent virtual products need a non-empty list of labels")
        self._impl = _EasyMultiComponent(path, callback, components_names=labels, metadata={},
                                         debug=debug, cacheable=cachable,
                                         knobs_model=knobs_model, knobs_kwarg_name=knobs_kwarg_name,
                                         out_of_process=out_of_process, color_axis=color_axis,
                                         display_name=display_name)


class VirtualSpectrogram(VirtualProduct):
    def __init__(self, path: str, callback: VirtualProductCallback, debug: Optional[bool] = False,
                 cachable: Optional[bool] = False,
                 knobs_model=None, knobs_kwarg_name="knobs", out_of_process: Union[bool, int] = False,
                 display_name: Optional[str] = None):
        super(VirtualSpectrogram, self).__init__(path, callback, VirtualProductType.Spectrogram)
        self._impl = _EasySpectrogram(path, callback, metadata={}, debug=debug, cacheable=cachable,
                                      knobs_model=knobs_model, knobs_kwarg_name=knobs_kwarg_name,
                                      out_of_process=out_of_process,
                                      display_name=display_name)


def _color_axis(colored: bool, label: str, gradient, product_type):
    if not colored:
        return None
    if product_type == VirtualProductType.Spectrogram:
        raise ValueError("Spectrogram virtual products cannot be colored: they already have a colour axis")
    from SciQLop.components.plotting.backend.color_axis import ColorAxis
    from SciQLop.user_api.plot._graphs import _as_color_gradient
    return ColorAxis(label=label, gradient=_as_color_gradient(gradient))


def create_virtual_product(path: str, callback: VirtualProductCallback,
                           product_type: VirtualProductType, labels: Optional[List[str]] = None,
                           debug: Optional[bool] = False, cachable: Optional[bool] = False,
                           knobs_model=None, knobs_kwarg_name="knobs",
                           display_name: Optional[str] = None,
                           colored: bool = False, color_label: str = "",
                           color_gradient="jet") -> Optional[VirtualProduct]:
    """
    Create a new virtual product that will be listed in the product tree.

    Parameters
    ----------
    path : str
        The path of the virtual product in the product tree.
    callback : VirtualProductCallback
        The callback function that computes the virtual product. The callback function takes two arguments, the start and stop times, and returns a SpeasyVariable or None.
    product_type : VirtualProductType
        The type of the virtual product, either Scalar, Vector, MultiComponent or Spectrogram.
    labels : Optional[List[str]]
        The labels of the virtual product, either one for Scalar, three for Vector, or any number for MultiComponent. The labels are the names of the components of the virtual product.
        Defaults to the labels of the callback's return annotation (``-> Scalar["|B|"]``).
    debug : Optional[bool]
        The debug flag, prints stack traces of exceptions if True. Handy for debugging the callback function.
    cachable : Optional[bool]
        Promise that the callback returns the same full-resolution data for a
        given interval, whatever range is requested. Line, spectrogram and
        waterfall graphs then fetch twice the visible window and serve pans and
        zooms inside it without calling the callback again. Projections, curves
        and 2D histograms draw every point, so they always fetch exactly the
        visible window. Leave it off for a callback that returns a fixed
        number of points per request: a widened fetch would keep coarse data
        after a zoom-in. Leave it off too when the output depends on the whole
        requested interval (e.g. an average over it). A knob change always
        refetches.
    knobs_model : Optional[type]
        A Pydantic BaseModel class whose fields define the knobs for this product. When provided, the model instance is passed to the callback under knobs_kwarg_name.
    knobs_kwarg_name : str
        Name of the keyword argument used to pass the knobs model instance to the callback (default: "knobs").
    display_name : Optional[str]
        Name shown in the product tree and used as the plot label, for every
        product type. Defaults to the last segment of `path`.
    colored : bool
        The callback returns ``Colored(data, color=c)``: one colour value per sample,
        drawn on the plot's colour scale. Not for Spectrogram.
    color_label : str
        Label of the colour axis.
    color_gradient : ColorGradient or str
        Gradient of the colour axis, e.g. "thermal" (default "jet").
    Returns
    -------
    VirtualProduct
        The virtual product object.
    Raises
    ------
    TypeError
        If *path* is not a str, *callback* is not callable, or *product_type*
        is not a :class:`VirtualProductType`.
    ValueError
        If *path* is empty or the labels do not match the product type.
    Notes
    -----
        - The callback can be a function, a partial function, a lambda, or a callable object. It must take two arguments, the start and stop times with type annotations. It can return a SpeasyVariable, a tuple of numpy arrays, or None.
        - SciQLop will inspect the callback function to determine the input and output types to ensure it is called with the correct arguments.
        - If a virtual product already exists at the given path, it will be replaced with the new one, and the open plots of that path show it at once. A plot drawn another way (a scalar that became a spectrogram) keeps its data and asks to be plotted again.
        - A callback parameter annotated ``Annotated[SpeasyVariable, Depends("a//b", pad=...)]`` declares a dependency: SciQLop resolves that product over the (optionally padded) time range and injects the result as that argument. The target may be a product path, a VirtualProduct, or a callable(start, stop).
    """
    _validate_path(path)
    _validate_callback(callback)
    if not isinstance(product_type, VirtualProductType):
        raise TypeError(
            f"product_type must be a VirtualProductType "
            f"(e.g. VirtualProductType.Scalar), got {product_type!r}")
    color_axis = _color_axis(colored, color_label, color_gradient, product_type)
    labels = labels if labels is not None else _annotated_labels(callback)
    common = dict(debug=debug, cachable=cachable, knobs_model=knobs_model,
                  knobs_kwarg_name=knobs_kwarg_name, display_name=display_name)
    if product_type == VirtualProductType.Scalar:
        if labels is None or len(labels) != 1:
            raise ValueError("Scalar virtual products need exactly one label "
                             "(labels=[...] or a `-> Scalar[\"name\"]` return annotation)")
        return VirtualScalar(path, callback, label=labels[0], color_axis=color_axis, **common)
    elif product_type == VirtualProductType.Vector:
        if labels is None or len(labels) != 3:
            raise ValueError("Vector virtual products need exactly three labels "
                             "(labels=[...] or a `-> Vector[\"x\", \"y\", \"z\"]` return annotation)")
        return VirtualVector(path, callback, labels=labels, color_axis=color_axis, **common)
    elif product_type == VirtualProductType.MultiComponent:
        if labels is None:
            raise ValueError("MultiComponent virtual products need a list of labels "
                             "(labels=[...] or a `-> MultiComponent[...]` return annotation)")
        return VirtualMultiComponent(path, callback, labels=labels, color_axis=color_axis, **common)
    return VirtualSpectrogram(path, callback, **common)


def _annotated_labels(callback) -> Optional[List[str]]:
    """Labels from a ``-> Scalar["|B|"]``-style return annotation, if any."""
    import inspect
    from SciQLop.user_api.data_types import extract_vp_type_info
    try:
        annotation = inspect.signature(callback, eval_str=True).return_annotation
    except Exception:  # unresolvable string annotation: no labels, the caller says what is missing
        return None
    info = extract_vp_type_info(None if annotation is inspect.Signature.empty else annotation)
    return list(info.labels) if info is not None and info.labels else None


def list_virtual_products() -> List[str]:
    """Full `//`-joined product-tree paths of every virtual product currently
    registered, whether created via ``create_virtual_product``, the ``%%vp``
    cell magic or a plugin: one entry per path, read from the
    ``sciqlop.virtual_products`` extension point (a snapshot, safe from the
    kernel thread).
    """
    from SciQLop.components.plotting.backend.easy_provider import VIRTUAL_PRODUCTS
    return VIRTUAL_PRODUCTS.keys()


@on_main_thread
def remove_virtual_product(path: str) -> None:
    """Remove the virtual product at `path` ("a/b" or "a//b"): its product-tree
    node and its provider. Graphs already plotted keep the data they have, and their
    plot says that the product was removed.

    Raises
    ------
    LookupError
        If no virtual product exists at `path`; the message lists the available paths.
    """
    from SciQLop.components.plotting.backend.easy_provider import VIRTUAL_PRODUCTS
    from SciQLop.core.snippets import split_product_path
    VIRTUAL_PRODUCTS.remove("//".join(split_product_path(path)))


from SciQLop.user_api.virtual_products.types import Scalar, Vector, MultiComponent, Spectrogram
