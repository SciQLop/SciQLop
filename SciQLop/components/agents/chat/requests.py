"""What agents wait for the user to answer, in order. No widget here."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, List, Union


class Answer(Enum):
    NO = auto()
    ONCE = auto()
    CONVERSATION = auto()


@dataclass(frozen=True)
class Permission:
    tool: str
    arguments: dict
    sciqlop_tool: bool = False  # SciQLop itself runs it, so the tool is known for sure


@dataclass(frozen=True)
class Questions:
    questions: list


@dataclass(eq=False)
class Request:
    owner: Any  # the conversation's agent session
    subject: Union[Permission, Questions]
    result: asyncio.Future = field(default_factory=lambda: asyncio.get_running_loop().create_future())


def _covers(given: Union[Permission, Questions], other: Union[Permission, Questions]) -> bool:
    return (isinstance(given, Permission) and isinstance(other, Permission)
            and given.sciqlop_tool and other.sciqlop_tool and given.tool == other.tool)


class Requests:
    def __init__(self, on_change: Callable[[], None]):
        self._waiting: List[Request] = []
        self._on_change = on_change

    async def ask(self, owner, subject: Union[Permission, Questions]):
        """The user's answer, None when the request was dismissed."""
        request = Request(owner, subject)
        self._waiting.append(request)
        self._on_change()
        try:
            return await request.result
        finally:
            self._remove(request)

    def answer(self, request: Request, value) -> None:
        answered = [request]
        if value is Answer.CONVERSATION:
            answered += [r for r in self.of(request.owner) if r is not request and _covers(request.subject, r.subject)]
        for each in answered:
            self._settle(each, value)

    def dismiss(self, owner) -> None:
        for request in self.of(owner):
            self._settle(request, None)

    def dismiss_permissions(self) -> None:
        for request in self.waiting():
            if isinstance(request.subject, Permission):
                self._settle(request, None)

    def waiting(self) -> List[Request]:
        return list(self._waiting)

    def of(self, owner) -> List[Request]:
        return [r for r in self._waiting if r.owner is owner]

    def others(self, owner) -> List[Request]:
        return [r for r in self._waiting if r.owner is not owner]

    def _settle(self, request: Request, value) -> None:
        if not request.result.done():
            request.result.set_result(value)
        self._remove(request)

    def _remove(self, request: Request) -> None:
        if request in self._waiting:
            self._waiting.remove(request)
            self._on_change()
