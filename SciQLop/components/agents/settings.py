"""Persisted settings for the agent chat dock."""
from enum import StrEnum
from typing import ClassVar, Dict, List, Literal

from pydantic import BaseModel, Field

from SciQLop.components.settings import SettingsCategory
from SciQLop.components.settings.backend import ConfigEntry
from SciQLop.components.settings.backend.entry import KeyringMapping


Notifications = Literal["Every answer", "Only when an agent needs me", "Never"]


class AgentWriteMode(StrEnum):
    NONE = "none"           # gated tools are denied
    CONFIRM = "confirm"     # gated tools ask per-call confirmation
    YOLO = "yolo"           # gated tools auto-approved


class AgentChatSettings(ConfigEntry):
    category: ClassVar[str] = SettingsCategory.APPLICATION
    subcategory: ClassVar[str] = "Agent chat"
    last_backend: str = Field(
        default="",
        description="Agent backend to reopen the chat with. Empty selects the "
                    "first available one.",
        json_schema_extra={"widget": "hidden"},
    )
    recent_sessions: int = Field(
        default=30, ge=1,
        description="How many recent agent sessions to list. Sessions you "
                    "renamed, pinned, grouped or tagged are always listed, "
                    "however old they are.",
    )
    notifications: Notifications = Field(
        default="Every answer",
        description="When to tell you about a conversation you are not looking at: in SciQLop's window, or on "
                    "the desktop while you use another application. An agent needs you when it asks something, "
                    "or when it could not answer.",
    )
    sessions_pane_visible: bool = Field(default=True, json_schema_extra={"widget": "hidden"})
    sessions_pane_width: int = Field(default=280, json_schema_extra={"widget": "hidden"})
    effort: Dict[str, str] = Field(
        default_factory=dict,
        description="Selected reasoning effort per agent backend, keyed by "
                    "backend display name. Empty string = backend default.",
        json_schema_extra={"widget": "hidden"},
    )
    declined_updates: Dict[str, str] = Field(
        default_factory=dict,
        description="The version of its own program the user said \"Not now\" to, per agent.",
        json_schema_extra={"widget": "hidden"},
    )
    write_mode: str = Field(
        default=AgentWriteMode.CONFIRM,
        description="Agent write permission: 'none' (deny gated tools), "
                    "'confirm' (ask per call), or 'yolo' (auto-approve).",
        json_schema_extra={"widget": "hidden"},
    )


class AdsCredentialsSettings(ConfigEntry):
    category: ClassVar[str] = SettingsCategory.APPLICATION
    subcategory: ClassVar[str] = "Agent chat"
    _keyring_ = KeyringMapping("service", "username", "token")
    service: str = Field(default="nasa-ads", json_schema_extra={"widget": "hidden"})
    username: str = Field(default="ads_api_token", json_schema_extra={"widget": "hidden"})
    token: str = Field(
        default="",
        description="NASA ADS token, for the agents to search papers there too. Yours is at "
                    "https://ui.adsabs.harvard.edu/user/settings/token",
        json_schema_extra={"widget": "password"},
    )


def _session_key(backend: str, session_id: str) -> str:
    return f"{backend}/{session_id}"


class SessionMetaEntry(BaseModel):
    name: str = ""
    pinned: bool = False
    group: str = ""
    tags: List[str] = Field(default_factory=list)
    sciqlop_version: str = ""


class AgentSessionMeta(ConfigEntry):
    category: ClassVar[str] = SettingsCategory.APPLICATION
    subcategory: ClassVar[str] = "Agent chat"
    entries: Dict[str, SessionMetaEntry] = Field(
        default_factory=dict, json_schema_extra={"widget": "hidden"})

    def get(self, backend: str, session_id: str) -> SessionMetaEntry:
        return self.entries.get(_session_key(backend, session_id), SessionMetaEntry())

    def set_name(self, backend: str, session_id: str, name: str) -> None:
        entry = self.entries.setdefault(_session_key(backend, session_id), SessionMetaEntry())
        entry.name = name
        self.save()

    def set_pinned(self, backend: str, session_id: str, pinned: bool) -> None:
        entry = self.entries.setdefault(_session_key(backend, session_id), SessionMetaEntry())
        entry.pinned = pinned
        self.save()

    def set_group(self, backend: str, session_id: str, group: str) -> None:
        entry = self.entries.setdefault(_session_key(backend, session_id), SessionMetaEntry())
        entry.group = group
        self.save()

    def set_tags(self, backend: str, session_id: str, tags: List[str]) -> None:
        entry = self.entries.setdefault(_session_key(backend, session_id), SessionMetaEntry())
        entry.tags = list(tags)
        self.save()

    def set_sciqlop_version(self, backend: str, session_id: str, version: str) -> None:
        entry = self.entries.setdefault(_session_key(backend, session_id), SessionMetaEntry())
        entry.sciqlop_version = version
        self.save()

    def get_sciqlop_version(self, backend: str, session_id: str) -> str:
        return self.entries.get(_session_key(backend, session_id), SessionMetaEntry()).sciqlop_version

    def forget(self, backend: str, session_id: str) -> None:
        """Drop every overlay for a session the user deleted."""
        if self.entries.pop(_session_key(backend, session_id), None) is not None:
            self.save()

    def rename_group(self, backend: str, old: str, new: str) -> None:
        prefix = f"{backend}/"
        changed = False
        for key, entry in self.entries.items():
            if key.startswith(prefix) and entry.group == old:
                entry.group = new
                changed = True
        if changed:
            self.save()

    def delete_group(self, backend: str, group: str) -> None:
        self.rename_group(backend, group, "")
