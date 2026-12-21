"""SciQLop user API package. This package provides the public API for SciQLop users to interact with the application.
While SciQLop internal API is subject to change, the user API is meant to be stable and should not change without notice.
All functions and classes are simplified Facades to the internal API, and are designed to be easy to use and understand.
"""
import importlib

__all__ = ["TimeRange", "dsp", "tracing", "themes"]


def __getattr__(name: str):
    """Loaded on first use: TimeRange brings speasy and SciQLopPlots, and the launcher, which waits
    beside the app all session, imports this package only for its threading helpers."""
    if name == "TimeRange":
        from SciQLop.core import TimeRange
        return TimeRange
    if name in __all__:
        return importlib.import_module(f".{name}", __name__)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
