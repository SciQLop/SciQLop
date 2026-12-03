"""One project's catalogues brought into another, object by object, so that neither side loses work.

Not cocat-rs's `Project.merge`: it applies the other project's history as it is. When both projects
made an object with the same uuid on their own (the same tscat catalogue imported on two computers),
the two versions are concurrent and the CRDT keeps one whole: the other side's name, times and
members are gone, and which side loses is down to chance. Here the target keeps its own version of
whatever it already holds, and only what it lacks is written, as new edits of the target.

simplify: comments, links, trashed objects and a catalogue's copy history are not brought, fine for
the projects SciQLop moves (tscat imports, work done signed out); and each new event is one call
(~60 us: 116 000 events take 7 s, on the GUI thread, once). A conflict-safe merge in cocat-rs would
do it natively and carry everything: it would replace this module."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .convert import subpath_of

ALL = {"all": True}
EVENT_FIELDS = ("author", "created", "status", "confidence", "start_err", "stop_err", "shape", "source_id",
                "comment", "attributes")


class Outcome(Enum):
    NEW = "new"
    RENAMED = "renamed"     # new, beside a catalogue of the same name in the same folder
    KEPT = "kept"           # the target holds it already: its version stays
    SAME_VIEW = "same view"  # a smart catalogue the target has already, same name and rule


@dataclass(frozen=True)
class Brought:
    catalogues: int = 0            # new to the target
    events: int = 0                # new to the target
    kept: int = 0                  # held by both: the target's version stays
    renamed: tuple[str, ...] = ()  # catalogues named '… (label)' beside one of the same name

    def details(self, label: str) -> str:
        """What a count alone does not say, as sentences after it."""
        text = f" Already there, kept as they were: {self.kept} catalogue(s) or event(s)." if self.kept else ""
        if self.renamed:
            text += f" Named '… ({label})' beside a catalogue of the same name: {', '.join(self.renamed)}."
        return text


def bring_into(target, source, label: str) -> Brought:
    """Copies into `target` what `source` holds and `target` lacks, as one edit. `label` names a
    copy that would sit beside a catalogue of the same name."""
    held = set(event_uuids(target, with_trash=True))
    theirs = event_uuids(source, with_trash=False)
    new_events = [uuid for uuid in theirs if uuid not in held]
    taken = {_place(c) for c in target.catalogues()}
    catalogues = source.catalogues()
    with target.transaction():
        _copy_attribute_info(target, source)
        _copy_events(target, source, new_events)
        outcomes = [_bring_catalogue(target, c, set(new_events), held | set(new_events), taken, label)
                    for c in catalogues]
    return Brought(
        catalogues=sum(o in (Outcome.NEW, Outcome.RENAMED) for o in outcomes),
        events=len(new_events),
        kept=outcomes.count(Outcome.KEPT) + len(theirs) - len(new_events),
        renamed=tuple(c.name for c, o in zip(catalogues, outcomes) if o is Outcome.RENAMED))


def event_uuids(project, with_trash: bool) -> list[str]:
    uuids = [str(u) for u in project.preview(ALL)["uuid"]]
    return uuids + [e.uuid for e in project.trash()] if with_trash else uuids


def _place(catalogue) -> tuple[str, tuple[str, ...]]:
    return catalogue.name, tuple(subpath_of(catalogue.attributes))


def _copy_attribute_info(target, source) -> None:
    known = target.attribute_types()
    for key, info in source.attribute_types().items():
        if key not in known:
            target.set_attribute_info(key, **info)


def _copy_events(target, source, uuids: list[str]) -> None:
    origins = set()
    for uuid in uuids:
        event = source.event(uuid)
        if event.origin is not None and event.origin not in origins:
            origins.add(_copy_origin(target, source, event.origin))
        target.create_event(event.start, event.stop, uuid=uuid, origin=event.origin, tags=list(event.tags),
                            products=list(event.products), **{f: getattr(event, f) for f in EVENT_FIELDS})


def _copy_origin(target, source, origin: str) -> str:
    try:
        target.origin(origin)
    except LookupError:
        target.create_origin(**source.origin(origin))
    return origin


def _held_catalogue(target, uuid: str):
    """Trashed ones too: `catalogues()` leaves them out."""
    try:
        return target.catalogue(uuid)
    except LookupError:
        return None


def _bring_catalogue(target, catalogue, new_events: set[str], present: set[str], taken: set, label: str) -> Outcome:
    held = _held_catalogue(target, catalogue.uuid)
    if held is not None:
        _add_new_members(held, catalogue, new_events)
        return Outcome.KEPT
    if catalogue.rule is not None and any(c.name == catalogue.name and c.rule == catalogue.rule
                                          for c in target.catalogues()):
        return Outcome.SAME_VIEW
    renamed = _place(catalogue) in taken
    copy = target.create_catalogue(f"{catalogue.name} ({label})" if renamed else catalogue.name,
                                   author=catalogue.author, uuid=catalogue.uuid, tags=list(catalogue.tags),
                                   attributes=catalogue.attributes, columns=catalogue.columns,
                                   events=[u for u in _members(catalogue) if u in present])
    if catalogue.rule is not None:
        copy.rule = catalogue.rule
    if catalogue.shape_axis is not None:
        copy.shape_axis = catalogue.shape_axis
    return Outcome.RENAMED if renamed else Outcome.NEW


def _add_new_members(held, catalogue, new_events: set[str]) -> None:
    """Only events the target did not know: one it knows and the catalogue lacks was taken out there."""
    if held.deleted:
        return
    added = [u for u in _members(catalogue) if u in new_events]
    if added:
        held.add_events(added)


def _members(catalogue) -> list[str]:
    """A smart catalogue's members follow from its rule: none are listed."""
    if catalogue.rule is not None:
        return []
    return [str(u) for u in catalogue.event_arrays()["uuid"]]
