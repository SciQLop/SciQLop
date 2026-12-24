"""What a conversation holds besides its messages. No widget here."""
from __future__ import annotations

from enum import Enum, auto


class TurnEnd(Enum):
    DONE = auto()
    STOPPED = auto()
    FAILED = auto()
