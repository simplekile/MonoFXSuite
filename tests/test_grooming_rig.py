"""v0.4 W3, the pure part of the hair rig (`tools/fx/grooming/rig.py`; docs/plans/grooming_v0_4.md 5.3, 7 item 5).

Scene units are metres here (unit_cm 100), as Helen. The character faces +Z, its left is +X."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from tools.fx.grooming import rig

UNIT = 100.0                     # cm a scene unit
OUT = (0.0, 0.0, 1.0)            # the scalp normal at the roots of the test locks


def guide(x=0.05, length_cm=40.0, n=48, bend=0.0, y=1.7, z=0.08):
    """A guide hanging down from (x, y, z), `length_cm` long; `bend` radians of arc toward +Z."""
    L = length_cm / UNIT
    if not bend:
        return [(x, y - L * i / (n - 1), z) for i in range(n)]
    r = L / bend
    return [(x, y - r * math.sin(bend * i / (n - 1)), z + r * (1 - math.cos(bend * i / (n - 1)))) for i in range(n)]


def lock(lock_id, name, group="hair_bang", length_cm=40.0, x=0.05, **kw):
    pts = kw.pop("pts", None) or guide(x=x, length_cm=length_cm, bend=kw.pop("bend", 0.0))
    depth = kw.pop("depth", None) or [OUT] * len(pts)
    kw.setdefault("group_name", group)
    kw.setdefault("slot", lock_id)
    return rig.LockGuide(lock_id=lock_id, name=name, group=group, guide=pts, depth=depth, outward=OUT, **kw)


def publish(prev, locks, version="v001", **kw):
    kw.setdefault("unit_cm", UNIT)
    kw.setdefault("centre_x", 0.0)
    kw.setdefault("root", (0.0, 1.65, 0.0))
    return rig.next_record(prev, locks, version=version, **kw)


def names(record, lock_id):
    b = record.entry(lock_id).bones()
    return b["control"], b["deform"], b["end"]


def joints_of(record, lock_id):
    return record.entry(lock_id).rest_points()


def z_of(record, lock_id):
    return record.entry(lock_id).zaxis_rows()


def arc_of(points):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(np.asarray(points), axis=0), axis=1))])


def on_guide_cm(joints, pts):
    """The farthest a joint lies (cm) from where equal arc length on `pts` puts it, checked on its own."""
    P, S = np.asarray(pts, float), arc_of(pts)
    want = np.stack([np.interp(np.linspace(0, S[-1], len(joints)), S, P[:, i]) for i in range(3)], axis=1)
    return float(np.linalg.norm(np.asarray(joints) - want, axis=1).max()) * UNIT


# ---- names, sides, counts ----

def test_names_are_arp_two_layers_with_an_end_joint():
    rec, _ = publish(None, [lock(1, "hair_bang_05", length_cm=24.0)])
    controls, deform, end = names(rec, 1)
    assert deform == ["hair_bang_05_01.l", "hair_bang_05_02.l", "hair_bang_05_03.l", "hair_bang_05_04.l"]
    assert controls == ["c_" + n for n in deform]
    assert end == "hair_bang_05_end.l"


def test_a_lock_name_without_hair_gets_it_in_front():
    assert rig.bone_base("fringe_01") == "hair_fringe_01"
    assert rig.bone_base("hair_back_02") == "hair_back_02"


def test_characters_a_bone_name_cannot_hold_become_underscores():
    assert rig.bone_base("hair tóc.03") == "hair_t_c_03"


@pytest.mark.parametrize("x_cm, side", [(5.0, "l"), (-5.0, "r"), (0.0, "x"), (3.0, "x"), (-3.0, "x"),
                                        (3.01, "l"), (-3.01, "r")])
def test_side_by_x_against_the_centre_plane_with_a_6_cm_band(x_cm, side):
    assert rig.side_of((x_cm + 200.0) / UNIT, centre_x=2.0, unit_cm=UNIT) == side


def test_auto_side_reads_the_tip_not_the_root():
    # a fringe lock: root on the parting at the centre, falling 5 cm to the character's right (Helen's hair_bang_03)
    guide = [(-0.0029, 1.72, 0.063), (-0.03, 1.66, 0.08), (-0.0533, 1.60, 0.09)]
    assert rig.auto_side(guide, 0.0, 100.0) == "r"
    assert rig.side_of(guide[0][0], 0.0, 100.0) == "x"          # the root alone could not tell


def test_a_side_override_wins_and_a_bad_one_is_refused():
    rec, _ = publish(None, [lock(1, "hair_a", x=0.05, side="r")])
    assert rec.entry(1).side == "r"
    with pytest.raises(ValueError, match="side"):
        publish(None, [lock(1, "hair_a", side="left")])


@pytest.mark.parametrize("length_cm, count", [(1.0, 4), (24.0, 4), (30.0, 5), (40.0, 6), (89.6, 12), (300.0, 12)])
def test_joint_count_from_length_as_handles(length_cm, count):
    assert rig.joint_count(length_cm) == count
    rec, _ = publish(None, [lock(1, "hair_a", length_cm=length_cm)])
    assert rec.entry(1).joints == count
    assert len(joints_of(rec, 1)) == count + 1      # the end joint at the tip


def test_joints_lie_at_equal_arc_length_on_the_guide():
    lk = lock(1, "hair_a", length_cm=60.0, bend=2.0)
    rec, _ = publish(None, [lk])
    assert on_guide_cm(joints_of(rec, 1), lk.guide) < 0.01
    assert joints_of(rec, 1)[0] == pytest.approx(lk.guide[0])
    assert joints_of(rec, 1)[-1] == pytest.approx(lk.guide[-1])


@pytest.mark.parametrize("pts", [[], [(0, 0, 0)], [(0, 0, 0), (0, 0, 0)], [(0, 0, 0), (0, float("nan"), 1)]])
def test_a_guide_without_length_or_with_bad_points_is_refused_by_name(pts):
    bad = rig.LockGuide(lock_id=1, name="hair_a", group="g", group_name="g", guide=pts,
                        depth=[OUT] * len(pts), outward=OUT)
    with pytest.raises(ValueError, match="hair_a"):
        publish(None, [bad])


def test_the_same_lock_twice_or_the_same_slot_twice_is_refused():
    with pytest.raises(ValueError, match="twice"):
        publish(None, [lock(1, "hair_a"), lock(1, "hair_b")])
    with pytest.raises(ValueError, match="slot"):
        publish(None, [lock(1, "hair_a", slot=3), lock(2, "hair_b", slot=3)])


# ---- roll (P15) ----

def _is_frame(X, Y, Z):
    M = np.array([X, Y, Z])
    assert M @ M.T == pytest.approx(np.eye(3), abs=1e-9)
    assert np.linalg.det(M) == pytest.approx(1.0)


def test_roll_frame_y_along_the_bone_z_on_the_references_side_of_the_depth_axis():
    X, Y, Z = rig.roll_frame((0, -2, 0), depth=(0, 0, -3), ref=(0, 0, 1))
    _is_frame(X, Y, Z)
    assert Y == pytest.approx((0, -1, 0))
    assert Z == pytest.approx((0, 0, 1))
    assert X == pytest.approx(np.cross(Y, Z))


def test_roll_frame_makes_z_square_to_the_bone():
    X, Y, Z = rig.roll_frame((0, -1, 1), depth=(0, 0, 1), ref=(0, 0, 1))
    _is_frame(X, Y, Z)
    assert Z[2] > 0


def test_roll_frame_with_the_depth_axis_along_the_bone_takes_the_reference():
    X, Y, Z = rig.roll_frame((0, 0, 1), depth=(0, 0, 1), ref=(0, 1, 0))
    _is_frame(X, Y, Z)
    assert Z == pytest.approx((0, 1, 0))
    _is_frame(*rig.roll_frame((0, 0, 1), depth=(0, 0, 1), ref=(0, 0, 1)))   # both along it: any square axis


def test_first_joint_z_outward_later_joints_keep_the_side_of_the_one_before():
    """S-SKEL: tested joint by joint against outward, Z flipped between neighbours; continuity does not."""
    pts = guide(length_cm=60.0, bend=2.8)           # bends far past the outward direction
    depth = []
    P = np.asarray(pts)
    for i in range(len(P)):
        t = P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]
        t /= np.linalg.norm(t)
        d = np.cross((1.0, 0.0, 0.0), t)            # the depth axis turns with the guide
        depth.append(tuple(d))
    lk = lock(1, "hair_a", pts=pts, depth=depth)
    rec, _ = publish(None, [lk])
    z = np.asarray(z_of(rec, 1))
    assert len(z) == rec.entry(1).joints + 1
    assert float(np.dot(z[0], OUT)) > 0
    assert all(float(np.dot(a, b)) > 0 for a, b in zip(z, z[1:]))
    assert float(np.dot(z[-1], OUT)) < 0            # so a per-joint outward test would have flipped it


# the Z side is frozen at the first publish like the names (lead 077, 2026-12-07)

def _hanging(depth_deg, **kw):
    """A straight hanging lock whose depth axis is turned `depth_deg` about the guide from +Z (outward)."""
    a = math.radians(depth_deg)
    return lock(1, "hair_a", depth=[(math.sin(a), 0.0, math.cos(a))] * 48, **kw)


def test_a_depth_axis_turned_past_90_degrees_keeps_the_chains_side_and_warns():
    v1, s1 = publish(None, [_hanging(0)])
    assert s1.turned == []
    v2, s2 = publish(v1, [_hanging(130)], version="v002")
    z = z_of(v2, 1)[0]
    assert float(np.dot(z, z_of(v1, 1)[0])) > 0                 # no 180 flip under the anim
    assert [w.lock_id for w in s2.turned] == [1] and s2.changed
    assert s2.warning_lines() == ["hair_a: bone roll kept from v001"]
    v3, s3 = publish(rig.from_json(rig.to_json(v2)), [_hanging(0)], version="v003")
    assert z_of(v3, 1) == z_of(v1, 1) and s3.turned == []


def test_z_follows_the_side_of_the_publish_before_so_slow_turns_never_flip():
    v1, _ = publish(None, [_hanging(0)])
    v2, s2 = publish(v1, [_hanging(70)], version="v002")
    v3, s3 = publish(v2, [_hanging(140)], version="v003")
    assert s2.turned == []
    assert float(np.dot(z_of(v3, 1)[0], z_of(v2, 1)[0])) == pytest.approx(math.cos(math.radians(70)))
    # over 90 deg from where it was frozen: the side is kept, and said
    assert [(w.lock_id, w.name, w.since) for w in s3.turned] == [(1, "hair_a", "v001")]
    assert s3.warning_lines() == ["hair_a: bone roll kept from v001"]


def test_a_lock_bent_so_its_old_z_lies_along_the_bone_does_not_flip():
    """The side is carried with the bone: hanging with Z = +Z, then sticking out along +Z, Z is +Y, whatever sign the
    depth axis comes with."""
    v1, _ = publish(None, [_hanging(0)])
    out = [(0.05, 1.7, 0.08 + 0.4 * i / 47) for i in range(48)]
    for sign in (1.0, -1.0):
        v2, _ = publish(v1, [lock(1, "hair_a", pts=out, depth=[(0.0, sign, 0.0)] * 48)], version="v002")
        assert z_of(v2, 1)[0] == pytest.approx((0.0, 1.0, 0.0))


def test_an_inward_depth_axis_is_no_turn():
    """The lock's depth axis has no fixed sign: pointing inward from the start warns nothing."""
    v1, _ = publish(None, [_hanging(180)])
    assert z_of(v1, 1)[0] == pytest.approx((0.0, 0.0, 1.0))
    v2, s2 = publish(v1, [_hanging(180)], version="v002")
    assert s2.turned == [] and z_of(v2, 1) == z_of(v1, 1)


def test_the_frozen_side_holds_when_the_outward_direction_changes():
    v1, _ = publish(None, [_hanging(0)])
    lk = _hanging(0)
    lk.outward = (0.0, 0.0, -1.0)
    v2, s2 = publish(v1, [lk], version="v002")
    assert z_of(v2, 1) == z_of(v1, 1) and s2.turned == []


# ---- hierarchy ----

def test_hierarchy_root_groups_controls_deforms_under_their_controls_and_ends():
    rec, _ = publish(None, [lock(1, "hair_bang_01", x=0.05, length_cm=24.0),
                            lock(2, "hair_bang_02", x=0.09, length_cm=24.0),
                            lock(3, "hair_back_01", group="hair_back", x=-0.05, length_cm=24.0)])
    bones = rig.hierarchy(rec)
    by = {b.name: b for b in bones}
    assert len(by) == len(bones) == 1 + 2 + 3 * (4 + 4 + 1)
    seen = set()
    for b in bones:                                     # parents come first
        assert b.parent is None or b.parent in seen
        seen.add(b.name)
    assert bones[0].name == "c_hair_root.x" and bones[0].kind == "root"
    assert bones[0].position == pytest.approx((0.0, 1.65, 0.0))
    grp = by["c_hair_bang_grp.x"]
    assert (grp.kind, grp.parent) == ("group", "c_hair_root.x")
    assert grp.position == pytest.approx((0.07, 1.7, 0.08))          # the group's roots' centre
    assert grp.axes == rig.IDENTITY and bones[0].axes == rig.IDENTITY
    assert "c_hair_back_grp.x" in by
    assert by["c_hair_bang_01_01.l"].parent == "c_hair_bang_grp.x"
    assert by["c_hair_bang_01_02.l"].parent == "c_hair_bang_01_01.l"
    assert by["hair_bang_01_02.l"].parent == "c_hair_bang_01_02.l"
    assert by["hair_bang_01_end.l"].parent == "hair_bang_01_04.l"
    assert by["hair_back_01_01.r"].kind == "deform" and by["hair_back_01_01.r"].weighted
    assert not by["c_hair_back_01_01.r"].weighted and not by["hair_back_01_end.r"].weighted
    assert by["hair_bang_01_02.l"].position == by["c_hair_bang_01_02.l"].position
    assert by["hair_bang_01_02.l"].axes == by["c_hair_bang_01_02.l"].axes
    _is_frame(*by["hair_bang_01_02.l"].axes)


def test_group_bone_name_from_the_group_name_and_frozen_by_group_id():
    a = lock(1, "hair_a", group="g1", group_name="bang")
    rec, _ = publish(None, [a])
    assert rec.groups[0].name == "c_hair_bang_grp.x"
    a2 = lock(1, "hair_a", group="g1", group_name="fringe")
    rec2, _ = publish(rec, [a2], version="v002")
    assert [g.name for g in rec2.groups] == ["c_hair_bang_grp.x"]


def test_a_lock_without_a_group_hangs_on_the_root():
    rec, _ = publish(None, [lock(1, "hair_a", group="", group_name="")])
    assert rec.groups == []
    assert {b.name: b for b in rig.hierarchy(rec)}["c_hair_a_01.l"].parent == "c_hair_root.x"


def test_a_regrouped_lock_keeps_its_names_under_the_new_group_bone():
    rec, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b")])
    rec2, _ = publish(rec, [lock(1, "hair_a", group="hair_back"), lock(2, "hair_b")], version="v002")
    assert names(rec2, 1) == names(rec, 1)
    assert {b.name: b for b in rig.hierarchy(rec2)}["c_hair_a_01.l"].parent == "c_hair_back_grp.x"


# ---- freeze, re-place: item 5's three publishes ----

def _pub_file(root, version, record):
    folder = root / version / "_grooming"
    folder.mkdir(parents=True)
    (folder / "rig_map.json").write_text(rig.to_json(record), encoding="utf-8", newline="\n")


def test_three_publishes_with_rename_longer_add_and_delete(tmp_path):
    first = [lock(1, "hair_bang_01", x=0.05, length_cm=40.0, bend=1.0),
             lock(2, "hair_bang_02", x=-0.05, length_cm=40.0),
             lock(3, "hair_back_01", group="hair_back", x=0.0, length_cm=60.0),
             lock(4, "hair_back_02", group="hair_back", x=0.06, length_cm=30.0)]
    v1, s1 = publish(None, first)
    assert s1.counts() == {"new": 4, "frozen": 0, "gone": 0, "renamed": 0}
    _pub_file(tmp_path, "v001", v1)

    # v002: lock 1 renamed (and moved across the head), lock 2 50 % longer
    second = [lock(1, "hair_bang_left", x=-0.05, length_cm=40.0, bend=1.4),
              lock(2, "hair_bang_02", x=-0.05, length_cm=60.0)] + first[2:]
    got = rig.last_rig_map(str(tmp_path))
    assert got.version == "v001" and got == v1
    v2, s2 = publish(got, second, version="v002")
    assert s2.counts() == {"new": 0, "frozen": 4, "gone": 0, "renamed": 0}
    _pub_file(tmp_path, "v002", v2)

    # v003: a new lock, lock 4 deleted
    third = second[:3] + [lock(5, "hair_back_03", group="hair_back", x=-0.07, length_cm=24.0)]
    v3, s3 = publish(rig.last_rig_map(str(tmp_path)), third, version="v003")
    assert s3.counts() == {"new": 1, "frozen": 3, "gone": 1, "renamed": 0}
    assert s3.new == [(5, "hair_back_03")] and s3.gone == [(4, "hair_back_02")]
    _pub_file(tmp_path, "v003", v3)
    assert rig.last_rig_map(str(tmp_path)) == v3

    for lid in (1, 2, 3, 4):                       # names, counts, sides, slots: the first publish's
        assert names(v3, lid) == names(v1, lid)
        a, b = v1.entry(lid), v3.entry(lid)
        assert (b.joints, b.side, b.slot, b.rings, b.sides) == (a.joints, a.side, a.slot, a.rings, a.sides)
        assert b.first_version == "v001" and b.first_bone_cm == a.first_bone_cm
    assert v3.entry(5).first_version == "v003"
    for lk in third:                               # joints on the edited guide at equal arc length
        assert on_guide_cm(joints_of(v3, lk.lock_id), lk.guide) < 0.01
    assert v3.entry(1).lock_name == "hair_bang_left"
    assert v3.entry(4).gone and joints_of(v3, 4) == joints_of(v2, 4) and z_of(v3, 4) == z_of(v2, 4)
    assert all(e.renames == [] for e in v3.locks)
    assert [g.name for g in v3.groups] == ["c_hair_bang_grp.x", "c_hair_back_grp.x"]
    assert [c.lock_id for c in v3.locks] == [1, 2, 3, 4, 5]


def test_next_record_leaves_the_previous_record_alone():
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b")])
    before = rig.to_json(v1)
    publish(v1, [lock(1, "hair_c", length_cm=90.0, group="other")], version="v002")
    assert rig.to_json(v1) == before


def test_gone_chains_stay_unweighted_until_removed_and_come_back_with_their_names():
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b", x=0.09)])
    v2, s2 = publish(v1, [lock(1, "hair_a")], version="v002")
    bones = {b.name: b for b in rig.hierarchy(v2)}
    assert bones["hair_b_01.l"].gone and not bones["hair_b_01.l"].weighted and not bones["hair_a_01.l"].gone
    assert v2.groups[0].position == pytest.approx(joints_of(v2, 1)[0])     # live roots only
    v3, s3 = publish(v2, [lock(1, "hair_a")], version="v003")
    assert s3.gone == [] and s3.still_gone == [(2, "hair_b")] and v3.entry(2).gone and not s3.changed
    v4, s4 = publish(v3, [lock(1, "hair_a"), lock(2, "hair_b", x=0.09)], version="v004")
    assert not v4.entry(2).gone and names(v4, 2) == names(v1, 2) and s4.frozen == [(1, "hair_a"), (2, "hair_b")]


def test_an_excluded_lock_is_gone_and_one_never_published_is_nothing():
    v1, s1 = publish(None, [lock(1, "hair_a"), lock(2, "hair_b", excluded=True)])
    assert [c.lock_id for c in v1.locks] == [1] and s1.new == [(1, "hair_a")]
    v2, s2 = publish(v1, [lock(1, "hair_a", excluded=True)], version="v002")
    assert v2.entry(1).gone and s2.gone == [(1, "hair_a")]
    assert v2.groups[0].position == v1.groups[0].position           # no live root: it stays


def test_a_group_whose_locks_are_all_gone_keeps_its_bone():
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b", group="hair_back")])
    v2, _ = publish(v1, [lock(1, "hair_a")], version="v002")
    assert [g.name for g in v2.groups] == ["c_hair_bang_grp.x", "c_hair_back_grp.x"]


def test_a_missing_lock_reassigned_to_a_new_id_takes_its_chain():
    v1, _ = publish(None, [lock(1, "hair_a")])
    v2, s2 = publish(v1, [lock(7, "hair_a2", slot=1)], version="v002", moved={1: 7})
    assert v2.entry(1) is None and names(v2, 7) == names(v1, 1)
    assert s2.frozen == [(7, "hair_a2")] and s2.new == [] and s2.gone == []


# ---- name clashes ----

def test_a_new_lock_never_takes_the_names_another_chain_holds():
    v1, _ = publish(None, [lock(1, "hair_a")])
    v2, _ = publish(v1, [lock(1, "hair_z"), lock(2, "hair_a")], version="v002")   # renamed, name given again
    assert v2.entry(1).name == "hair_a" and v2.entry(2).name == "hair_ab"
    v3, _ = publish(v2, [lock(3, "hair_a")], version="v003")                      # gone chains hold theirs too
    assert v3.entry(3).name == "hair_ac"


def test_two_locks_whose_names_give_one_base_get_two():
    rec, _ = publish(None, [lock(1, "bang"), lock(2, "hair_bang")])
    assert [c.name for c in rec.locks] == ["hair_bang", "hair_bangb"]
    assert len({b.name for b in rig.hierarchy(rec)}) == len(rig.hierarchy(rec))


def test_two_groups_whose_names_give_one_bone_get_two():
    rec, _ = publish(None, [lock(1, "hair_a", group="g1", group_name="bang"),
                            lock(2, "hair_b", group="g2", group_name="hair_bang")])
    assert [g.name for g in rec.groups] == ["c_hair_bang_grp.x", "c_hair_bangb_grp.x"]


# ---- rename bones ----

def test_rename_bones_is_its_own_command_and_the_record_lists_it():
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b")])
    renamed_locks = [lock(1, "hair_tail"), lock(2, "hair_b")]
    pending = rig.rename_bones(v1, [], renamed_locks[0], centre_x=0.0, unit_cm=UNIT)
    assert [(p.lock_id, p.name, p.side) for p in pending] == [(1, "hair_tail", "l")]
    v2, s2 = publish(v1, renamed_locks, version="v002", pending=pending)
    assert v2.entry(1).bones()["deform"][0] == "hair_tail_01.l"
    assert v2.entry(1).joints == v1.entry(1).joints and v2.entry(1).first_version == "v001"
    assert s2.renamed == [(1, "hair_tail")] and s2.frozen == [(2, "hair_b")]
    assert v2.entry(1).renames == [["hair_a.l", "hair_tail.l", "v002"]] and v2.entry(2).renames == []
    pairs = dict(rig.rename_pairs("hair_a.l", "hair_tail.l", v2.entry(1).joints))
    assert pairs["hair_a_01.l"] == "hair_tail_01.l" and pairs["c_hair_a_01.l"] == "c_hair_tail_01.l"
    assert pairs["hair_a_end.l"] == "hair_tail_end.l" and len(pairs) == 2 * v2.entry(1).joints + 1
    v3, s3 = publish(v2, renamed_locks, version="v003")
    assert v3.entry(1).renames == v2.entry(1).renames and s3.renamed == []
    # the old name is retired: anim may have keyed it
    v4, _ = publish(v3, renamed_locks + [lock(5, "hair_a")], version="v004")
    assert v4.entry(5).name == "hair_ab"


def test_rename_bones_takes_a_new_side_override():
    v1, _ = publish(None, [lock(1, "hair_a", x=0.05)])
    flipped = lock(1, "hair_a", x=0.05, side="r")
    v2, _ = publish(v1, [flipped], version="v002")
    assert v2.entry(1).side == "l"                                     # the override alone moves nothing
    pending = rig.rename_bones(v1, [], flipped, centre_x=0.0, unit_cm=UNIT)
    v3, _ = publish(v1, [flipped], version="v002", pending=pending)
    assert v3.entry(1).bones()["deform"][0] == "hair_a_01.r"


def test_rename_bones_refuses_when_there_is_nothing_to_rename():
    v1, _ = publish(None, [lock(1, "hair_a")])
    with pytest.raises(ValueError, match="no bones"):
        rig.rename_bones(v1, [], lock(9, "hair_new"), centre_x=0.0, unit_cm=UNIT)
    with pytest.raises(ValueError, match="no bones"):
        rig.rename_bones(None, [], lock(1, "hair_a"), centre_x=0.0, unit_cm=UNIT)
    with pytest.raises(ValueError, match="already"):
        rig.rename_bones(v1, [], lock(1, "hair_a"), centre_x=0.0, unit_cm=UNIT)


def test_rename_plan_sorts_the_locks_by_what_happens_to_them():
    """W8 L2: the panel warns only for locks whose names change."""
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b"), lock(3, "hair_c")])
    now = [lock(1, "hair_a"), lock(2, "hair_tail"), lock(3, "hair_c"), lock(9, "hair_new")]
    pending, what = rig.rename_plan(v1, [], now, centre_x=0.0, unit_cm=UNIT)
    assert what == {"rename": [2], "cancel": [], "same": [1, 3, 9]}
    assert [(p.lock_id, p.name) for p in pending] == [(2, "hair_tail")]
    # asked again while it waits: nothing more to do
    again, what = rig.rename_plan(v1, pending, [now[1]], centre_x=0.0, unit_cm=UNIT)
    assert what == {"rename": [], "cancel": [], "same": [2]} and again == pending
    # named back: the waiting rename is dropped
    back, what = rig.rename_plan(v1, pending, [lock(2, "hair_b")], centre_x=0.0, unit_cm=UNIT)
    assert what == {"rename": [], "cancel": [2], "same": []} and back == []


def test_a_second_rename_replaces_the_pending_one_and_names_back_drop_it():
    v1, _ = publish(None, [lock(1, "hair_a")])
    p = rig.rename_bones(v1, [], lock(1, "hair_b"), centre_x=0.0, unit_cm=UNIT)
    p2 = rig.rename_bones(v1, p, lock(1, "hair_c"), centre_x=0.0, unit_cm=UNIT)
    assert [x.name for x in p2] == ["hair_c"] and [x.name for x in p] == ["hair_b"]
    assert rig.rename_bones(v1, p2, lock(1, "hair_a"), centre_x=0.0, unit_cm=UNIT) == []


def test_two_pending_renames_never_take_one_name():
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b")])
    p = rig.rename_bones(v1, [], lock(1, "hair_new"), centre_x=0.0, unit_cm=UNIT)
    p = rig.rename_bones(v1, p, lock(2, "hair_new"), centre_x=0.0, unit_cm=UNIT)
    assert [x.name for x in p] == ["hair_new", "hair_newb"]


# ---- P14 ----

def test_a_bone_over_twice_its_first_length_is_warned_count_unchanged():
    v1, _ = publish(None, [lock(1, "hair_a", length_cm=24.0)])          # 4 bones of 6 cm
    v2, s2 = publish(v1, [lock(1, "hair_a", length_cm=48.0)], version="v002")
    assert s2.long == []                                                # exactly 2 x
    v3, s3 = publish(v2, [lock(1, "hair_a", length_cm=49.0)], version="v003")
    assert v3.entry(1).joints == 4
    assert [(w.lock_id, w.name) for w in s3.long] == [(1, "hair_a")]
    assert s3.long[0].bone_cm == pytest.approx(12.25) and s3.long[0].first_cm == pytest.approx(6.0)
    assert s3.changed
    assert "hair_a" in s3.long[0].text()


def test_summary_text_and_changed():
    v1, s1 = publish(None, [lock(1, "hair_a"), lock(2, "hair_b")])
    assert s1.text() == "2 new, 0 frozen, 0 gone, 0 renamed" and s1.changed
    _, s2 = publish(v1, [lock(1, "hair_a", length_cm=44.0), lock(2, "hair_b")], version="v002")
    assert s2.text() == "0 new, 2 frozen, 0 gone, 0 renamed" and not s2.changed


def test_a_scene_in_another_unit_than_the_record_is_refused():
    v1, _ = publish(None, [lock(1, "hair_a")])
    with pytest.raises(ValueError, match="unit"):
        publish(v1, [lock(1, "hair_a")], version="v002", unit_cm=1.0)


# ---- rig_map.json ----

def test_rig_map_json_holds_names_counts_slots_resolution_and_the_point_table_slot():
    rec, _ = publish(None, [lock(1, "hair_a", length_cm=24.0, slot=5, rings=24, sides=8)])
    raw = json.loads(rig.to_json(rec))
    assert raw["schema"] == rig.RIG_MAP_VERSION and raw["version"] == "v001"
    assert raw["root_name"] == "c_hair_root.x" and raw["root"] == [0.0, 1.65, 0.0] and raw["unit_cm"] == UNIT
    c = raw["locks"][0]
    assert (c["joints"], c["slot"], c["rings"], c["sides"], c["points"]) == (4, 5, 24, 8, None)
    assert c["names"]["deform"][0] == "hair_a_01.l" and c["names"]["end"] == "hair_a_end.l"
    assert c["names"]["control"][3] == "c_hair_a_04.l"
    assert rig.from_json(rig.to_json(rec)) == rec


def test_the_point_order_table_survives_the_round_trip_and_a_later_publish():
    rec, _ = publish(None, [lock(1, "hair_a")])
    rec.entry(1).points = "2 0 1"
    back = rig.from_json(rig.to_json(rec))
    assert back.entry(1).point_table() == [2, 0, 1]
    v2, _ = publish(back, [], version="v002")
    assert v2.entry(1).point_table() == [2, 0, 1]                    # a gone chain keeps its table


@pytest.mark.parametrize("breaker, match", [
    (lambda d: d.update(schema=rig.RIG_MAP_VERSION + 1), "newer"),
    (lambda d: d.pop("locks"), "rig_map"),
    (lambda d: d["locks"][0].update(joints=7), "rig_map"),
    (lambda d: d["locks"][0]["names"]["deform"].__setitem__(0, "other_01.l"), "rig_map"),
    (lambda d: d["locks"][0].update(side="q"), "rig_map"),
    (lambda d: d["locks"][0].update(ik=True), "rig_map"),
    (lambda d: d.update(root_name="root"), "rig_map"),
])
def test_a_rig_map_that_cannot_be_trusted_is_refused_not_repaired(breaker, match):
    rec, _ = publish(None, [lock(1, "hair_a")])
    raw = json.loads(rig.to_json(rec))
    breaker(raw)
    with pytest.raises(ValueError, match=match):
        rig.from_json(json.dumps(raw))


def test_text_that_is_not_json_is_refused():
    with pytest.raises(ValueError, match="rig_map"):
        rig.from_json("{")


def test_last_rig_map_takes_the_highest_version_that_holds_one(tmp_path):
    assert rig.last_rig_map(str(tmp_path / "nothing")) is None
    assert rig.last_rig_map(str(tmp_path)) is None
    v1, _ = publish(None, [lock(1, "hair_a")])
    v9, _ = publish(v1, [lock(1, "hair_a")], version="v009")
    v10, _ = publish(v9, [lock(1, "hair_a")], version="v010")
    for v, r in (("v001", v1), ("v009", v9), ("v010", v10)):
        _pub_file(tmp_path, v, r)
    (tmp_path / "v011").mkdir()                                # a publish before v0.4: no rig_map
    assert rig.last_rig_map(str(tmp_path)).version == "v010"


def test_an_unreadable_newest_rig_map_is_not_skipped_for_an_older_one(tmp_path):
    v1, _ = publish(None, [lock(1, "hair_a")])
    _pub_file(tmp_path, "v001", v1)
    (tmp_path / "v002" / "_grooming").mkdir(parents=True)
    (tmp_path / "v002" / "_grooming" / "rig_map.json").write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="v002"):
        rig.last_rig_map(str(tmp_path))


# ---- P2: scene copy against the last publish ----

def test_publish_goes_on_only_when_the_scene_copy_equals_the_last_publish():
    v1, _ = publish(None, [lock(1, "hair_a")])
    v2, _ = publish(v1, [lock(1, "hair_a", length_cm=44.0)], version="v002")
    assert rig.publish_refusal(None, None) == ""
    assert rig.publish_refusal(rig.from_json(rig.to_json(v1)), v1) == ""
    assert "v002" in rig.publish_refusal(v1, v2) and "v001" in rig.publish_refusal(v1, v2)
    assert "no copy" in rig.publish_refusal(None, v2)
    assert "no publish" in rig.publish_refusal(v1, None)


def test_a_difference_in_one_version_names_the_lock():
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b")])
    other = rig.from_json(rig.to_json(v1))
    other.entry(2).name = "hair_c"
    line = rig.publish_refusal(other, v1)
    assert "hair_b" in line and "hair_a" not in line


def test_a_chain_can_take_back_its_own_old_name():
    v1, _ = publish(None, [lock(1, "hair_a")])
    p = rig.rename_bones(v1, [], lock(1, "hair_b"), centre_x=0.0, unit_cm=UNIT)
    v2, _ = publish(v1, [lock(1, "hair_b")], version="v002", pending=p)
    back = rig.rename_bones(v2, [], lock(1, "hair_a"), centre_x=0.0, unit_cm=UNIT)
    assert [x.name for x in back] == ["hair_a"]
    v3, _ = publish(v2, [lock(1, "hair_a")], version="v003", pending=back)
    assert v3.entry(1).name == "hair_a" and len(v3.entry(1).renames) == 2


# ---- one record: the scene's GroomData.rig, W2's rig_layout and rig_map.json (lead 077, 2026-12-07) ----

def test_the_record_is_the_models_and_rides_in_the_scene_json_with_the_pending_renames():
    from tools.fx.grooming import logic, model
    v1, _ = publish(None, [lock(1, "hair_a"), lock(2, "hair_b", x=0.09)])
    assert isinstance(v1, model.RigRecord) and isinstance(v1.entry(1), model.RigLock)
    d = model.GroomData()
    d.rig = v1
    d.rig_pending = rig.rename_bones(v1, [], lock(1, "hair_tail"), centre_x=0.0, unit_cm=UNIT)
    back = model.GroomData.from_json(d.to_json())
    assert back.rig == v1 and back.rig_pending == [model.RigPending(1, "hair_tail", "l")]
    assert rig.publish_refusal(back.rig, rig.from_json(rig.to_json(v1))) == ""        # pending is not in the copy
    lay = logic.rig_layout([1, 2, 3], back.rig)
    assert (lay[1].slot, lay[2].slot, lay[3].slot) == (1, 2, 3)                          # 3 provisional, after them


def test_a_new_chain_freezes_its_provisional_slot_and_a_given_slot_is_never_given_again():
    from tools.fx.grooming import logic
    v1, _ = publish(None, [lock(0, "hair_a", slot=-1), lock(1, "hair_b", slot=-1)])
    assert (v1.entry(0).slot, v1.entry(1).slot, v1.slot_high) == (0, 1, 1)
    slot = logic.rig_layout([0, 2], v1)[2].slot
    v2, _ = publish(v1, [lock(0, "hair_a"), lock(2, "hair_c", slot=slot)], version="v002")
    assert v2.entry(2).slot == 2 and v2.slot_high == 2 and v2.entry(1).gone
    with pytest.raises(ValueError, match="same slot"):
        publish(v1, [lock(3, "hair_d", slot=1)], version="v002")              # a gone chain's
    v1.take_slot()                                                             # slot 2 given, its lock never published
    with pytest.raises(ValueError, match="never given again"):
        publish(v1, [lock(3, "hair_d", slot=2)], version="v002")


def test_a_record_without_a_chain_yet_takes_one_at_the_next_publish():
    """A record as W2's check wrote it (slots and counts only): the chain is placed, its first values frozen then."""
    from tools.fx.grooming import model
    old = model.RigRecord(version="v001", slot_high=0, locks=[
        model.RigLock(lock_id=1, slot=0, side="l", name="hair_a", group="hair_bang", joints=5)])
    v2, s2 = publish(old, [lock(1, "hair_a", slot=0)], version="v002")
    e = v2.entry(1)
    assert len(e.rest_points()) == 6 and len(e.zaxis_rows()) == 6 and e.first_bone_cm == pytest.approx(8.0)
    assert any(e.depth_first) and s2.frozen == [(1, "hair_a")] and v2.unit_cm == UNIT


# ---- what the network reads ----

def test_ring_weights_two_joints_around_each_ring_last_segment_on_the_last_bone():
    w = rig.ring_weights(5, 4)              # rings at x = 0, 1, 2, 3, 4 joints
    assert w == [((0, 1.0),), ((1, 1.0),), ((2, 1.0),), ((3, 1.0),), ((3, 1.0),)]
    w = rig.ring_weights(24, 6)
    for ring in w:
        assert sum(v for _, v in ring) == pytest.approx(1.0)
        assert all(0 <= j < 6 for j, _ in ring)
    x = 5 * 6 / 23                          # ring 5 at 1.304 joints
    assert [j for j, _ in w[5]] == [1, 2] and [v for _, v in w[5]] == pytest.approx([2 - x, x - 1])
    assert w[-1] == ((5, 1.0),) and w[0] == ((0, 1.0),)
    with pytest.raises(ValueError):
        rig.ring_weights(1, 4)


def test_scalp_place_is_the_scalps_box_centre():
    cx, root = rig.scalp_place([(-0.1, 1.5, -0.1), (0.12, 1.8, 0.1), (0.0, 1.6, 0.0)])
    assert cx == pytest.approx(0.01) and root == pytest.approx((0.01, 1.65, 0.0))


def test_depth_along_reads_the_rings_at_the_guides_arc_fractions():
    g = [(0, 0, 0), (0, -1, 0), (0, -3, 0)]
    d = rig.depth_along(g, [(0, 0, 1), (1, 0, 0)])
    assert d[0] == pytest.approx((0, 0, 1)) and d[2] == pytest.approx((1, 0, 0))
    assert d[1] == pytest.approx((1 / 3, 0, 2 / 3))
