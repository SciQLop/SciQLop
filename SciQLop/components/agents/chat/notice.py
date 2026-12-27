"""One line above the conversation, with the one thing to do about it."""
from __future__ import annotations

from typing import Callable, NamedTuple, Optional


class Notice(NamedTuple):
    text: str
    button: str = ""
    action: Optional[Callable[[], object]] = None
    dismiss: Optional[Callable[[], object]] = None  # with a "Not now" button
