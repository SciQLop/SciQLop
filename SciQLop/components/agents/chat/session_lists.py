"""The stored conversations of each agent. Listing them can start the agent's program and take seconds: a thread
does it."""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

from ...sciqlop_logging import getLogger

log = getLogger(__name__)


class SessionLists:
    def __init__(self, spawn: Callable, in_thread: Callable, on_change: Callable[[str], None]):
        self._spawn = spawn
        self._in_thread = in_thread  # awaitable of a function run off the main thread
        self._on_change = on_change  # the agent whose list was read
        self._entries: Dict[str, list] = {}
        self._again: Dict[str, bool] = {}  # an agent being read; whether it was asked for since

    def agents(self) -> List[str]:
        return list(self._entries)

    def entries(self, agent: str) -> list:
        return self._entries.get(agent, [])

    def entry(self, agent: str, session_id: Optional[str]):
        return next((e for e in self.entries(agent) if e.id == session_id), None)

    def has_none(self, agent: str) -> None:
        self._entries[agent] = []

    def forget(self, agent: str) -> None:
        self._entries.pop(agent, None)

    def refresh(self, agent: str, backend) -> None:
        if agent in self._again:
            self._again[agent] = True
            return
        self._again[agent] = False
        self._spawn(self._read(agent, backend))

    async def _read(self, agent: str, backend) -> None:
        try:
            self._entries[agent] = list(await self._in_thread(backend.list_sessions))
        except Exception as error:  # an agent whose program is not installed yet raises
            log.warning("listing the conversations of %s failed: %r", agent, error)
            self._entries[agent] = []
        finally:
            again = self._again.pop(agent)
        self._on_change(agent)
        if again:
            self.refresh(agent, backend)
