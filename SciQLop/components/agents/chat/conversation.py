"""What a conversation holds besides its messages. No widget here."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Dict, Iterable, List, Optional, Tuple


class TurnEnd(Enum):
    DONE = auto()
    STOPPED = auto()
    FAILED = auto()


@dataclass(frozen=True)
class Message:
    text: str = ""
    images: Tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.text or self.images)


@dataclass(eq=False)
class Conversation:
    draft: Message = Message()
    queue: List[Message] = field(default_factory=list)
    paused: bool = False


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

    def all(self) -> List[Conversation]:
        return list(self._known.values())

    def unsent(self) -> List[str]:
        return unsent_texts(self.all())
