"""What a conversation holds besides its messages. No widget here."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .references import Reference


class TurnEnd(Enum):
    DONE = auto()
    STOPPED = auto()
    FAILED = auto()


@dataclass(frozen=True)
class Message:
    text: str = ""
    images: Tuple[str, ...] = ()
    references: Tuple[Reference, ...] = ()  # what the names in the text stand for

    def __bool__(self) -> bool:
        return bool(self.text or self.images)


@dataclass(eq=False)
class Conversation:
    draft: Message = Message()
    queue: List[Message] = field(default_factory=list)
    paused: bool = False
    allowed: Set[str] = field(default_factory=set)  # tools the user allowed for the whole conversation


def unsent_texts(conversations: Iterable[Conversation]) -> List[str]:
    return [m.text for c in conversations for m in (*c.queue, c.draft) if m.text]


class Conversations:
    """Every conversation opened since SciQLop started. An agent names a conversation only once its first answer
    has begun; until its first message is sent, the new one of each agent is the one under None."""

    def __init__(self):
        self._known: Dict[Tuple[str, Optional[str]], Conversation] = {}

    def of(self, agent: str, session_id: Optional[str]) -> Conversation:
        return self._known.setdefault((agent, session_id), Conversation())

    def started(self, agent: str, conversation: Conversation) -> None:
        if self._known.get((agent, None)) is conversation:
            del self._known[agent, None]

    def identify(self, agent: str, session_id: str, conversation: Conversation) -> None:
        self._known[agent, session_id] = conversation

    def forget(self, agent: str, session_id: str) -> None:
        self._known.pop((agent, session_id), None)

    def reachable(self, conversation: Conversation) -> bool:
        return any(known is conversation for known in self._known.values())

    def on_hold(self, agent: str) -> Set[str]:
        """The conversations with messages that wait for the user."""
        return {session_id for (owner, session_id), c in self._known.items()
                if owner == agent and session_id is not None and c.paused and c.queue}

    def all(self) -> List[Conversation]:
        return list(self._known.values())

    def unsent(self) -> List[str]:
        return unsent_texts(self.all())
