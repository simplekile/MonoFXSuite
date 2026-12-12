"""v0.4 W4, the hair rig export at Publish: `rig.rig_map_text` (what W4b's Blender import and W5's shot read) and
`tools/fx/grooming/rig_usd.py` (the UsdSkel writer's arrays; the file itself only where pxr is, i.e. under hython:
t143's checks write and read it on Helen). docs/plans/grooming_v0_4.md 5.4 and block "W4 export"."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from tools.fx.grooming import logic, rig, rig_usd, shot

_BL = Path(__file__).resolve().parents[1] / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/hair_rig_import_logic.py"
_spec = importlib.util.spec_from_file_location("hair_rig_import_logic_w4", _BL)
blender_logic = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = blender_logic
_spec.loader.exec_module(blender_logic)

UNIT = 100.0
OUT = (0.0, 0.0, 1.0)


def lock(lock_id, name, x=0.05, length_cm=40.0, group="hair_bang"):
    pts = [(x, 1.7 - length_cm / UNIT * i / 47, 0.08) for i in range(48)]
    return rig.LockGuide(lock_id=lock_id, name=name, group=group, group_name=group, guide=pts, depth=[OUT] * 48,
                         outward=OUT, slot=lock_id)


def record(locks, prev=None, version="v001"):
    return rig.next_record(prev, locks, version=version, unit_cm=UNIT, centre_x=0.0, root=(0.0, 1.65, 0.0))[0]


# ---- rig_map.json ------------------------------------------------------------------------------------------------------

def test_rig_map_holds_the_record_the_chains_for_blender_and_the_point_table():
    rec = record([lock(1, "hair_a"), lock(2, "hair_b", x=-0.05)])
    table = {"hair_a": {"count": 3, "topo": "abc", "slot": [1, 1, 1], "local": [0, 1, 2]}}
    text = rig.rig_map_text(rec, table)
    raw = json.loads(text)
    assert raw["schema"] == rig.RIG_MAP_VERSION and raw["point_table"] == table
    assert [c["names"]["deform"][0] for c in raw["chains"]] == ["hair_a_01.l", "hair_b_01.r"]
    assert raw["chains"][0]["names"]["controls"][0] == "c_hair_a_01.l" and raw["chains"][0]["names"]["end"] == "hair_a_end.l"
    assert rig.from_json(text) == rec
    assert rig.point_table_of(text) == table
    assert rig.point_table_of(rig.to_json(rec)) is None               # a record written before W4


def test_blenders_import_reads_the_gone_chains_of_the_rig_map():
    first = record([lock(1, "hair_a"), lock(2, "hair_b", x=-0.05)])
    second = record([lock(1, "hair_a")], prev=first, version="v002")
    gone = blender_logic.gone_bones(rig.rig_map_text(second))
    b = second.entry(2).bones()
    assert gone == set(b["control"]) | set(b["deform"])
    assert not blender_logic.gone_bones(rig.rig_map_text(first))


def test_chains_that_disagree_with_the_record_are_refused():
    rec = record([lock(1, "hair_a")])
    raw = json.loads(rig.rig_map_text(rec))
    raw["chains"][0]["names"]["deform"][0] = "hair_x_01.l"
    with pytest.raises(ValueError, match="chains"):
        rig.from_json(json.dumps(raw))


def test_the_rig_files_go_beside_the_groom():
    usd, fbx = logic.publish_rig_paths("P:/a/04_grooming/publish/v003/char_A_grooming_publish.usd", "char_A")
    assert usd == "P:/a/04_grooming/publish/v003/char_A_grooming_rig.usd"
    assert fbx == "P:/a/04_grooming/publish/v003/char_A_grooming_rig.fbx"


# ---- joints ------------------------------------------------------------------------------------------------------------

def test_joint_tokens_turn_the_sides_dot_into_an_underscore_and_refuse_what_they_cannot_hold():
    assert rig_usd.joint_token("c_hair_root.x") == "c_hair_root_x"
    assert rig_usd.joint_token("hair_bang_05_01.l") == "hair_bang_05_01_l"
    for bad in ("hair_a", "hair.a.l", "hair_a.q", "1hair.l"):
        with pytest.raises(ValueError):
            rig_usd.joint_token(bad)


def test_joint_paths_follow_the_hierarchy_and_bind_and_rest_agree():
    rec = record([lock(1, "hair_a"), lock(2, "hair_b", x=-0.05)])
    bones = rig.hierarchy(rec)
    paths = rig_usd.joint_paths(bones)
    at = {b.name: i for i, b in enumerate(bones)}
    for b, p in zip(bones, paths):
        assert p.endswith(rig_usd.joint_token(b.name))
        if b.parent is not None:
            assert p.rsplit("/", 1)[0] == paths[at[b.parent]]
    world = rig_usd.world_rest(bones)
    local = rig_usd.local_rest(bones, world)
    for i, b in enumerate(bones):                                  # row vectors: local @ parent world = world
        back = local[i] @ world[at[b.parent]] if b.parent is not None else local[i]
        np.testing.assert_allclose(back, world[i], atol=1e-12)
    end = next(i for i, b in enumerate(bones) if b.kind == "end")
    np.testing.assert_allclose(world[end, 3, :3], rec.entry(1).rest_points()[-1])


def test_a_parent_after_its_child_is_refused():
    bones = rig.hierarchy(record([lock(1, "hair_a")]))
    with pytest.raises(ValueError, match="comes after"):
        rig_usd.joint_paths(bones[1:] + bones[:1])


# ---- faces -------------------------------------------------------------------------------------------------------------

def test_usd_faces_reverse_each_face_as_the_fbx_does_and_carry_face_varying_values():
    counts, idx, order = rig_usd.usd_faces([4, 3], [0, 8, 9, 1, 5, 6, 7])
    assert idx.tolist() == [1, 9, 8, 0, 7, 6, 5] and counts.tolist() == [4, 3]
    assert order.tolist() == [3, 2, 1, 0, 6, 5, 4]
    with pytest.raises(ValueError):
        rig_usd.usd_faces([4], [0, 1, 2])


def test_faces_after_the_anim_round_trip_start_at_the_last_corner():
    # FBX -> Blender reverses each face ([a b c d] -> [d c b a]); Houdini's USD Import of the anim cache turns each
    # face from its first vertex ([d c b a] -> [d a b c]): what t143 measured on Helen's 12,200 faces
    face = [0, 8, 9, 1]
    blender = face[::-1]
    houdini = [blender[0]] + blender[1:][::-1]
    counts, out = rig_usd.faces_after_anim([4, 3], face + [5, 6, 7])
    assert out.tolist()[:4] == houdini == [1, 0, 8, 9]
    assert out.tolist()[4:] == [7, 5, 6]
    with pytest.raises(ValueError):
        rig_usd.faces_after_anim([4], [0, 1, 2])


def test_the_point_table_hashes_the_faces_a_shot_will_hold():
    a = shot.topology_hash([4], [1, 0, 8, 9])
    assert a != shot.topology_hash([4], [0, 8, 9, 1])               # the hash sees the first corner
    _, out = rig_usd.faces_after_anim([4], [0, 8, 9, 1])
    assert shot.topology_hash([4], out) == a


# ---- skin --------------------------------------------------------------------------------------------------------------

def test_skin_arrays_sort_heaviest_first_and_pad():
    J, W = rig_usd.skin_arrays([[0, 1], [1]], [[0.25, 0.75], [1.0]], ["b.l", "a.l"], ["a.l", "b.l"])
    assert J.tolist() == [[0, 1], [0, 0]] and W.tolist() == [[0.75, 0.25], [1.0, 0.0]]


@pytest.mark.parametrize("ii, ww, match", [
    ([[]], [[]], "no skin weight"),
    ([[0, 1, 2]], [[0.2, 0.3, 0.5]], "influences"),
    ([[0, 1]], [[0.2, 0.3]], "add up"),
    ([[2]], [[1.0]], "not a joint"),
])
def test_skin_arrays_refuse_what_the_rig_cannot_carry(ii, ww, match):
    with pytest.raises(ValueError, match=match):
        rig_usd.skin_arrays(ii, ww, ["a.l", "b.l", "zz.l"], ["a.l", "b.l"])


# ---- the file (pxr: hython) --------------------------------------------------------------------------------------------

def test_the_rig_usd_skins_to_its_own_points_at_rest(tmp_path):
    pytest.importorskip("pxr")
    from pxr import Usd, UsdGeom, UsdSkel
    rec = record([lock(1, "hair_a")])
    bones = rig.hierarchy(rec)
    names = [b.name for b in bones]
    J = rec.entry(1).rest_points()
    P = np.asarray([J[0], J[1], J[2], J[3]], dtype=float) + [0.01, 0.0, 0.0]
    deform = rec.entry(1).bones()["deform"]
    ji, jw = rig_usd.skin_arrays([[0]] * 4, [[1.0]] * 4, [deform[0]], names)
    mesh = rig_usd.RigMesh("hair_a", P, np.array([4]), np.array([0, 1, 2, 3]), np.zeros((4, 2)), np.zeros((4, 2)),
                           np.ones(4, dtype=int), ji, jw)
    path = str(tmp_path / "rig.usda")
    rig_usd.write(path, bones, [mesh], UNIT)
    st = Usd.Stage.Open(path)
    sk = UsdSkel.Skeleton.Get(st, rig_usd.SKELETON)
    assert list(sk.GetPrim().GetAttribute("jointNames").Get()) == names
    assert sk.GetPurposeAttr().Get() == "default" and sk.GetVisibilityAttr().Get() == "inherited"
    assert UsdGeom.GetStageMetersPerUnit(st) == pytest.approx(1.0)
    assert list(UsdGeom.Mesh(st.GetPrimAtPath("/hair_rig/hair_a")).GetFaceVertexIndicesAttr().Get()) == [3, 2, 1, 0]
    cache = UsdSkel.Cache()
    root = UsdSkel.Root(st.GetPrimAtPath(rig_usd.SKEL_ROOT))
    cache.Populate(root, Usd.TraverseInstanceProxies())
    xf = cache.GetSkelQuery(sk).ComputeSkinningTransforms(Usd.TimeCode.Default())
    binding = cache.ComputeSkelBindings(root, Usd.TraverseInstanceProxies())[0]
    query = binding.GetSkinningTargets()[0]
    pts = UsdGeom.Mesh(query.GetPrim()).GetPointsAttr().Get()
    skinned = type(pts)(pts)
    query.ComputeSkinnedPoints(xf, skinned, Usd.TimeCode.Default())
    assert np.abs(np.asarray(skinned) - P).max() < 1e-6


def test_a_groom_with_nothing_to_rig_publishes_no_rig() -> None:
    """No locks and no record: Publish writes the files it wrote before W4 (no empty skeleton)."""
    assert not rig.publish_has_rig(None, [])
    assert not rig.publish_has_rig(None, [True, True])        # every lock excluded, never rigged
    assert rig.publish_has_rig(None, [True, False])
    record, _ = rig.next_record(None, [lock(1, "hair_bang_01")], version="v001", unit_cm=UNIT, centre_x=0.0,
                                root=(0.0, 1.7, 0.0))
    assert rig.publish_has_rig(record, [])                    # every lock deleted: the gone chains are still written
