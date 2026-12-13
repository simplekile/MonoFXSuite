"""t200 (OL21, OL5): the scene's first Measure, first Width / Depth handle and first uneven handle add an attribute to
every spine, at a default the network reads as it reads no attribute. The locks they did not change keep their keys:
the hair's (cook_lock_keys: `cache_key`, `auto_key`) and the made mesh's (made_shared_key / made_lock_keys). No
Houdini: the key code on stand-in geometry, and the VEX's reads of those attributes, read for read."""
from __future__ import annotations

import importlib
import re
import sys
import types

import numpy as np

from apps.houdini import grooming_adapter as ga
from apps.houdini import grooming_masks
from tools.fx.grooming import config


def _mod(name):
    """Import a module that imports hou at the top (nothing of hou is used here)."""
    if "hou" in sys.modules:
        return importlib.import_module(name)
    sys.modules["hou"] = types.ModuleType("hou")
    try:
        return importlib.import_module(name)
    finally:
        del sys.modules["hou"]


build_hda = _mod("tools.fx.grooming.build_hda")

_HOU = types.SimpleNamespace(attribData=types.SimpleNamespace(Float="Float", Int="Int", String="String"),
                             attribType=types.SimpleNamespace(Prim="Prim", Point="Point", Global="Global"),
                             nodeBySessionId=lambda sid: object(), Error=Exception)


class _A:
    def __init__(self, name, kind, size=1, array=False):
        self._name, self._kind, self._size, self._array = name, kind, size, array

    def name(self):
        return self._name

    def dataType(self):
        return self._kind

    def size(self):
        return self._size

    def isArrayType(self):
        return self._array


class _Prim:
    def __init__(self, geo, row):
        self.geo, self.row = geo, row

    def attribValue(self, a):
        attr, vals = self.geo.pr[a if isinstance(a, str) else a.name()]
        v = vals[self.row]
        return tuple(v) if attr.isArrayType() else v


class _Geo:
    """Spines as hou.Geometry gives them to the key code: polylines of consecutive points, attributes by name."""

    def __init__(self, counts):
        self.counts = list(counts)
        self.pt: dict = {}
        self.pr: dict = {}

    def copy(self):
        g = _Geo(self.counts)
        g.pt = {k: (a, list(v)) for k, (a, v) in self.pt.items()}
        g.pr = {k: (a, list(v)) for k, (a, v) in self.pr.items()}
        return g

    def point(self, name, values, size=1):
        self.pt[name] = (_A(name, "Float", size), list(values))
        return self

    def prim(self, name, kind, values, array=False, size=1):
        self.pr[name] = (_A(name, kind, size, array), list(values))
        return self

    def points_of(self, row):
        start = sum(self.counts[:row])
        return range(start, start + self.counts[row])

    def vertex_tables(self):
        return (np.repeat(np.arange(len(self.counts), dtype=np.int64), self.counts),
                np.arange(sum(self.counts), dtype=np.int64))

    def intrinsicValue(self, name):
        return {"pointcount": sum(self.counts), "primitivecount": len(self.counts)}[name]

    def pointAttribs(self):
        return [a for a, _ in self.pt.values()]

    def primAttribs(self):
        return [a for a, _ in self.pr.values()]

    def globalAttribs(self):
        return []

    def findPointAttrib(self, name):
        return self.pt[name][0] if name in self.pt else None

    def findPrimAttrib(self, name):
        return self.pr[name][0] if name in self.pr else None

    def findGlobalAttrib(self, name):
        return None

    def iterPrims(self):
        return [_Prim(self, i) for i in range(len(self.counts))]

    def pointFloatAttribValuesAsString(self, name):
        return np.asarray(self.pt[name][1], np.float32).tobytes()

    def primFloatAttribValuesAsString(self, name):
        return np.asarray(self.pr[name][1], np.float32).tobytes()

    def primIntAttribValuesAsString(self, name):
        return np.asarray(self.pr[name][1], np.int32).tobytes()

    def primFloatAttribValues(self, name):
        return tuple(float(x) for x in np.asarray(self.pr[name][1], np.float32).ravel())

    def primIntAttribValues(self, name):
        return tuple(int(x) for x in self.pr[name][1])

    def primStringAttribValues(self, name):
        return tuple(self.pr[name][1])

    def primFloatListAttribValues(self, name):
        return tuple(tuple(float(np.float32(x)) for x in r) for r in self.pr[name][1])

    def primIntListAttribValues(self, name):
        return tuple(tuple(int(x) for x in r) for r in self.pr[name][1])

    def addAttrib(self, kind, name, default):
        if name not in self.pr:
            dt = "String" if isinstance(default, str) else "Float" if isinstance(default, float) else "Int"
            self.pr[name] = (_A(name, dt), [default] * len(self.counts))

    def setPrimStringAttribValues(self, name, values):
        self.pr[name] = (self.pr[name][0], list(values))

    setPrimIntAttribValues = setPrimFloatAttribValues = setPrimStringAttribValues


def _spines():
    """Three locks of 4, 5 and 4 points, with what the hair and the made mesh read of them."""
    counts = (4, 5, 4)
    g = _Geo(counts)
    n = sum(counts)
    rng = np.random.default_rng(3)
    g.point("P", [tuple(float(v) for v in r) for r in rng.normal(size=(n, 3))], 3)
    g.point("tangentu", [(0.0, -1.0, 0.0)] * n, 3)
    g.point("lock_axis", [(1.0, 0.0, 0.0)] * n, 3)
    g.point("lock_width", [float(v) for v in rng.uniform(0.5, 2.0, n)])
    g.point("lock_thick", [float(v) for v in rng.uniform(0.2, 0.8, n)])
    g.point("curveu", [float(v) for v in np.concatenate([np.linspace(0, 1, c) for c in counts])])
    g.prim(config.ATTR_LOCK_ID, "Int", [11, 12, 13])
    g.prim("piece", "Int", [0, 1, 2])
    g.prim("drawn", "Int", [0, 0, 0])
    g.prim("name", "String", ["hair_a", "hair_b", "hair_c"])
    g.prim("group", "String", ["hair"] * 3)
    g.prim("density", "Float", [1.0, 1.5, 2.0])
    g.prim("depth_min", "Float", [0.2] * 3)
    g.prim("root", "Float", [(0.0, 1.0, 0.0), (1.0, 1.0, 0.0), (2.0, 1.0, 0.0)], size=3)
    for name in (config.ATTR_EDIT_TILT, config.ATTR_EDIT_WIDTH, config.ATTR_EDIT_THICK):
        g.prim(name, "Float", [()] * 3, array=True)
    return g


# ---- OL21: the hair (cook_lock_keys) ---------------------------------------------------------------------------------

def _measure(g, row, flip=None, rails=False, cx=0.25):
    """What inject_measured adds once lock `row` is measured: prim `measured` / `mesh_piece` on every spine, point
    meas_cx / meas_cy (0 off the measured lock; -0 on a flipped root, spine_flip), the rails while a record has some."""
    n_prims, n = len(g.counts), sum(g.counts)
    g.prim(ga.ATTR_MEASURED, "Int", [int(i == row) for i in range(n_prims)])
    g.prim(ga.ATTR_MESH_PIECE, "Int", [0, 1, 2])
    cxs, cys = [0.0] * n, [0.0] * n
    for p in g.points_of(row):
        cxs[p], cys[p] = cx, -0.125
    if flip is not None:
        for p in g.points_of(flip):
            cys[p] = -0.0
    g.point("meas_cx", cxs)
    g.point("meas_cy", cys)
    if rails:
        g.prim(ga.ATTR_RAILS, "Float", [(2.0, 1.0, 0.1, 0.2, 0.3) if i == row else () for i in range(n_prims)],
               array=True)
        g.prim(ga.ATTR_RAIL_N, "Int", [3 if i == row else 0 for i in range(n_prims)])
    return g


class _Top:
    def evalParm(self, name):
        return "hair" if name == ga.PARM_DISPLAY_EFF else 0

    def parm(self, name):
        return None

    def sessionId(self):
        return 4242


class _In:
    def __init__(self, geo):
        self.geo = geo

    def geometry(self):
        return self.geo


class _Sop:
    def __init__(self, geo):
        self.geo, self.top = geo, _Top()

    def parent(self):
        return self.top

    def geometry(self):
        return self.geo

    def inputs(self):
        return [None, _In(_Geo(())), _In(_Geo(()))]


def _hair_keys(monkeypatch, geo):
    """(cache_key, auto_key) per spine of `geo`, as lock_keys writes them."""
    monkeypatch.setattr(ga, "hou", _HOU)
    for name, fn in (("_refuse_stale_split", lambda *a: None), ("_definition_stamp", lambda top: "def"),
                     ("_key_parms", lambda top: []), ("undo_cache_limit", lambda top: 1 << 40),
                     ("hair_cache", lambda: cache)):
        monkeypatch.setattr(ga, name, fn)
    monkeypatch.setattr(grooming_masks, "lock_mask_keys", lambda preview: ([], [], []))
    monkeypatch.setattr(grooming_masks, "_vertex_tables", lambda g: g.vertex_tables())
    cache = ga.LockCache(sizer=lambda v: 1)
    ga.cook_lock_keys(_Sop(geo))
    return list(geo.pr["cache_key"][1]), list(geo.pr["auto_key"][1])


def test_the_first_measure_keeps_the_hair_keys_of_every_lock_it_did_not_measure(monkeypatch):
    keys0, auto0 = _hair_keys(monkeypatch, _spines())
    for kw in ({}, {"rails": True}, {"flip": 2}, {"rails": True, "flip": 0}):
        keys, auto = _hair_keys(monkeypatch, _measure(_spines(), 1, **kw))
        assert [keys[0], keys[2]] == [keys0[0], keys0[2]], kw
        assert [auto[0], auto[2]] == [auto0[0], auto0[2]], kw
        assert keys[1] != keys0[1] and auto[1] != auto0[1], kw          # the measured lock: its record is in both


def test_a_measured_locks_record_is_in_its_hair_key(monkeypatch):
    base = _hair_keys(monkeypatch, _measure(_spines(), 1, rails=True))[0]
    assert _hair_keys(monkeypatch, _measure(_spines(), 1, rails=True, cx=0.5))[0][1] != base[1]    # its centre
    g = _measure(_spines(), 1, rails=True)
    g.pr[ga.ATTR_RAILS][1][1] = (2.0, 1.0, 0.1, 0.2, 0.4)
    assert _hair_keys(monkeypatch, g)[0][1] != base[1]                                               # its rails
    assert _hair_keys(monkeypatch, _measure(_spines(), 1))[0][1] != base[1]                          # rails or none
    # a record of all zeros (no centre, no rails) still keys apart from no record: `measured` 1 grows it as drawn
    g = _measure(_spines(), 1, cx=0.0)
    for p in g.points_of(1):
        g.pt["meas_cy"][1][p] = 0.0
    keys0 = _hair_keys(monkeypatch, _spines())[0]
    assert _hair_keys(monkeypatch, g)[0][1] != keys0[1]
    # values a lock without a record never has (a centre off 0) are in its key all the same
    g = _measure(_spines(), 1)
    g.pt["meas_cx"][1][0] = 0.5
    assert _hair_keys(monkeypatch, g)[0][0] != keys0[0]


def test_the_key_rule_of_the_measured_record():
    assert {"measured", "rail_d", "rail_n"} <= ga._KEY_SKIP_ATTRIBS
    assert ga._KEY_MEASURED_POINT_ATTRIBS == ("meas_cx", "meas_cy")
    assert (ga.ATTR_MEASURED, ga.ATTR_RAILS, ga.ATTR_RAIL_N) == ("measured", "rail_d", "rail_n")
    assert "measured" in ga.AUTO_PRIM_ATTRIBS                   # root_pick / region_join read it (edit_speed's test)


def _vex_strings():
    return {k: v for k, v in vars(build_hda).items() if k.startswith("VEX_") and isinstance(v, str)}


def test_the_network_reads_a_missing_measured_record_as_none():
    """What OL21 rests on: no step tests whether the record's attributes exist, `measured` / `rail_n` are read as
    values (0 when missing), `rail_d` only under rail_n > 0, and meas_cx / meas_cy move a section box by their value
    (0: no move) in the hair loop (sec_box), besides spine_flip (turns meas_cy over) and the made mesh."""
    src = open(build_hda.__file__, encoding="utf-8").read()
    assert not re.search(r'hasprimattrib\(\s*\w+\s*,\s*"(measured|rail_n|rail_d)"', src)
    for m in re.finditer(r'\w+\(\s*\w+\s*,\s*"(measured|rail_n)"', src):
        assert m.group(0).startswith("prim("), m.group(0)
    lines = src.split("\n")
    for i, line in enumerate(lines):
        if '"rail_d"' in line and "prim(" in line:
            assert any(re.search(r'prim\(\s*1\s*,\s*"rail_n"\s*,\s*0\s*\)\s*>\s*0', x) for x in lines[i - 2:i + 1]), line
    lib = build_hda.VEX_FX_SECTION_LIB
    readers = {k for k, v in _vex_strings().items() if re.search(r'"meas_c[xy]"', v.replace(lib, ""))}
    assert readers == {"VEX_SPINE_FLIP", "VEX_DRAWN_CARDS"}, readers
    assert lib.count('"meas_cx"') == 2 and lib.count('"meas_cy"') == 1
    assert "x0 += mx; x1 += mx; y0 += my; y1 += my;" in lib


def test_a_section_box_moved_by_a_zero_centre_is_the_same_box():
    """sec_box adds meas_c* x half the box to both ends; the strands take the box's centre and half size. A 0 centre
    (no record) gives the same float32 bits as no attribute, but for a box of exactly zero size (both ends +-0)."""
    rng = np.random.default_rng(7)
    f = np.float32
    for _ in range(4000):
        x0, x1 = sorted(f(v) for v in rng.normal(size=2) * rng.choice([1e-3, 1.0, 50.0]))
        for m in (f(0.0), f(-0.0)):
            s = m * f(0.5) * (x1 - x0)
            a0, a1 = x0 + s, x1 + s
            assert (f(0.5) * (a1 - a0)).tobytes() == (f(0.5) * (x1 - x0)).tobytes()
            assert (f(0.5) * (a0 + a1)).tobytes() == (f(0.5) * (x0 + x1)).tobytes()


# ---- OL5 (t199 P38): the made mesh (made_shared_key / made_lock_keys) -----------------------------------------------

def _made_keys(monkeypatch, spines, fx=None):
    monkeypatch.setattr(ga, "hou", _HOU)
    monkeypatch.setattr(grooming_masks, "_vertex_tables", lambda g: g.vertex_tables())
    names = set(build_hda.outline_reads()[0])
    shared = ga.made_shared_key(None, "code", spines, fx, names)
    return shared, ga.made_lock_keys(spines, fx, names, shared)[0]


def _with_fx(g):
    """The effects stack's geometry: the spines (as fx_stack gets them) and its arrays."""
    fx = g.copy()
    fx.prim("fx_sec", "Float", [(), (1.0, 0.0, 0.0), ()], array=True)
    return g, fx


def _sections(g, wf=None, tf=None, only_wf=False):
    """edit_section's factors: both attributes once a lock has a Width or Depth handle, 1 on every other lock."""
    n = sum(g.counts)
    for name, edits in ((config.ATTR_EDIT_WF, wf or {}), (config.ATTR_EDIT_TF, tf or {})):
        if only_wf and name == config.ATTR_EDIT_TF:
            continue
        vals = [1.0] * n
        for row, v in edits.items():
            for p in g.points_of(row):
                vals[p] = v
        g.point(name, vals)
    return g


def _shares(g, shares=None):
    """cook_assign's edit_share: on every spine once one lock has uneven handles, [] on the others."""
    g.prim(config.ATTR_EDIT_SHARE, "Float", [tuple((shares or {}).get(i, ())) for i in range(len(g.counts))],
           array=True)
    return g


def test_the_first_width_depth_or_uneven_handle_keeps_every_other_locks_made_mesh(monkeypatch):
    shared0, keys0 = _made_keys(monkeypatch, *_with_fx(_spines()))
    # the factors and shares at their defaults on every lock: nothing changes
    assert _made_keys(monkeypatch, *_with_fx(_shares(_sections(_spines())))) == (shared0, keys0)
    # a Width handle on lock 1, a Depth handle on lock 0, uneven handles on lock 2: only that lock's key moves
    for g, row in ((_sections(_spines(), wf={1: 1.3}), 1), (_sections(_spines(), tf={0: 0.7}), 0),
                   (_shares(_spines(), {2: (0.0, 0.4, 1.0)}), 2)):
        shared, keys = _made_keys(monkeypatch, *_with_fx(g))
        assert shared == shared0
        assert [k == k0 for k, k0 in zip(keys, keys0)] == [i != row for i in range(3)]
    # the effects' copy of the shares takes the same rule (fx_stack carries the spines' attributes)
    g, fx = _with_fx(_spines())
    assert _made_keys(monkeypatch, g, _shares(fx)) == (shared0, keys0)


def test_the_made_mesh_keys_the_factors_while_the_vex_would_read_them_otherwise(monkeypatch):
    shared0, _ = _made_keys(monkeypatch, *_with_fx(_spines()))
    # edit_wf without edit_tf: the VEX would read edit_tf as 0 there, so it is not a default
    assert _made_keys(monkeypatch, *_with_fx(_sections(_spines(), only_wf=True)))[0] != shared0


def test_the_made_mesh_reads_the_factors_and_shares_as_the_keys_say():
    """What OL5 rests on: VEX_DRAWN_CARDS reads edit_wf / edit_tf only as `hw ? point(...) : 1.0` and edit_share
    only as input 1's prim value (a missing array reads []); sec_box (which reads them otherwise) is not called."""
    lib = build_hda.VEX_TILT_FN + build_hda.VEX_FX_SECTION_LIB
    assert build_hda.VEX_DRAWN_CARDS.startswith(lib)
    body = build_hda.VEX_DRAWN_CARDS[len(lib):]
    assert "sec_box(" not in body
    assert body.count('"edit_wf"') == 2 and body.count('"edit_tf"') == 1 and body.count('"edit_share"') == 1
    assert 'int hw = haspointattrib(1, "edit_wf");' in body
    assert 'float fw = hw ? point(1, "edit_wf", p) : 1.0, ft = hw ? point(1, "edit_tf", p) : 1.0;' in body
    assert 'float sh_[] = prim(1, "edit_share", pr);' in body
    # the library functions the body calls read none of them (only sec_box does)
    sec_lib = build_hda.VEX_FX_SECTION_LIB
    start = sec_lib.index("function float[] sec_box(")
    sec_box = sec_lib[start:sec_lib.index("\n}\n", start) + 3]
    assert '"edit_' not in build_hda.VEX_TILT_FN + sec_lib.replace(sec_box, "")
    # edit_section adds both factors together, at 1
    sec = build_hda.VEX_EDIT_SECTION
    assert 'addpointattrib(0, "edit_wf", 1.0);\naddpointattrib(0, "edit_tf", 1.0);' in sec
    assert ga._MADE_ONE_F32 == np.float32(1.0).tobytes()
