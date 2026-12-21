"""v0.4 W4, the hair rig export at Publish: `rig.rig_map_text` (what W4b's Blender import and W5's shot read) and
`tools/fx/grooming/rig_usd.py` (the UsdSkel writer's arrays; the file itself only where pxr is, i.e. under hython:
t143's checks write and read it on Helen). docs/plans/grooming_v0_4.md 5.4 and block "W4 export"."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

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


# ---- the rig mesh read from the node (t199 OL17 / OL18: in bulk, the same arrays as one hou call a vertex gave) ------

_HOU = SimpleNamespace(numericData=SimpleNamespace(Float32="Float32", Float64="Float64"))
CAPTURE_PATHS = ["hair_a_01.l", "hair_a_02.l", "hair_b_01.r"]
JOINTS = ["c_hair_root.x"] + CAPTURE_PATHS


class _Point:
    def __init__(self, geo, i):
        self.geo, self.i = geo, i

    def number(self):
        return self.i

    def intListAttribValue(self, name):
        return self.geo.capture[self.i][0]

    def floatListAttribValue(self, name):
        return self.geo.capture[self.i][1]


class _Vertex:
    def __init__(self, geo, prim, k):
        self.geo, self.prim, self.k = geo, prim, k

    def point(self):
        return _Point(self.geo, self.geo.polys[self.prim][1][self.k])

    def attribValue(self, name):                 # hou: the stored tuple as Python floats
        return tuple(float(c) for c in self.geo.vertex[name][(self.prim, self.k)])


class _Prim:
    def __init__(self, geo, n):
        self.geo, self.n = geo, n

    def numVertices(self):
        return len(self.geo.polys[self.n][1])

    def vertices(self):
        return tuple(_Vertex(self.geo, self.n, k) for k in range(self.numVertices()))


class _RigWeights:
    """rig_weights' geometry as export_meshes reads it, without hou: `polys` (prim name, point numbers) in prim order,
    `linear` the prims in the order the bulk reads give their vertices (each prim's own vertices in order), vertex
    values (size 3) stored in their own dtype."""

    def __init__(self, polys, linear, P, lock_id, capture, vertex):
        self.polys, self.P, self.lock_id, self.capture, self.vertex = polys, P, lock_id, capture, vertex
        self.rows = [(pr, k) for pr in linear for k in range(len(polys[pr][1]))]

    def attribValue(self, name):
        assert name == "boneCapture_pCaptPath"
        return tuple(CAPTURE_PATHS)

    def pointFloatAttribValues(self, name):
        return tuple(float(c) for c in self.P.reshape(-1))

    def pointIntAttribValues(self, name):
        return tuple(self.lock_id)

    def primStringAttribValues(self, name):
        return tuple(n for n, _ in self.polys)

    def point(self, i):
        return _Point(self, i)

    def prims(self):
        return tuple(_Prim(self, n) for n in range(len(self.polys)))

    def findVertexAttrib(self, name):
        return SimpleNamespace(size=lambda: 3) if name in self.vertex else None

    def vertexFloatAttribValuesAsString(self, name, float_type="Float32"):     # hou's default: 32-bit
        dtype = {"Float32": np.float32, "Float64": np.float64}[float_type]
        return np.asarray([self.vertex[name][r] for r in self.rows]).astype(dtype).tobytes()

    def vertex_tables(self):                      # grooming_masks._vertex_tables: (prim, point) a vertex, bulk order
        return (np.asarray([pr for pr, _ in self.rows], dtype=np.int64),
                np.asarray([self.polys[pr][1][k] for pr, k in self.rows], dtype=np.int64))


def _rig_weights(store=np.float32, interleave=False, attribs=("uv", "groom_id")):
    """Three locks laid out as VEX_RIG_MESH does (R x S ring points then the two cap centres; quads, the root fan,
    the tip fan; every polygon named after its lock), the vertex attributes `attribs`. `interleave`: the locks'
    polygons taken in turn and the bulk reads' order shuffled prim by prim (each prim's own vertices still in order)."""
    rng = np.random.default_rng(3)
    locks, lock_id, at = [], [], 0
    for lid, (name, R, S) in enumerate((("hair_a", 4, 6), ("hair_b", 3, 4), ("hair_c", 5, 3)), start=1):
        def ring(r, s, at=at, S=S):
            return at + r * S + s % S
        faces = [[ring(r, s), ring(r + 1, s), ring(r + 1, s + 1), ring(r, s + 1)] for r in range(R - 1)
                 for s in range(S)]
        faces += [[at + R * S, ring(0, s), ring(0, s + 1)] for s in range(S)]
        faces += [[at + R * S + 1, ring(R - 1, s + 1), ring(R - 1, s)] for s in range(S)]
        locks.append([(name, f) for f in faces])
        lock_id += [lid] * (R * S + 2)
        at += R * S + 2
    if interleave:
        polys = [lk[i] for i in range(max(map(len, locks))) for lk in locks if i < len(lk)]
    else:
        polys = [p for lk in locks for p in lk]
    linear = list(range(len(polys)))
    if interleave:
        rng.shuffle(linear)
    vertex = {name: {(pr, k): rng.random(3).astype(store) for pr, (_, f) in enumerate(polys) for k in range(len(f))}
              for name in attribs}
    capture = [([0], [1.0]) if i % 3 else ([1, 2], [0.25, 0.75]) for i in range(at)]
    return _RigWeights(polys, linear, rng.random((at, 3)), lock_id, capture, vertex)


def _per_vertex_export(geo, joint_names):
    """export_meshes as main (041164f) read the rig mesh, one hou call a vertex: what the bulk reads must give."""
    def vertex_values(name, prims, width):
        if geo.findVertexAttrib(name) is None:
            return None
        flat = [c for prim in prims for v in prim.vertices() for c in v.attribValue(name)[:width]]
        return np.asarray(flat, dtype=float).reshape(-1, width)
    paths = list(geo.attribValue("boneCapture_pCaptPath"))
    P = np.asarray(geo.pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    lids = np.asarray(geo.pointIntAttribValues("lock_id"), dtype=np.int64)
    by_name: dict = {}
    for prim, name in zip(geo.prims(), geo.primStringAttribValues("name")):
        by_name.setdefault(name, []).append(prim)
    meshes, anim = [], []
    for name, prims in by_name.items():
        counts = np.asarray([prim.numVertices() for prim in prims], dtype=np.int64)
        glob = np.asarray([v.point().number() for prim in prims for v in prim.vertices()], dtype=np.int64)
        order = np.unique(glob)
        local = np.searchsorted(order, glob)
        pts = [geo.point(int(i)) for i in order]
        J, W = rig_usd.skin_arrays([p.intListAttribValue("boneCapture_index") for p in pts],
                                   [p.floatListAttribValue("boneCapture_data") for p in pts], paths, joint_names)
        uv = vertex_values("uv", prims, 2)
        gid = vertex_values("groom_id", prims, 2)
        if gid is None:
            raise ValueError("the rig mesh has no groom_id: rebuild the MONO Grooming HDA (v0.4)")
        meshes.append(rig_usd.RigMesh(name, P[order], counts, local, uv, gid, lids[order], J, W))
        a_counts, a_faces = rig_usd.faces_after_anim(counts, local)
        anim.append(shot.AnimMesh(name, len(order), a_counts, a_faces, shot.per_point_gid(gid, local, len(order))))
    return meshes, anim


def _assert_same(got, want):
    """Field by field: the same type, and arrays of the same dtype, shape and bytes (NaN included)."""
    assert type(got) is type(want)
    fields = [f.name for f in dataclasses.fields(got)] if dataclasses.is_dataclass(got) else list(got._fields)
    for name in fields:
        a, b = getattr(got, name), getattr(want, name)
        if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
            assert isinstance(a, np.ndarray) and isinstance(b, np.ndarray), name
            assert (a.dtype, a.shape) == (b.dtype, b.shape), name
            assert a.tobytes() == b.tobytes(), name
        else:
            assert type(a) is type(b) and a == b, name


def _bind(monkeypatch, geo, tables=None):
    from apps.houdini import grooming_masks
    from apps.houdini import grooming_rig as gr
    monkeypatch.setattr(gr, "hou", _HOU)
    monkeypatch.setattr(gr, "_cooked", lambda node, name: geo)
    monkeypatch.setattr(grooming_masks, "_vertex_tables", tables or (lambda g: g.vertex_tables()))
    return gr


@pytest.mark.parametrize("store, interleave, attribs", [(np.float32, False, ("uv", "groom_id")),
                                                         (np.float32, True, ("uv", "groom_id")),
                                                         (np.float64, True, ("uv", "groom_id")),
                                                         (np.float32, True, ("groom_id",))])
def test_export_meshes_reads_the_rig_mesh_in_bulk_as_the_per_vertex_reads_did(monkeypatch, store, interleave,
                                                                               attribs):
    geo = _rig_weights(store, interleave, attribs)
    gr = _bind(monkeypatch, geo)
    meshes, anim = gr.export_meshes(None, JOINTS)
    want_meshes, want_anim = _per_vertex_export(geo, JOINTS)
    assert [m.name for m in meshes] == [m.name for m in want_meshes] == ["hair_a", "hair_b", "hair_c"]
    assert len(anim) == len(want_anim) == 3
    for got, want in zip(meshes + anim, want_meshes + want_anim):
        _assert_same(got, want)


def test_export_meshes_without_groom_id_or_polygons_says_and_reads_what_it_did(monkeypatch):
    geo = _rig_weights(attribs=("uv",))
    gr = _bind(monkeypatch, geo)
    with pytest.raises(ValueError, match="no groom_id"):
        gr.export_meshes(None, JOINTS)
    with pytest.raises(ValueError, match="no groom_id"):
        _per_vertex_export(geo, JOINTS)

    def no_tables(g):
        raise AssertionError("no polygons: nothing to read per vertex")
    empty = _RigWeights([], [], np.zeros((0, 3)), [], [], {"uv": {}, "groom_id": {}})
    gr = _bind(monkeypatch, empty, no_tables)
    assert gr.export_meshes(None, JOINTS) == ([], []) == _per_vertex_export(empty, JOINTS)
