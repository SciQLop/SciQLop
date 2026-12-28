"""Where the projects show in SciQLop's catalogue tree, and how their state shows there.

The person's own project is My catalogues itself; projects shared with others go to Shared; public
catalogues to Reference. Signed out, the first project kept on this computer is My catalogues. A
project's state is an icon and its tooltip, not part of its name."""
from __future__ import annotations

from SciQLop.components.catalogs.backend.provider import Placement, Section

from .public import PUBLIC

SIGNED_OUT_NOTE = "Signed out: double-click to sign in"
SIGN_IN_NOTE = "Sign in to see shared projects"
# Short: the tree column is narrow. The tooltip and the right-click menu say the rest.
NOTHING_SHARED_NOTE = "Nothing shared yet"
CONNECTING_NOTE = "Connecting to CoCat…"
UNREACHABLE_NOTE = "Cannot reach CoCat, retrying…"
ON_THIS_COMPUTER = "On this computer"  # a project kept here, next to the account's own
OWNER_ROLES = frozenset({"owner", "editor"})


class Placing:
    """Mixed into the provider: its rooms, infos and session are used as they are."""

    def placement(self, folder: str | None) -> Placement | None:
        if folder is None:
            return None  # each project is placed on its own
        if folder == PUBLIC:
            return Placement(Section.REFERENCE, can_create=False)
        info = self._room_infos.get(folder)
        if info is None:
            return Placement(Section.SHARED, can_create=False)
        if self._is_my_catalogues(folder):
            return Placement(Section.MINE, inline=True)
        if folder in self._local_ids:
            return Placement(Section.MINE)
        return Placement(Section.SHARED, can_create=info.role in OWNER_ROLES)

    def folders(self) -> list[list[str]]:
        return [[room_id] for room_id in self._room_infos if room_id not in self._public_ids]

    def _is_my_catalogues(self, room_id: str) -> bool:
        own = next((r for r, i in self._room_infos.items() if i.personal and r not in self._public_ids), None)
        if own is not None:
            return room_id == own
        return room_id == next((r for r in self._room_infos if r in self._local_ids), None)

    def folder_display_name(self, path: list[str]) -> str | None:
        from .public import PUBLIC_FOLDER
        from .provider import MY_CATALOGUES
        if path == [PUBLIC]:
            return PUBLIC_FOLDER
        info = self._room_infos.get(path[0]) if len(path) == 1 else None
        if info is None:
            return None
        if info.name == MY_CATALOGUES and info.id in self._local_ids and not self._is_my_catalogues(info.id):
            return ON_THIS_COMPUTER
        return info.name

    def section_note(self, section: Section) -> str | None:
        if section == Section.SHARED:
            return self._shared_note()
        if section == Section.MINE:
            return self._connection_note() or self._my_catalogues_note() or (SIGNED_OUT_NOTE if self._signed_out() else None)
        return None

    def open_section_note(self, section: Section) -> None:
        if self.section_note(section) in (SIGNED_OUT_NOTE, SIGN_IN_NOTE):
            self.start_sign_in()

    def _signed_out(self) -> bool:
        return self._session is not None and not self._session.signed_in

    def _shared_note(self) -> str | None:
        """Without it, an empty Shared section is hidden, and the guides send people there."""
        if self._signed_out():
            return SIGN_IN_NOTE
        if self._connected and not any(self.placement(r).section == Section.SHARED for r in self._room_infos
                                       if r not in self._public_ids):
            return NOTHING_SHARED_NOTE
        return None

    def _connection_note(self) -> str | None:
        if self._connecting:
            return CONNECTING_NOTE
        return UNREACHABLE_NOTE if self._connect_failed or self._offline else None

    def _my_catalogues_note(self) -> str | None:
        mine = next((r for r in self._room_infos if self._is_my_catalogues(r)), None)
        if mine is None or mine in self._rooms or mine in self._opening or mine not in self._local_ids:
            return None
        if mine in self._elsewhere:
            return ("Open in another SciQLop window: release it there, then right-click "
                    "My catalogues > Open here")
        return "Released: right-click My catalogues > Open here"

    def project_state(self, room_id: str) -> str:
        """The word its icon and tooltip show."""
        if room_id in self._opening:
            return "opening"
        if room_id in self._elsewhere:
            return "elsewhere"
        if room_id in self._local_ids:
            return "on this computer" if room_id in self._rooms else "released"
        if room_id not in self._rooms:
            return "not joined"
        if self._room_infos[room_id].role not in OWNER_ROLES:
            return "read-only"
        return self.room_status(room_id)
