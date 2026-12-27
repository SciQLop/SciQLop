"""Overlay backend sessions with custom name + pin metadata, ordered for display."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .references import title_of

RECENT_SESSION_LIMIT = 30


@dataclass
class DisplaySession:
    id: str
    name: str
    pinned: bool
    mtime: float
    agent: str = ""
    can_delete: bool = False
    group: str = ""
    tags: List[str] = field(default_factory=list)
    claimed: bool = False  # renamed, pinned, grouped or tagged by the user


PINNED_GROUP = "📌 Pinned"
UNGROUPED = "Ungrouped"


@dataclass
class SessionGroup:
    name: str
    sessions: List[DisplaySession]


def display_sessions(entries, meta, agent: str, can_delete: bool = False) -> List[DisplaySession]:
    out = []
    for e in entries:
        m = meta.get(agent, e.id)
        out.append(DisplaySession(
            id=e.id, name=(m.name or title_of(e.label)), pinned=bool(m.pinned),
            mtime=e.mtime, agent=agent, can_delete=can_delete, group=m.group, tags=list(m.tags),
            claimed=bool(m.name or m.pinned or m.group or m.tags)))
    return out


def _within_recency(items: List[DisplaySession],
                    recent_limit: Optional[int]) -> List[DisplaySession]:
    """Every claimed session, plus the `recent_limit` most recent of the rest."""
    if recent_limit is None:
        return items
    rest = sorted((d for d in items if not d.claimed), key=lambda d: -d.mtime)
    return [d for d in items if d.claimed] + rest[:recent_limit]


def _matches(d: DisplaySession, needle: str) -> bool:
    if not needle:
        return True
    n = needle.lower()
    return n in d.name.lower() or any(n in t.lower() for t in d.tags)


def grouped_sessions(sessions: List[DisplaySession], filter_text: str = "",
                     recent_limit: Optional[int] = RECENT_SESSION_LIMIT) -> List[SessionGroup]:
    """Group sessions for display, keeping at most `recent_limit` unclaimed ones.

    A session the user renamed, pinned, grouped or tagged is never dropped by
    that cut — it stays listed until they delete it.
    """
    kept = _within_recency(sessions, recent_limit)
    items = [d for d in kept if _matches(d, filter_text)]
    by_mtime = lambda d: -d.mtime
    groups: List[SessionGroup] = []
    pinned = sorted([d for d in items if d.pinned], key=by_mtime)
    if pinned:
        groups.append(SessionGroup(PINNED_GROUP, pinned))
    named: dict = {}
    for d in items:
        if d.group:
            named.setdefault(d.group, []).append(d)
    for name in sorted(named):
        groups.append(SessionGroup(name, sorted(named[name], key=by_mtime)))
    ungrouped = sorted([d for d in items if not d.group], key=by_mtime)
    if ungrouped:
        groups.append(SessionGroup(UNGROUPED, ungrouped))
    return groups


def claimed_ids(sessions: List[DisplaySession]) -> List[str]:
    """Sessions the user claimed — kept until they delete them explicitly."""
    return [d.id for d in sessions if d.claimed]


def all_tags(sessions: List[DisplaySession]) -> List[str]:
    return sorted({tag for d in sessions for tag in d.tags})


def all_groups(sessions: List[DisplaySession]) -> List[str]:
    return sorted({d.group for d in sessions if d.group})
