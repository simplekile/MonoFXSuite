"""t199 lag fixes, group adapter_reads: the read-only paths take the kept groom (`view_data`, no copy) and give what
the copy gave (OL2 `_split_inputs_changed`, OL3 `PointsTool.pickable`, OL4 `lock_handles`); `_piece_faces(only=)`
builds the asked pieces as the full build has them (OL16); `_winding`'s boxes in bulk are the per-point loop's, NaN
and empty meshes included (OL19). The network's outputs: hython, t200_lagfix/py/bench_adapter_reads.py."""
from __future__ import annotations

import math
import sys
import types

import numpy as np
import pytest

from apps.houdini import grooming_adapter as ga
from apps.houdini import grooming_masks, grooming_store
from tools.fx.grooming import config, logic, model
from tools.fx.grooming import points_keys as pk
from tools.fx.grooming.model import GroomData, Group, Lock


class _Parm:
    def __init__(self, value):
        self.value = value

    def eval(self):
        return self.value

    def unexpandedString(self):
        return self.value

    def set(self, value):
        self.value = value


class _Node:
    """The parms the groom's readers take: groom_data / measured_data, the split, isolate_ids, unit_cm and the v0.2b
    legacy parms (the HDA has them, so `view_data`'s key has them)."""

    def __init__(self, data: GroomData, split: str = "split", isolate: str = ""):
        self.p = {config.DATA_PARM: _Parm(data.to_json(measured=False)),
                  config.MEASURED_PARM: _Parm(model.measured_text(data)),
                  ga.PARM_REGIONS: _Parm(split), ga.PARM_ISOLATE: _Parm(isolate), "unit_cm": _Parm(100.0)}
        self.p.update({k: _Parm(float(v)) for k, v in config.LEGACY_EFFECT_PARMS.items()})

    def parm(self, name):
        return self.p.get(name)

    def evalParm(self, name):
        return self.p[name].eval()

    def sessionId(self):
        return 7


@pytest.fixture(autouse=True)
def _fresh_store(monkeypatch):
    monkeypatch.setattr(grooming_store, "_CACHE", {})
    monkeypatch.setattr(grooming_store, "_PARTS", {})


def _groom() -> GroomData:
    data = GroomData(groups=[Group(id="g", name="G"), Group(id="h", name="H", visible=False)],
                     locks=[Lock(id=1, name="g_01", group="g", root=(0.0, 0.0, 0.0), length=0.2, handles=4,
                                 spine=[(0.0, 0.0, 0.0), (0.1, 0.01, 0.0), (0.2, 0.02, 0.0)], tilt=[0.0, 0.3, 0.1],
                                 widths=[1.0, 1.2, 0.8]),
                            Lock(id=2, name="g_02", group="g", root=(1.0, 0.0, 0.0), length=0.2, excluded=True),
                            Lock(id=3, name="h_01", group="h", root=(2.0, 0.0, 0.0), length=0.3),
                            Lock(id=4, name="g_03", group="g", root=(3.0, 0.0, 0.0), length=0.25, visible=False)])
    data.add_drawn_lock("g", [(0.5, 0.0, 0.0), (0.5, -0.1, 0.0), (0.5, -0.2, 0.01)], 2.0, 0.6, 0.3, name="g_drawn")
    return data


# ---------------------------------------------------------------------------
# OL2: the split's diff reads the kept groom
# ---------------------------------------------------------------------------
def test_split_inputs_changed_reads_the_kept_groom_and_finds_what_the_copy_found(monkeypatch):
    node = _Node(_groom())
    kept = ga.view_data(node)                    # the network's cooks keep it, legacy parms in the key
    before = kept.to_json()
    edited = ga.read_data(node)
    edited.lock(3).group = "g"                   # a split input
    edited.lock(1).name = "renamed"              # not one
    edited.locks = [lk for lk in edited.locks if lk.id != 2]      # gone
    got = ga._split_inputs_changed(node, edited)
    assert got == {2, 3}
    assert ga.view_data(node) is kept and kept.to_json() == before    # neither parsed again nor changed
    # 041164f read a copy keyed without the legacy parms: the same set
    monkeypatch.setattr(ga, "view_data", lambda n: grooming_store.read(n))
    assert ga._split_inputs_changed(node, edited) == got


def test_split_inputs_changed_without_a_split_or_with_an_unreadable_store_is_empty():
    node = _Node(_groom(), split="")
    assert ga._split_inputs_changed(node, ga.read_data(node)) == set()
    node = _Node(_groom())
    data = ga.read_data(node)
    node.p[config.DATA_PARM].set("{not json")
    assert ga._split_inputs_changed(node, data) == set()


# ---------------------------------------------------------------------------
# OL3: Edit points' pickable locks from the kept groom
# ---------------------------------------------------------------------------
@pytest.fixture()
def S(monkeypatch):
    from unittest import mock
    monkeypatch.setitem(sys.modules, "hou", sys.modules.get("hou") or mock.MagicMock())
    from apps.houdini import grooming_points_state as S
    return S


def _tool(S, node, picks=()):
    st = S.PointsTool.__new__(S.PointsTool)
    st.node = node
    st.picks = pk.Picks(list(picks))
    return st


@pytest.mark.parametrize("isolate, picks", [("", ()), ("", (2,)), ("1 2 3", ()), ("1 2 3", (2,))])
def test_pickable_keeps_the_kept_groom_and_picks_as_the_copy_did(S, monkeypatch, isolate, picks):
    node = _Node(_groom(), isolate=isolate)
    kept = ga.view_data(node)
    before = kept.to_json()
    st = _tool(S, node, picks)
    got = st.pickable()
    assert st.data is kept and kept.to_json() == before
    assert st.names == {lk.id: lk.name for lk in kept.locks}
    monkeypatch.setattr(ga, "view_data", ga.read_data)          # 041164f: a copy
    old = _tool(S, node, picks)
    assert old.pickable() == got and old.names == st.names and old.data.to_json() == before


# ---------------------------------------------------------------------------
# OL4: lock_handles from the kept groom
# ---------------------------------------------------------------------------
def _row(x0: float, n: int = 9, bend: float = 0.0) -> dict:
    t = np.linspace(0.0, 1.0, n)
    P = np.stack([x0 + bend * t * t, -0.2 * t, 0.01 * t], axis=1)
    T = np.gradient(P, axis=0)
    T /= np.linalg.norm(T, axis=1)[:, None]
    A = np.cross(T, (0.0, 0.0, 1.0))
    A /= np.linalg.norm(A, axis=1)[:, None]
    return {"P": P, "tangent": T, "axis": A, "prim": 0}


def test_lock_handles_from_the_kept_groom_are_the_copys(monkeypatch):
    data = _groom()
    drawn = data.locks[-1].id
    node = _Node(data)
    rows = {ga.NODE_SPINES_MEASURED: {1: _row(0.0), 2: _row(1.0, bend=0.05), 4: _row(3.0)},
            ga.NODE_SPINES: {1: _row(0.0, bend=0.02), 2: _row(1.0, bend=0.05), 3: _row(2.0), 4: _row(3.0),
                             drawn: _row(0.5, n=12)}}
    monkeypatch.setattr(ga, "_cooked", lambda n, name: name)
    monkeypatch.setattr(ga, "_spine_rows", lambda name: rows[name])
    kept = ga.view_data(node)
    before = kept.to_json()
    got = ga.lock_handles(node)
    some = ga.lock_handles(node, [2, drawn, 99])
    assert sorted(got) == [1, 2, 4, drawn]       # 3 has no measured row
    assert ga.view_data(node) is kept and kept.to_json() == before
    monkeypatch.setattr(ga, "view_data", ga.read_data)          # 041164f: a copy
    assert ga.lock_handles(node) == got and ga.lock_handles(node, [2, drawn, 99]) == some


# ---------------------------------------------------------------------------
# OL16: the face lists of some pieces
# ---------------------------------------------------------------------------
def _faces_geo(monkeypatch, prims):
    vpr = np.repeat(np.arange(len(prims)), [len(p) for p in prims]).astype(np.int64)
    vpt = np.concatenate([np.asarray(p, np.int64) for p in prims]) if prims else np.zeros(0, np.int64)
    monkeypatch.setattr(grooming_masks, "_vertex_tables", lambda geo: (vpr, vpt))
    return types.SimpleNamespace(intrinsicValue=lambda name: len(prims))


def test_piece_faces_of_some_pieces_are_the_full_builds(monkeypatch):
    # three pieces, quads and triangles, points shared inside a piece, the pieces' prims interleaved
    prims = [[0, 1, 2, 3], [4, 5, 6], [1, 2, 7, 8], [9, 10, 11, 12], [5, 6, 13], [8, 7, 14, 15]]
    of_point = np.asarray([0, 0, 0, 0, 2, 2, 2, 0, 0, 1, 1, 1, 1, 2, 0, 0], np.int64)
    geo = _faces_geo(monkeypatch, prims)
    full = ga._piece_faces(geo, of_point)
    assert sorted(full) == [0, 1, 2]
    for only in (None, set(), {0}, {2}, {1, 2}, {0, 1, 2}, {5}, {0, 7}):
        got = ga._piece_faces(geo, of_point, only)
        assert sorted(got) == sorted(k for k in full if only is None or k in only)
        for k, (pts, fcs) in got.items():
            assert pts.dtype == full[k][0].dtype and np.array_equal(pts, full[k][0]) and fcs == full[k][1]
    assert ga._piece_faces(_faces_geo(monkeypatch, []), of_point[:0], {0}) == {}


# ---------------------------------------------------------------------------
# OL19: each piece's box in bulk
# ---------------------------------------------------------------------------
class _Mesh:
    """The `pieces` SOP's geometry: 041164f read it per value, the fix in bulk."""

    def __init__(self, piece, P):
        self.piece = [int(k) for k in piece]
        self.P = [float(v) for p in P for v in p]

    def pointIntAttribValues(self, name):
        assert name == "piece"
        return tuple(self.piece)

    def pointFloatAttribValues(self, name):
        assert name == "P"
        return tuple(self.P)

    def pointIntAttribValuesAsString(self, name, int_type=None):
        assert name == "piece" and int_type == "Int64"
        return np.asarray(self.piece, np.int64).tobytes()

    def pointFloatAttribValuesAsString(self, name, float_type=None):
        assert name == "P" and float_type == "Float64"
        return np.asarray(self.P, np.float64).tobytes()


class _Prims:
    def __init__(self, ints: dict, floats: dict = (), strings: dict = (), spines=()):
        self.ints, self.floats, self.strings = dict(ints), dict(floats), dict(strings)
        self.spines = list(spines)

    def findPrimAttrib(self, name):
        return object() if name in self.ints or name in self.floats or name in self.strings else None

    def primIntAttribValues(self, name):
        return tuple(self.ints[name])

    def primFloatAttribValues(self, name):
        return tuple(self.floats[name])

    def primStringAttribValues(self, name):
        return tuple(self.strings[name])

    def prims(self):
        def prim(pts):
            return types.SimpleNamespace(vertices=lambda: [
                types.SimpleNamespace(point=lambda p=p: types.SimpleNamespace(position=lambda p=p: p)) for p in pts])
        return [prim(pts) for pts in self.spines]


class _PiecesNode:
    def __init__(self, mesh):
        self.mesh = mesh

    def node(self, name):
        assert name == "pieces"
        return None if self.mesh is None else types.SimpleNamespace(geometry=lambda: self.mesh)


class _Math:
    """`math` with `dist` noting the boxes it is given."""

    def __init__(self):
        self.seen = []

    def __getattr__(self, name):
        return getattr(math, name)

    def dist(self, p, q):
        d = math.dist(p, q)
        self.seen.append((p, q, d))
        return d


def _winding_041164f(node, assign_geo, unit_cm: float):
    """041164f's `_winding`, its per-point loop as it was."""
    pieces = node.node("pieces")
    if pieces is None:
        return []
    mesh = pieces.geometry()
    of_point = mesh.pointIntAttribValues("piece")
    at = mesh.pointFloatAttribValues("P")
    lo: dict = {}
    hi: dict = {}
    for i, k in enumerate(of_point):
        p = at[3 * i:3 * i + 3]
        lo[k] = [min(a, b) for a, b in zip(lo.get(k, p), p)]
        hi[k] = [max(a, b) for a, b in zip(hi.get(k, p), p)]
    spines = ga._cooked(node, ga.NODE_SPINES_RAW)
    names = {i: n for i, n in zip(ga._prim_values(assign_geo, "piece", "i"), ga._prim_values(assign_geo, "name", "s"))}
    out = []
    for prim, k, length in zip(spines.prims(), ga._prim_values(spines, "piece", "i"),
                               ga._prim_values(spines, "length", "f")):
        size = ga.math.dist(lo[k], hi[k]) if k in lo else 0.0
        if size <= 0.0 or length / size <= config.WINDING_LEN_OVER_SIZE:
            continue
        turn = logic.spine_turn([tuple(v.point().position()) for v in prim.vertices()])
        if logic.winds(turn, length / size) and names.get(k):
            out.append((names[k], length * unit_cm, length / size))
    return out


def _same(a, b) -> bool:
    """Equal values of the same types, NaN equal to NaN."""
    if type(a) is not type(b):
        return False
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, float) and math.isnan(a):
        return math.isnan(b)
    return a == b


NAN, INF = float("nan"), float("inf")


def _random_mesh(seed: int, n: int, pieces: int, odd: float):
    rng = np.random.default_rng(seed)
    piece = rng.integers(-1, pieces, n)
    P = rng.normal(0.0, 0.3, (n, 3))
    P[rng.random((n, 3)) < odd] = NAN
    P[rng.random((n, 3)) < odd / 2] = INF
    P[rng.random((n, 3)) < odd / 2] = -INF
    P[rng.random((n, 3)) < odd] = 0.0
    P[rng.random((n, 3)) < odd] = -0.0
    return piece.tolist(), P.tolist()


MESHES = {
    "none": None,
    "no points": ([], []),
    "one point": ([3], [(0.1, 0.2, 0.3)]),
    "one piece": ([0, 0, 0], [(0.0, 0.0, 0.0), (0.2, -0.1, 0.05), (-0.1, 0.3, 0.0)]),
    "nan first and later": ([5, 2, 5, 2, 5, 2],
                            [(NAN, 0.0, 1.0), (0.0, 0.0, 0.0), (0.4, NAN, -1.0), (1.0, NAN, 2.0), (0.2, 0.3, 0.4),
                             (NAN, 1.0, NAN)]),
    "all nan": ([1, 1], [(NAN, NAN, NAN), (NAN, NAN, NAN)]),
    "inf and signed zeros": ([0, 1, 0, 1, 0], [(-0.0, INF, 0.0), (0.0, -0.0, -INF), (0.0, -INF, -0.0),
                                               (-0.0, 0.0, 0.5), (-0.0, 0.0, 0.0)]),
    "degenerate pieces": ([4, 4, 7, 7, 7], [(0.5, 0.5, 0.5)] * 5),
    "ids past 32 bits": ([2 ** 33, 5, 2 ** 33, -(2 ** 40)], [(0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.3, 0.2, 0.1),
                                                           (0.5, 0.5, 0.5)]),
    "random": _random_mesh(1, 4000, 60, 0.0),
    "random odd values": _random_mesh(2, 3000, 40, 0.01),
}


@pytest.mark.parametrize("which", sorted(MESHES))
def test_winding_boxes_in_bulk_are_the_loops(monkeypatch, which):
    got = MESHES[which]
    mesh = None if got is None else _Mesh(*got)
    ks = sorted(set(mesh.piece)) if mesh else []
    on_mesh = ks + [k + 1000 for k in ks[:2]] + [-5]          # spines whose piece the mesh lacks too
    spines = _Prims({"piece": on_mesh}, floats={"length": [0.3 + 0.01 * i for i in range(len(on_mesh))]},
                    spines=[[(0.0, 0.0, 0.0), (0.0, 0.1, 0.0), (0.05, 0.15, 0.0)]] * len(on_mesh))
    assign = _Prims({"piece": on_mesh[:-1]}, strings={"name": [f"hair_{i:02d}" for i in range(len(on_mesh) - 1)]})
    node = _PiecesNode(mesh)
    monkeypatch.setattr(ga, "hou", types.SimpleNamespace(numericData=types.SimpleNamespace(Float64="Float64",
                                                                                         Int64="Int64")))
    monkeypatch.setattr(ga, "_cooked", lambda n, name: spines if name == ga.NODE_SPINES_RAW else None)
    monkeypatch.setattr(config, "WINDING_LEN_OVER_SIZE", -1.0)         # every box's ratio reaches the output
    monkeypatch.setattr(logic, "winds", lambda turn, ratio: True)
    runs = []
    for fn in (ga._winding, _winding_041164f):
        m = _Math()
        monkeypatch.setattr(ga, "math", m)
        runs.append((fn(node, assign, 100.0), m.seen))
    (new, new_boxes), (old, old_boxes) = runs
    assert _same(new, old) and _same(new_boxes, old_boxes)
    # a box's 0.0 may come out -0.0 (equal values, the tie's other zero); the size measured from it is the same float
    assert repr(new) == repr(old) and repr([b[2] for b in new_boxes]) == repr([b[2] for b in old_boxes])
    if mesh is not None and mesh.piece:
        assert len(new_boxes) == len(ks)          # every piece of the mesh has its box
