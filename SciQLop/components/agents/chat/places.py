"""The times and products an answer names, as links of SciQLop. No Qt here: `go_to.py` follows them."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Callable, List, NamedTuple, Optional, Tuple
from urllib.parse import quote

SCHEME = "sciqlop"
_YEARS = range(1900, 2200)  # what a spacecraft may have seen

_DATE = r"\d{4}-\d\d-\d\d"
_CLOCK = r"\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?: ?(?:Z|UTC)\b)?"
_TO = r" ?(?:–|—|-|→|->|/|\bto\b|\band\b|\buntil\b) ?"
_TIME_RE = re.compile(
    rf"(?<![\w/.:+-])(?P<day>{_DATE})(?:"
    rf"[T ](?P<clock>{_CLOCK})(?:{_TO}(?:(?P<last_day>{_DATE})[T ])?(?P<last_clock>{_CLOCK}))?"
    rf"|{_TO}(?P<last_date>{_DATE}))(?![\w+]|[.:]\d|[T ]\d\d:)")
_CODE_SPAN_RE = re.compile(r"`([^`\n]+)`")
_BARE_PATH_RE = re.compile(r"[^\s`\"'()<>\[\],;]+//[^\s`\"'()<>\[\],;]+")


class Place(NamedTuple):
    text: str  # as the answer has it
    href: str
    tip: str


def _instant(day: str, clock: str = "00:00") -> datetime:
    return datetime.fromisoformat(f"{day}T{clock.replace('UTC', '').rstrip(' Z')}").replace(tzinfo=timezone.utc)


def _iso(time: datetime) -> str:
    return time.isoformat().replace("+00:00", "Z")


def _time_href(found: re.Match) -> Optional[str]:
    try:
        start = _instant(found["day"], found["clock"] or "00:00")
        if found["last_date"]:
            stop = _instant(found["last_date"]) + timedelta(days=1)  # to the end of that day
        elif found["last_clock"]:
            stop = _instant(found["last_day"] or found["day"], found["last_clock"])
        else:
            stop = None
    except (ValueError, OverflowError):
        return None
    if start.year not in _YEARS or (stop is not None and (stop.year not in _YEARS or stop <= start)):
        return None
    return f"{SCHEME}:time?start={_iso(start)}" + (f"&stop={_iso(stop)}" if stop else "")


@lru_cache(maxsize=512)
def _named(markdown: str) -> Tuple[Tuple[Place, ...], Tuple[str, ...]]:
    """Its times, and what may be the path of a product."""
    times = {found[0]: _time_href(found) for found in _TIME_RE.finditer(markdown)}
    spans = [span.strip() for span in _CODE_SPAN_RE.findall(markdown)]
    bare = [path.rstrip(".:!?") for path in _BARE_PATH_RE.findall(markdown)]
    return (tuple(Place(text, href, "Show this time in the plots") for text, href in times.items() if href),
            tuple(dict.fromkeys(path for path in [*spans, *bare] if "//" in path and "://" not in path)))


def product_href(path: str) -> str:
    return f"{SCHEME}:product?path={quote(path, safe='')}"


def places(markdown: str, is_product: Callable[[str], bool]) -> List[Place]:
    """*is_product* is asked each time: the products tree fills up while SciQLop runs."""
    times, paths = _named(markdown)
    return [*times, *(Place(path, product_href(path), "Plot this product…") for path in paths if is_product(path))]
