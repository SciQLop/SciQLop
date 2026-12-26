"""A project is opened in a thread: reading a big one's copy takes a second (cocat-rs 0.13.33 reads it
without the GIL). One left, or signed out of, while it opens is closed as soon as it is read."""
from __future__ import annotations

import asyncio
from collections import defaultdict


class Opening:
    """Mixed into the provider: its rooms and locks are used as they are."""

    def _start_opening(self) -> None:
        self._opening: set[str] = set()  # room ids being read, and still wanted
        self._turns = defaultdict(asyncio.Lock)  # room id -> held while it opens: never two readers of one copy

    async def _open_wanted(self, room_id: str, read):
        """What `read()` opens, in a thread; None, and closed again, when nobody wants it any more."""
        self._opening.add(room_id)
        self.status_changed.emit()
        reading = asyncio.ensure_future(asyncio.to_thread(read))
        try:
            room = await asyncio.shield(reading)
        except asyncio.CancelledError:  # SciQLop closes: the thread cannot be stopped, only waited for
            self._opening.discard(room_id)
            await asyncio.wait([reading])
            if reading.exception() is None:
                reading.result().close()
            self._let_go(room_id)
            raise
        except Exception:
            self._opening.discard(room_id)
            raise
        if room_id in self._opening:
            self._opening.discard(room_id)
            return room
        room.close()
        self._let_go(room_id)
        return None

    def _give_up_opening(self, room_id: str) -> bool:
        """False when it is not being opened. Its lock is kept until its thread is done with it."""
        if room_id not in self._opening:
            return False
        self._opening.discard(room_id)
        return True

    async def _openings_ended(self) -> None:
        for turn in list(self._turns.values()):
            async with turn:
                pass
