"""Newer versions of the agents' own programs, each offered once at the top of the chat."""
from __future__ import annotations

import time
from typing import Callable, Dict, Optional

from ...sciqlop_logging import getLogger
from ..settings import AgentChatSettings
from .notice import Notice

log = getLogger(__name__)

_LOOK_AGAIN_AFTER_S = 24 * 3600


class ProgramUpdates:
    def __init__(self, spawn: Callable, on_change: Callable[[str], None], on_installed: Callable[[str, str], None]):
        self._spawn = spawn
        self._on_change = on_change          # the agent whose notice changed
        self._on_installed = on_installed    # the agent, what to tell the user
        self._notices: Dict[str, Notice] = {}
        self._next_look: Dict[str, float] = {}

    def notice(self, agent: str) -> Optional[Notice]:
        return self._notices.get(agent)

    def look(self, agent: str, backend) -> None:
        if not hasattr(backend, "available_update") or time.monotonic() < self._next_look.get(agent, 0.0):
            return
        self._next_look[agent] = time.monotonic() + _LOOK_AGAIN_AFTER_S
        self._spawn(self._look(agent, backend))

    async def _look(self, agent: str, backend) -> None:
        found = await backend.available_update()
        if found is None or AgentChatSettings().declined_updates.get(agent) == found.latest:
            return
        self._set(agent, Notice(
            f"{found.program} {found.latest} is available, with the latest models and fixes. You have {found.installed}.",
            "Update", lambda: self._spawn(self._install(agent, backend, found)), lambda: self._decline(agent, found)))

    async def _install(self, agent: str, backend, found) -> None:
        self._set(agent, Notice(f"Updating {found.program}… You can go on meanwhile."))
        try:
            await backend.install_update()
        except Exception as error:
            log.error("updating %s failed", found.program, exc_info=error)
            self._set(agent, Notice(
                f"{found.program} was not updated: {error}", "Try again",
                lambda: self._spawn(self._install(agent, backend, found)), lambda: self._decline(agent, found)))
            return
        self._set(agent, None)
        self._on_installed(agent, f"{found.program} is updated. Your next message uses it.")

    def _decline(self, agent: str, found) -> None:
        with AgentChatSettings() as settings:
            settings.declined_updates = {**settings.declined_updates, agent: found.latest}
        self._set(agent, None)

    def _set(self, agent: str, notice: Optional[Notice]) -> None:
        if notice is None:
            self._notices.pop(agent, None)
        else:
            self._notices[agent] = notice
        self._on_change(agent)
