"""One project's catalogues brought into another, object by object, the person deciding conflicts.

Not cocat-rs's `Project.merge`: it applies the other project's history as it is. When both projects
made an object with the same uuid on their own (the same tscat catalogue imported on two computers),
the two versions are concurrent and the CRDT keeps one whole, by chance. Here every change is a new
edit of the target, written after it holds the server's state, so the version kept is the one chosen.

What only one side holds comes in or stays. A catalogue on both sides with different content, or two
catalogues of one name in one folder, is a `Conflict`: `conflicts` lists them with a summary of both
sides, the person picks a `Decision` for each (a `Choice`, and the name of the one that comes in when
both are kept), and `bring_into` applies them. There is no common
ancestor to diff against, so no 3-way merge: one side wins per catalogue, or both are kept.

simplify: comments, links, trashed objects, an event's shape and a catalogue's copy history are not
brought, fine for the projects SciQLop moves (tscat imports, work done signed out); and each new event
is one call (~60 us: 116 000 events take 7 s, on the GUI thread, once). A conflict-safe merge in
cocat-rs would do it natively and carry everything."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import Mapping

from .convert import subpath_of

ALL = {"all": True}
EVENT_FIELDS = ("author", "created", "status", "confidence", "start_err", "stop_err", "shape", "source_id",
                "comment", "attributes")
SETTABLE_EVENT_FIELDS = ("author", "status", "confidence", "start_err", "stop_err", "source_id", "comment")


class Kind(Enum):
    SAME_UUID = "same uuid"  # the same catalogue, changed on one side or both
    SAME_NAME = "same name"  # two catalogues of one name in one folder


class Choice(Enum):
    TARGET = "target"  # the target's: the source's is not brought
    SOURCE = "source"  # the source's: it replaces the target's (same uuid), or the target's is trashed (same name)
    BOTH = "both"      # both: the source's comes in under another name, '… (label)' unless one is given


DEFAULT = {Kind.SAME_UUID: Choice.TARGET, Kind.SAME_NAME: Choice.BOTH}


@dataclass(frozen=True)
class Decision:
    choice: Choice
    name: str | None = None  # the source's name when both are kept; None: '… (label)'


@dataclass(frozen=True)
class Version:
    """One side of a conflict, as the person sees it to choose."""
    uuid: str
    name: str
    events: int
    only_here: int               # events this side lists and the other does not
    differing: int               # events both list, with other times, attributes, tags or confidence
    changed: datetime | None
    changed_exact: bool = False  # the server's last change; else the newest creation time inside


@dataclass(frozen=True)
class Conflict:
    kind: Kind
    folder: tuple[str, ...]
    source: Version
    target: Version
    taken: frozenset[str] = frozenset()  # the catalogue names in that folder, on either side

    @property
    def key(self) -> str:
        return self.source.uuid

    def renamed(self, label: str) -> str:
        return f"{self.source.name} ({label})"

    def target_changed_at(self, when: datetime) -> Conflict:
        return replace(self, target=replace(self.target, changed=when, changed_exact=True))


@dataclass(frozen=True)
class Brought:
    catalogues: int = 0             # new to the target
    events: int = 0                 # new to the target
    kept: tuple[str, ...] = ()      # in conflict, the target's version stays and the source's is not brought
    replaced: tuple[str, ...] = ()  # the source's version replaced the target's
    trashed: tuple[str, ...] = ()   # the target's went to its trash, for the source's of that name
    renamed: tuple[tuple[str, str], ...] = ()  # (name, new name): the source's came in beside the other

    def details(self) -> str:
        """What a count alone does not say, as sentences after it."""
        parts = [(self.kept, "Kept as they were"), (self.replaced, "Replaced by this version"),
                 (self.trashed, "Moved to the trash, for the one of the same name"),
                 ([f"{old} as '{new}'" for old, new in self.renamed], "Brought in beside the other")]
        return "".join(f" {what}: {', '.join(names)}." for names, what in parts if names)


class _Step(Enum):
    NEW = "new"          # copied, uuid kept
    SKIP = "skip"        # the target's stays (chosen, identical, in its trash, or the same view)
    REPLACE = "replace"  # the target's catalogue takes the source's content
    BESIDE = "beside"    # copied under a new uuid, renamed
    RENAMED = "renamed"  # copied, uuid kept, renamed
    INSTEAD = "instead"  # copied, uuid kept; the target's of that name goes to the trash


@dataclass
class _Plan:
    catalogue: object
    step: _Step
    other: object = None  # the target's catalogue it is in conflict with
    members: list[str] = field(default_factory=list)
    name: str | None = None  # BESIDE and RENAMED: the name it comes in under


# ---- what conflicts ----

def conflicts(target, source) -> list[Conflict]:
    """The catalogues of `source` the person must decide on, before anything is written."""
    places = _places(target)
    names = _names_by_folder(target, source)
    found = []
    for catalogue in source.catalogues():
        other = _held_catalogue(target, catalogue.uuid)
        if other is not None:
            if not other.deleted and _content(source, catalogue) != _content(target, other):
                found.append(_conflict(Kind.SAME_UUID, target, other, source, catalogue, names))
        elif not _same_view(target, catalogue) and _place(catalogue) in places:
            found.append(_conflict(Kind.SAME_NAME, target, places[_place(catalogue)], source, catalogue, names))
    return found


def _names_by_folder(*projects) -> dict[tuple[str, ...], frozenset[str]]:
    places = [_place(c) for project in projects for c in project.catalogues()]
    return {folder: frozenset(name for name, f in places if f == folder) for _, folder in places}


def _conflict(kind: Kind, target, other, source, catalogue, names: dict) -> Conflict:
    mine, theirs = _event_contents(source, catalogue), _event_contents(target, other)
    differing = sum(mine[u] != theirs[u] for u in mine.keys() & theirs.keys())
    folder = tuple(subpath_of(catalogue.attributes))
    return Conflict(kind, folder, _version(source, catalogue, mine, theirs, differing),
                    _version(target, other, theirs, mine, differing), names[folder])


def name_problems(conflicts: list[Conflict], names: Mapping[str, str]) -> dict[str, str]:
    """Why a name typed for a catalogue kept beside the other can't be used, by conflict key; `names`
    holds only the conflicts kept both ways."""
    folders = {c.key: c.folder for c in conflicts}
    typed = [(folders[key], name) for key, name in names.items()]
    return {c.key: problem for c in conflicts if c.key in names
            if (problem := _name_problem(names[c.key], c, typed.count((c.folder, names[c.key])) > 1))}


def _name_problem(name: str, conflict: Conflict, typed_twice: bool) -> str | None:
    if not name.strip():
        return "Type a name."
    if name in conflict.taken:
        return f"'{name}' is already a catalogue in this folder."
    if typed_twice:
        return f"'{name}' is typed for another catalogue of this folder too."
    return None


def _version(project, catalogue, mine: dict, theirs: dict, differing: int) -> Version:
    return Version(catalogue.uuid, catalogue.name, len(mine), len(mine.keys() - theirs.keys()), differing,
                   _newest(project, catalogue, mine))


def _newest(project, catalogue, events: dict) -> datetime | None:
    times = [catalogue.created, *(project.event(u).created for u in events)]
    return max((t for t in times if t is not None), default=None)


def _content(project, catalogue) -> tuple:
    """What tells two versions of one catalogue apart."""
    return (catalogue.name, sorted(catalogue.tags), sorted(catalogue.attributes.items()), catalogue.columns,
            catalogue.rule, _event_contents(project, catalogue))


def _event_contents(project, catalogue) -> dict[str, tuple]:
    uuids = [str(u) for u in catalogue.event_arrays()["uuid"]]
    if not uuids:
        return {}
    arrays = project.event_arrays(uuids, attributes=True)
    return {str(u): (start, stop, sorted(attributes.items()), sorted(tags), confidence)
            for u, start, stop, attributes, tags, confidence in zip(
                arrays["uuid"], arrays["start"], arrays["stop"], arrays["attributes"], arrays["tags"],
                arrays["confidence"])}


# ---- bringing in ----

def bring_into(target, source, label: str, decisions: Mapping[str, Decision] | None = None) -> Brought:
    """Copies into `target` what `source` holds and `target` lacks, and settles each conflict by the
    decision given for it (keyed by the source catalogue's uuid), else by `DEFAULT`; one edit.
    Raises ValueError, writing nothing, when a name typed for one kept both ways can't be used."""
    decided = _decided(conflicts(target, source), decisions or {}, label)
    places = _places(target)
    plans = [_plan(target, c, decided.get(c.uuid), places) for c in source.catalogues()]
    held = set(event_uuids(target, with_trash=True))
    brought = _events_brought(source, plans)
    differing = {u for u in brought & held if _event_content(source, u) != _event_content(target, u)}
    new_events = [u for u in event_uuids(source, with_trash=False) if u in brought and u not in held]
    with target.transaction():
        _copy_attribute_info(target, source)
        _copy_events(target, source, new_events)
        renamed_copies = {u: _copy_event(target, source.event(u), keep_uuid=False)
                          for u in _members_of(plans, _Step.BESIDE) & differing}
        for plan in plans:
            _apply(target, source, plan, differing, renamed_copies)
    return _summary(plans, len(new_events) + len(renamed_copies))


def _decided(found: list[Conflict], decisions: Mapping[str, Decision], label: str) -> dict[str, tuple]:
    """(kind, choice, name) by conflict key, every name given."""
    chosen = {c.key: decisions.get(c.key, Decision(DEFAULT[c.kind])) for c in found}
    names = {c.key: chosen[c.key].name or c.renamed(label) for c in found if chosen[c.key].choice is Choice.BOTH}
    if problems := name_problems(found, names):
        raise ValueError("; ".join(problems.values()))
    return {c.key: (c.kind, chosen[c.key].choice, names.get(c.key)) for c in found}


def _plan(target, catalogue, decided, places: dict) -> _Plan:
    members = _members(catalogue)
    if decided is None:
        held = _held_catalogue(target, catalogue.uuid) is not None
        step = _Step.SKIP if held or _same_view(target, catalogue) else _Step.NEW
        return _Plan(catalogue, step, members=members)
    kind, choice, name = decided
    other = _held_catalogue(target, catalogue.uuid) if kind is Kind.SAME_UUID else places[_place(catalogue)]
    return _Plan(catalogue, STEPS[(kind, choice)], other, members, name)


STEPS = {(Kind.SAME_UUID, Choice.TARGET): _Step.SKIP, (Kind.SAME_UUID, Choice.SOURCE): _Step.REPLACE,
         (Kind.SAME_UUID, Choice.BOTH): _Step.BESIDE, (Kind.SAME_NAME, Choice.TARGET): _Step.SKIP,
         (Kind.SAME_NAME, Choice.SOURCE): _Step.INSTEAD, (Kind.SAME_NAME, Choice.BOTH): _Step.RENAMED}


def _events_brought(source, plans: list[_Plan]) -> set[str]:
    """The members of the catalogues brought, and the events no catalogue lists: an event only a
    catalogue left behind lists stays behind with it."""
    listed = {u for plan in plans for u in plan.members}
    unlisted = set(event_uuids(source, with_trash=False)) - listed
    return unlisted | {u for plan in plans if plan.step is not _Step.SKIP for u in plan.members}


def _members_of(plans: list[_Plan], step: _Step) -> set[str]:
    return {u for plan in plans if plan.step is step for u in plan.members}


def _apply(target, source, plan: _Plan, differing: set[str], renamed_copies: dict) -> None:
    catalogue, step = plan.catalogue, plan.step
    if step is _Step.SKIP:
        return
    if step is _Step.REPLACE:
        return _replace(target, source, plan, differing)
    if step is _Step.INSTEAD:
        plan.other.delete()
    members = [renamed_copies.get(u, u) for u in plan.members] if step is _Step.BESIDE else plan.members
    _copy_catalogue(target, catalogue, plan.name or catalogue.name,
                    None if step is _Step.BESIDE else catalogue.uuid, members)


def _replace(target, source, plan: _Plan, differing: set[str]) -> None:
    """The target's catalogue takes the source's content, as new edits: not dropped at random."""
    held, catalogue = plan.other, plan.catalogue
    for uuid in set(plan.members) & differing:
        _overwrite_event(target.event(uuid), source.event(uuid))
    held.name, held.tags, held.columns, held.rule = catalogue.name, catalogue.tags, catalogue.columns, catalogue.rule
    stale = [k for k in held.attributes if k not in catalogue.attributes]
    if stale:
        held.remove_attributes(stale)
    held.set_attributes(**catalogue.attributes)
    if catalogue.rule is None:
        now, wanted = set(_members(held)), set(plan.members)
        held.remove_events([u for u in now if u not in wanted])
        held.add_events([u for u in plan.members if u not in now])


def _overwrite_event(event, source_event) -> None:
    event.range = source_event.range
    event.tags, event.products = source_event.tags, source_event.products
    for name in SETTABLE_EVENT_FIELDS:
        setattr(event, name, getattr(source_event, name))
    stale = [k for k in event.attributes if k not in source_event.attributes]
    if stale:
        event.remove_attributes(stale)
    event.set_attributes(**source_event.attributes)


def _summary(plans: list[_Plan], events: int) -> Brought:
    def names(*steps):
        return tuple(p.catalogue.name for p in plans if p.step in steps)
    return Brought(catalogues=len(names(_Step.NEW, _Step.BESIDE, _Step.RENAMED, _Step.INSTEAD)), events=events,
                   kept=tuple(p.catalogue.name for p in plans if p.step is _Step.SKIP and p.other is not None),
                   replaced=names(_Step.REPLACE), trashed=names(_Step.INSTEAD),
                   renamed=tuple((p.catalogue.name, p.name) for p in plans
                                 if p.step in (_Step.BESIDE, _Step.RENAMED)))


# ---- reading and copying objects ----

def event_uuids(project, with_trash: bool) -> list[str]:
    uuids = [str(u) for u in project.preview(ALL)["uuid"]]
    return uuids + [e.uuid for e in project.trash()] if with_trash else uuids


def _event_content(project, uuid: str) -> tuple:
    event = project.event(uuid)
    return (event.range, event.attributes, event.tags, event.products,
            *(getattr(event, name) for name in SETTABLE_EVENT_FIELDS))


def _place(catalogue) -> tuple[str, tuple[str, ...]]:
    return catalogue.name, tuple(subpath_of(catalogue.attributes))


def _places(project) -> dict:
    return {_place(c): c for c in project.catalogues()}


def _same_view(target, catalogue) -> bool:
    """A smart catalogue the target has already, same name and rule ("Not in any catalogue")."""
    return catalogue.rule is not None and any(c.name == catalogue.name and c.rule == catalogue.rule
                                              for c in target.catalogues())


def _held_catalogue(target, uuid: str):
    """Trashed ones too: `catalogues()` leaves them out."""
    try:
        return target.catalogue(uuid)
    except LookupError:
        return None


def _members(catalogue) -> list[str]:
    """A smart catalogue's members follow from its rule: none are listed."""
    if catalogue.rule is not None:
        return []
    return [str(u) for u in catalogue.event_arrays()["uuid"]]


def _copy_attribute_info(target, source) -> None:
    known = target.attribute_types()
    for key, info in source.attribute_types().items():
        if key not in known:
            target.set_attribute_info(key, **info)


def _copy_events(target, source, uuids: list[str]) -> None:
    for uuid in uuids:
        _copy_event(target, source.event(uuid), keep_uuid=True, origins_from=source)


def _copy_event(target, event, keep_uuid: bool, origins_from=None) -> str:
    if origins_from is not None and event.origin is not None:
        _copy_origin(target, origins_from, event.origin)
    made = target.create_event(event.start, event.stop, uuid=event.uuid if keep_uuid else None,
                               origin=event.origin if origins_from is not None else None,
                               tags=list(event.tags), products=list(event.products),
                               **{f: getattr(event, f) for f in EVENT_FIELDS})
    return made.uuid


def _copy_origin(target, source, origin: str) -> None:
    try:
        target.origin(origin)
    except LookupError:
        target.create_origin(**source.origin(origin))


def _copy_catalogue(target, catalogue, name: str, uuid: str | None, members: list[str]) -> None:
    copy = target.create_catalogue(name, author=catalogue.author, uuid=uuid, tags=list(catalogue.tags),
                                   attributes=catalogue.attributes, columns=catalogue.columns, events=members)
    if catalogue.rule is not None:
        copy.rule = catalogue.rule
    if catalogue.shape_axis is not None:
        copy.shape_axis = catalogue.shape_axis
