"""One project's catalogues brought into another: what one side holds comes in, conflicts are listed with
a summary of both sides, and each is settled by the person's choice. No Qt."""
import uuid

import cocat_rs
import pytest

from SciQLop.plugins.sciqlop_cocat.convert import SUBPATH_ATTR
from SciQLop.plugins.sciqlop_cocat.merging import Choice, Decision, Kind, bring_into, conflicts, name_problems
from SciQLop.plugins.sciqlop_cocat.tscat_import import NOT_IN_ANY_CATALOGUE, UNLISTED_RULE

START, STOP, LATER = "2021-03-01T00:00:00", "2021-03-01T01:00:00", "2021-03-01T05:00:00"
HERE = "from this computer"


@pytest.fixture
def project(tmp_path):
    made = []

    def project():
        made.append(cocat_rs.Project.open(str(tmp_path), str(uuid.uuid4())))
        return made[-1]

    yield project
    for p in made:
        p.close()


def names(project) -> list[str]:
    return sorted(c.name for c in project.catalogues())


def members(catalogue) -> set[str]:
    return {e.uuid for e in catalogue.events}


def stop_hour(project, event: str) -> int:
    return project.event(event).stop.hour


def all_events(project) -> set[str]:
    return {str(u) for u in project.preview({"all": True})["uuid"]}


# ---- one side only ----

def test_what_the_target_lacks_comes_across_with_its_fields(project):
    source, target = project(), project()
    event = source.create_event(START, STOP, author="me", tags=["x"], attributes={"n": 1.5}, confidence=0.3,
                                comment="seen twice")
    source.set_attribute_info("n", unit="nT")
    catalogue = source.create_catalogue("Shocks", attributes={SUBPATH_ATTR: "MMS"}, events=[event], columns=["n"])
    smart = source.create_smart_catalogue("Strong", "n > 1")

    assert conflicts(target, source) == []
    brought = bring_into(target, source, HERE)

    copied = target.event(event.uuid)
    assert (copied.start, copied.stop, copied.author, copied.tags, copied.attributes, copied.confidence,
            copied.comment) == (event.start, event.stop, "me", {"x"}, {"n": 1.5}, 0.3, "seen twice")
    assert target.attribute_types()["n"]["unit"] == "nT"
    shocks = target.catalogue(catalogue.uuid)
    assert (shocks.name, shocks.attributes, shocks.columns, members(shocks)) == (
        "Shocks", {SUBPATH_ATTR: "MMS"}, ["n"], {event.uuid})
    assert target.catalogue(smart.uuid).rule == smart.rule
    assert (brought.catalogues, brought.events, brought.kept) == (2, 1, ())


def test_the_same_view_is_not_made_twice(project):
    target, source = project(), project()
    for p in (target, source):
        p.create_catalogue(NOT_IN_ANY_CATALOGUE).rule = UNLISTED_RULE

    assert conflicts(target, source) == []
    bring_into(target, source, HERE)

    assert names(target) == [NOT_IN_ANY_CATALOGUE]


def test_a_catalogue_in_the_target_s_trash_is_left_there(project):
    target, source = project(), project()
    trashed = target.create_catalogue("Shocks")
    source.create_catalogue("Shocks", uuid=trashed.uuid)
    trashed.delete()

    assert conflicts(target, source) == []
    bring_into(target, source, HERE)

    assert names(target) == [] and target.catalogue(trashed.uuid).deleted


# ---- same uuid ----

def _same_objects_in_two_projects(project):
    """What a tscat import on two computers makes: the same uuids, written apart."""
    target, source = project(), project()
    event, dropped, catalogue = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    for p in (target, source):
        made = [p.create_event(START, STOP, uuid=u) for u in (event, dropped)]
        p.create_catalogue("Shocks", uuid=catalogue, events=made)
    return target, source, catalogue, event, dropped


def test_the_same_catalogue_unchanged_on_both_sides_is_no_conflict(project):
    target, source, catalogue, _, _ = _same_objects_in_two_projects(project)

    assert conflicts(target, source) == []
    brought = bring_into(target, source, HERE)

    assert names(target) == ["Shocks"] and brought.catalogues == brought.events == 0


@pytest.fixture
def changed_on_both_sides(project):
    """Online: renamed, one event moved later, one taken out, one added. Here: one event added."""
    target, source, catalogue, event, dropped = _same_objects_in_two_projects(project)
    target.catalogue(catalogue).name = "Shocks, checked"
    target.event(event).stop = LATER
    target.catalogue(catalogue).remove_events([dropped])
    added_online = target.create_event(START, STOP).uuid
    target.catalogue(catalogue).add_events([added_online])
    added_here = source.create_event(START, STOP).uuid
    source.catalogue(catalogue).add_events([added_here])
    return target, source, catalogue, event, dropped, added_online, added_here


def test_a_catalogue_changed_on_both_sides_is_a_conflict_with_both_summaries(changed_on_both_sides):
    target, source, catalogue, *_ = changed_on_both_sides

    [conflict] = conflicts(target, source)

    assert conflict.kind is Kind.SAME_UUID and conflict.key == catalogue
    here, there = conflict.source, conflict.target
    assert (here.name, here.events, here.only_here, here.differing) == ("Shocks", 3, 2, 1)
    assert (there.name, there.events, there.only_here, there.differing) == ("Shocks, checked", 2, 1, 1)
    assert here.changed is not None and there.changed is not None and not there.changed_exact


def test_keeping_the_account_s_version_brings_nothing_of_this_one(changed_on_both_sides):
    target, source, catalogue, event, dropped, added_online, added_here = changed_on_both_sides

    brought = bring_into(target, source, HERE, {catalogue: Decision(Choice.TARGET)})

    kept = target.catalogue(catalogue)
    assert (kept.name, members(kept), stop_hour(target, event)) == ("Shocks, checked", {event, added_online}, 5)
    assert added_here not in all_events(target)  # only that catalogue listed it
    assert brought.kept == ("Shocks",) and brought.events == 0


def test_keeping_this_computer_s_version_replaces_the_account_s(changed_on_both_sides):
    target, source, catalogue, event, dropped, added_online, added_here = changed_on_both_sides

    brought = bring_into(target, source, HERE, {catalogue: Decision(Choice.SOURCE)})

    replaced = target.catalogue(catalogue)
    assert (replaced.name, members(replaced), stop_hour(target, event)) == (
        "Shocks", {event, dropped, added_here}, 1)
    assert names(target) == ["Shocks"] and brought.replaced == ("Shocks",)


def test_keeping_both_puts_this_computer_s_version_beside_under_new_uuids(changed_on_both_sides):
    target, source, catalogue, event, dropped, added_online, added_here = changed_on_both_sides

    brought = bring_into(target, source, HERE, {catalogue: Decision(Choice.BOTH)})

    assert names(target) == ["Shocks (from this computer)", "Shocks, checked"]
    assert members(target.catalogue(catalogue)) == {event, added_online} and stop_hour(target, event) == 5
    beside = next(c for c in target.catalogues() if c.name == "Shocks (from this computer)")
    assert beside.uuid != catalogue
    copies = members(beside) - {dropped, added_here}
    assert len(copies) == 1 and copies != {event}  # the event that differs is copied, not shared
    assert stop_hour(target, copies.pop()) == 1
    assert brought.renamed == (("Shocks", "Shocks (from this computer)"),)
    assert brought.catalogues == 1


# ---- same name, another uuid ----

@pytest.fixture
def same_name(project):
    target, source = project(), project()
    theirs = target.create_catalogue("Shocks", attributes={SUBPATH_ATTR: "MMS"},
                                     events=[target.create_event(START, STOP)])
    mine_only = source.create_event(START, LATER)
    mine = source.create_catalogue("Shocks", attributes={SUBPATH_ATTR: "MMS"}, events=[mine_only])
    source.create_catalogue("Shocks")  # another folder: no conflict
    return target, source, theirs.uuid, mine.uuid, mine_only.uuid


def test_two_catalogues_of_one_name_in_one_folder_are_a_conflict(same_name):
    target, source, theirs, mine, _ = same_name

    [conflict] = conflicts(target, source)

    assert (conflict.kind, conflict.folder, conflict.source.uuid, conflict.target.uuid) == (
        Kind.SAME_NAME, ("MMS",), mine, theirs)
    assert (conflict.source.events, conflict.source.only_here, conflict.target.only_here) == (1, 1, 1)


def test_same_name_kept_both_by_default_with_this_one_renamed(same_name):
    target, source, theirs, mine, _ = same_name

    brought = bring_into(target, source, HERE)

    assert names(target) == ["Shocks", "Shocks", "Shocks (from this computer)"]
    assert target.catalogue(mine).name == "Shocks (from this computer)"
    assert brought.renamed == (("Shocks", "Shocks (from this computer)"),)


def test_same_name_keeping_the_account_s_leaves_this_one_behind(same_name):
    target, source, theirs, mine, mine_only = same_name

    bring_into(target, source, HERE, {mine: Decision(Choice.TARGET)})

    assert names(target) == ["Shocks", "Shocks"]
    assert mine_only not in all_events(target)


def test_same_name_keeping_this_one_puts_the_account_s_in_its_trash(same_name):
    target, source, theirs, mine, mine_only = same_name

    brought = bring_into(target, source, HERE, {mine: Decision(Choice.SOURCE)})

    assert target.catalogue(theirs).deleted and not target.catalogue(mine).deleted
    assert members(target.catalogue(mine)) == {mine_only} and brought.trashed == ("Shocks",)


# ---- the name of the one kept beside ----

def test_keeping_both_under_a_typed_name(changed_on_both_sides):
    target, source, catalogue, *_ = changed_on_both_sides

    brought = bring_into(target, source, HERE, {catalogue: Decision(Choice.BOTH, "Shocks, laptop")})

    assert names(target) == ["Shocks, checked", "Shocks, laptop"]
    assert brought.renamed == (("Shocks", "Shocks, laptop"),)
    assert "Shocks as 'Shocks, laptop'" in brought.details()


def test_same_name_kept_both_under_a_typed_name_keeps_its_uuid(same_name):
    target, source, theirs, mine, _ = same_name

    bring_into(target, source, HERE, {mine: Decision(Choice.BOTH, "Shocks 2021")})

    assert target.catalogue(mine).name == "Shocks 2021" and names(target) == ["Shocks", "Shocks", "Shocks 2021"]


def test_the_names_in_the_folder_on_either_side_are_taken(same_name):
    target, source, theirs, mine, _ = same_name
    target.create_catalogue("Online only", attributes={SUBPATH_ATTR: "MMS"})
    source.create_catalogue("Here only", attributes={SUBPATH_ATTR: "MMS"})
    source.create_catalogue("Elsewhere")

    [conflict] = conflicts(target, source)

    assert conflict.taken == {"Shocks", "Online only", "Here only"}


def test_a_typed_name_must_be_new_to_the_folder_and_typed_once(changed_on_both_sides, same_name):
    found = [*conflicts(*changed_on_both_sides[:2]), *conflicts(*same_name[:2])]
    one, other = (c.key for c in found)
    from dataclasses import replace
    found = [replace(c, folder=("MMS",)) for c in found]

    assert name_problems(found, {one: "Shocks 2021", other: "Shocks 2022"}) == {}
    assert set(name_problems(found, {one: "  "})) == {one}
    assert "already" in name_problems(found, {other: "Shocks"})[other]
    assert set(name_problems(found, {one: "Same", other: "Same"})) == {one, other}
    assert name_problems(found, {one: "Same"}) == {}  # the other is not kept both ways


def test_a_name_that_can_t_be_used_writes_nothing(same_name):
    target, source, theirs, mine, _ = same_name

    with pytest.raises(ValueError, match="already"):
        bring_into(target, source, HERE, {mine: Decision(Choice.BOTH, "Shocks")})

    assert names(target) == ["Shocks"]
