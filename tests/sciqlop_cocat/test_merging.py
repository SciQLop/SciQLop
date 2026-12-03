"""One project's catalogues brought into another: nothing either side holds is lost or reverted."""
import uuid

import cocat_rs
import pytest

from SciQLop.plugins.sciqlop_cocat.convert import SUBPATH_ATTR
from SciQLop.plugins.sciqlop_cocat.merging import bring_into
from SciQLop.plugins.sciqlop_cocat.tscat_import import NOT_IN_ANY_CATALOGUE, UNLISTED_RULE

START, STOP, LATER = "2021-03-01T00:00:00", "2021-03-01T01:00:00", "2021-03-01T05:00:00"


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


def test_what_the_target_lacks_comes_across_with_its_fields(project):
    source, target = project(), project()
    event = source.create_event(START, STOP, author="me", tags=["x"], attributes={"n": 1.5}, confidence=0.3,
                                comment="seen twice")
    source.set_attribute_info("n", unit="nT")
    catalogue = source.create_catalogue("Shocks", attributes={SUBPATH_ATTR: "MMS"}, events=[event], columns=["n"])
    smart = source.create_smart_catalogue("Strong", "n > 1")

    brought = bring_into(target, source, "from this computer")

    copied = target.event(event.uuid)
    assert (copied.start, copied.stop, copied.author, copied.tags, copied.attributes, copied.confidence,
            copied.comment) == (event.start, event.stop, "me", {"x"}, {"n": 1.5}, 0.3, "seen twice")
    assert target.attribute_types()["n"]["unit"] == "nT"
    shocks = target.catalogue(catalogue.uuid)
    assert (shocks.name, shocks.attributes, shocks.columns, members(shocks)) == (
        "Shocks", {SUBPATH_ATTR: "MMS"}, ["n"], {event.uuid})
    assert target.catalogue(smart.uuid).rule == smart.rule
    assert (brought.catalogues, brought.events, brought.kept) == (2, 1, 0)


def _same_objects_in_two_projects(project):
    """What a tscat import on two computers makes: the same uuids, written apart."""
    target, source = project(), project()
    event, dropped = str(uuid.uuid4()), str(uuid.uuid4())
    catalogue = str(uuid.uuid4())
    for p in (target, source):
        made = [p.create_event(START, STOP, uuid=u) for u in (event, dropped)]
        p.create_catalogue("Shocks", uuid=catalogue, events=made)
    return target, source, catalogue, event, dropped


def test_the_target_keeps_its_own_version_of_what_both_hold(project):
    target, source, catalogue, event, dropped = _same_objects_in_two_projects(project)
    target.catalogue(catalogue).name = "Shocks, checked"
    target.event(event).stop = LATER
    target.catalogue(catalogue).remove_events([dropped])
    added_online = target.create_event(START, STOP).uuid
    target.catalogue(catalogue).add_events([added_online])

    brought = bring_into(target, source, "from this computer")

    kept = target.catalogue(catalogue)
    assert kept.name == "Shocks, checked"
    assert target.event(event).stop.hour == 5
    assert members(kept) == {event, added_online}  # what was taken out online stays out
    assert (brought.catalogues, brought.events, brought.kept) == (0, 0, 3)


def test_events_new_to_the_target_join_the_catalogue_both_hold(project):
    target, source, catalogue, event, dropped = _same_objects_in_two_projects(project)
    new_here = source.create_event(START, STOP)
    source.catalogue(catalogue).add_events([new_here])

    brought = bring_into(target, source, "from this computer")

    assert members(target.catalogue(catalogue)) == {event, dropped, new_here.uuid}
    assert (brought.catalogues, brought.events) == (0, 1)


def test_a_catalogue_named_as_one_of_the_target_is_renamed(project):
    target, source = project(), project()
    target.create_catalogue("Shocks", attributes={SUBPATH_ATTR: "MMS"})
    source.create_catalogue("Shocks", attributes={SUBPATH_ATTR: "MMS"})
    source.create_catalogue("Shocks")  # another folder: no clash

    brought = bring_into(target, source, "from this computer")

    assert names(target) == ["Shocks", "Shocks", "Shocks (from this computer)"]
    assert brought.renamed == ("Shocks",)


def test_the_same_view_is_not_made_twice(project):
    target, source = project(), project()
    for p in (target, source):
        p.create_catalogue(NOT_IN_ANY_CATALOGUE).rule = UNLISTED_RULE

    bring_into(target, source, "from this computer")

    assert names(target) == [NOT_IN_ANY_CATALOGUE]


def test_a_catalogue_in_the_target_s_trash_is_left_there(project):
    target, source = project(), project()
    trashed = target.create_catalogue("Shocks")
    source.create_catalogue("Shocks", uuid=trashed.uuid)
    trashed.delete()

    brought = bring_into(target, source, "from this computer")

    assert names(target) == [] and target.catalogue(trashed.uuid).deleted
    assert brought.kept == 1
