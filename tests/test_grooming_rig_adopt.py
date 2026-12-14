"""W8 F1: a scene that lost its copy of the rig record (an undo after Publish, the scene reopened as last saved) takes
the last publish's record back (`rig.adoption`), so P2 never locks Publish for good and names never change."""

from __future__ import annotations

from tests.test_grooming_rig import UNIT, lock, publish
from tools.fx.grooming import model, rig


def _locks(*pairs):
    return [(i, n) for i, n in pairs]


def _v1():
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b", x=-0.08), lock(3, "hair_c", x=0.0)])
    return rig.from_json(rig.to_json(v1))      # as last_rig_map reads it


def test_no_copy_and_every_lock_found_is_taken_by_itself():
    v1 = _v1()
    a = rig.adoption(None, [], v1, _locks((1, "hair_a"), (2, "hair_b"), (3, "hair_c"), (4, "hair_new")))
    assert a is not None and a.auto and a.version == "v001"
    assert a.record == v1 and a.record is not v1                         # P2 compares byte for byte
    assert rig.publish_refusal(a.record, v1) == ""
    assert "v001's bone names" in a.done_text() and "no lock" not in a.done_text()


def test_taken_record_publishes_the_same_names_and_sides():
    v1 = _v1()
    a = rig.adoption(None, [], v1, _locks((1, "hair_a"), (2, "hair_b"), (3, "hair_c")))
    v2, summary = publish(a.record, [lock(1, "hair_a"), lock(2, "hair_b", x=-0.08), lock(3, "hair_c", x=0.0)],
                          version="v002")
    for e in v1.locks:
        assert (v2.entry(e.lock_id).name, v2.entry(e.lock_id).side, v2.entry(e.lock_id).joints) == \
            (e.name, e.side, e.joints)
    assert not summary.new and len(summary.frozen) == 3


def test_an_older_copy_takes_the_newer_publish():
    v1 = _v1()
    v2, _ = publish(v1, [lock(1, "hair_a"), lock(2, "hair_b", x=-0.08)], version="v002")     # hair_c gone at v002
    v2 = rig.from_json(rig.to_json(v2))
    a = rig.adoption(v1, [], v2, _locks((1, "hair_a"), (2, "hair_b"), (3, "hair_c")))
    assert a is not None and a.auto and a.record == v2                 # a gone chain needs no lock


def test_nothing_to_take():
    v1 = _v1()
    assert rig.adoption(None, [], None, _locks((1, "hair_a"))) is None
    assert rig.adoption(v1, [], v1, _locks((1, "hair_a"))) is None
    v2, _ = publish(v1, [lock(1, "hair_a")], version="v002")
    assert rig.adoption(v2, [], v1, _locks((1, "hair_a"))) is None      # the copy is ahead: P2's refusal stays
    other = rig.from_json(rig.to_json(v1))
    other.entry(1).name = "hair_z"
    assert rig.adoption(other, [], v1, _locks((1, "hair_a"))) is None   # same version, differs: P2's refusal stays
    odd = rig.from_json(rig.to_json(v1))
    odd.version = "draft"
    assert rig.adoption(odd, [], v1, _locks((1, "hair_a"))) is None


def test_a_missing_lock_asks_and_names_it():
    v1 = _v1()
    a = rig.adoption(None, [], v1, _locks((1, "hair_a"), (3, "hair_c")))
    assert a is not None and not a.auto and a.missing == ["hair_b"]
    assert "hair_b" in a.ask_text() and "Use v001's bone names" in a.ask_text()
    assert "hair_b" in a.done_text() and "go at the next publish" in a.done_text()
    # taken by hand: the missing lock's chain is gone at the next publish, the others keep their names
    v2, summary = publish(a.record, [lock(1, "hair_a"), lock(3, "hair_c", x=0.0)], version="v002")
    assert [n for _, n in summary.gone] == ["hair_b"] and v2.entry(2).gone
    assert v2.entry(1).name == v1.entry(1).name and v2.entry(3).side == v1.entry(3).side


def test_a_lock_id_under_another_name_asks():
    v1 = _v1()
    a = rig.adoption(None, [], v1, _locks((1, "hair_a"), (2, "hair_x"), (3, "hair_c")))
    assert a is not None and not a.auto and a.renamed == [("hair_b", "hair_x")] and not a.missing
    assert "hair_b now hair_x" in a.ask_text()


def test_pending_renames_the_record_already_holds_are_dropped():
    v1 = _v1()
    p = rig.rename_bones(v1, [], lock(1, "hair_tail"), centre_x=0.0, unit_cm=UNIT)
    v2, _ = publish(v1, [lock(1, "hair_tail"), lock(2, "hair_b", x=-0.08), lock(3, "hair_c", x=0.0)],
                    version="v002", pending=p)
    v2 = rig.from_json(rig.to_json(v2))
    keep = model.RigPending(2, "hair_q", v1.entry(2).side)
    a = rig.adoption(v1, list(p) + [keep], v2, _locks((1, "hair_tail"), (2, "hair_b"), (3, "hair_c")))
    assert a is not None and a.auto and a.pending == [keep]
