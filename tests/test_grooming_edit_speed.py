"""t169 edit speed: the bulk forms give exactly what the per-lock forms they replace gave."""
from __future__ import annotations

import random

import numpy as np

from apps.houdini import grooming_masks as gm


def _loop_tables(owner_lists, n_prims, vertex_prim, vertex_point):
    """`_region_tables` before t169: a pass over the scalp per lock."""
    prims_of: dict[int, list[int]] = {}
    for pr, own in enumerate(owner_lists):
        for lock_id in own:
            prims_of.setdefault(lock_id, []).append(pr)
    by_lock, verts = {}, {}
    inside = np.zeros(n_prims, dtype=bool)
    owners = np.zeros(n_prims, dtype=np.float32)
    for lock_id, prims in prims_of.items():
        inside[:] = False
        inside[prims] = True
        owners[prims] += 1
        verts[lock_id] = np.nonzero(inside[vertex_prim])[0]
        by_lock[lock_id] = np.unique(vertex_point[verts[lock_id]])
    return {k: np.asarray(v, dtype=np.int64) for k, v in prims_of.items()}, verts, by_lock, owners


def test_region_split_tables_equal_the_per_lock_loop():
    rnd = random.Random(7)
    for trial in range(60):
        n_prims = rnd.randint(0, 120)
        n_pts = rnd.randint(4, 200)
        corners = [rnd.choice((3, 4)) for _ in range(n_prims)]
        vertex_prim = np.repeat(np.arange(n_prims, dtype=np.int64), corners)
        vertex_point = np.asarray([rnd.randrange(n_pts) for _ in range(len(vertex_prim))], np.int64)
        if trial % 3 == 0 and len(vertex_prim):         # vertices not grouped by prim
            perm = np.asarray(rnd.sample(range(len(vertex_prim)), len(vertex_prim)))
            vertex_prim, vertex_point = vertex_prim[perm], vertex_point[perm]
        locks = rnd.sample(range(200), rnd.randint(1, 12))
        lists = []
        for _ in range(n_prims):
            own = [rnd.choice(locks) for _ in range(rnd.choice((0, 1, 1, 2, 3)))]
            lists.append(tuple(own))                     # a lock listed twice on a prim stays twice
        want = _loop_tables(lists, n_prims, vertex_prim, vertex_point)
        got = gm.region_split_tables(np, lists, n_prims, vertex_prim, vertex_point)
        for w, g in zip(want[:3], got[:3]):
            assert list(w) == list(g)                    # the same locks in the same order
            for k in w:
                assert w[k].dtype == g[k].dtype
                assert np.array_equal(w[k], g[k])
        assert got[3].dtype == np.float32 and np.array_equal(want[3], got[3])


def _loop_divisors(owner_lists, weights, divs):
    """`_region_tables`' divisor loop before t169."""
    divisor: dict[int, list[float]] = {}
    for pr, own in enumerate(owner_lists):
        w = weights[pr] if weights is not None else ()
        dv = divs[pr] if divs is not None else ()
        for k, lock_id in enumerate(own):
            if len(dv) == len(own) and own:
                d = float(dv[k])
            else:
                d = (sum(w) / max(w[k], 1e-6)) if len(w) == len(own) and own else float(len(own))
            divisor.setdefault(lock_id, []).append(d)
    return {k: np.asarray(v, dtype=np.float64) for k, v in divisor.items()}


def test_region_divisors_equal_the_loop():
    rnd = random.Random(11)
    for trial in range(80):
        n = rnd.randint(0, 150)
        locks = rnd.sample(range(300), rnd.randint(1, 15))
        lists = [tuple(rnd.choice(locks) for _ in range(rnd.choice((0, 1, 2, 3, 5, 9, 12)))) for _ in range(n)]

        def side(p_match):
            rows = []
            for own in lists:
                r = rnd.random()
                m = len(own) if r < p_match else rnd.randint(0, 4)
                rows.append(tuple(rnd.choice((0.0, 1e-7, rnd.random(), rnd.uniform(0, 7))) for _ in range(m)))
            return rows

        weights = side(0.6) if trial % 4 != 1 else None
        divs = side(0.5) if trial % 4 != 2 else None
        want = _loop_divisors(lists, weights, divs)
        got = gm.region_divisors(np, lists, weights, divs)
        assert set(want) == set(got)
        for k in want:
            assert got[k].dtype == np.float64 and np.array_equal(want[k], got[k]), (trial, k)


# --- t169 round 2: the automatic roots' key holds everything their steps read of the lock -------------------------

def _build_src():
    from pathlib import Path
    return (Path(__file__).resolve().parents[1] / "tools" / "fx" / "grooming" / "build_hda.py").read_text("utf-8")


def _vex(src, name):
    import re
    i = src.index("\n" + name + " = ") + 1
    m = re.search(r"\n(?=[A-Z_][A-Z0-9_]* = )", src[i + 5:])
    body = src[i:i + 5 + m.start()]
    for part in re.findall(r"\b(VEX_[A-Z0-9_]+)\b", body.split("=", 1)[1]):     # VEX_X = VEX_Y + ...: the parts too
        if part != name and ("\n" + part + " = ") in src:
            body += _vex(src, part)
    return body


# the steps that make a lock's automatic roots: node name -> (its VEX, which input is the lock's begin prim)
_AUTO_STEPS = {"region_cut": ("VEX_REGION_CUT", 1), "region_frame": ("VEX_REGION_FRAME", 1),
               "region_join": ("VEX_REGION_JOIN", 1), "region_start": ("VEX_REGION_START", 1),
               "region_density": ("VEX_REGION_DENSITY", None), "root_pick": ("VEX_ROOT_PICK", 2)}


def test_the_automatic_roots_key_lists_every_read_of_the_lock():
    import re
    from apps.houdini import grooming_adapter as ga
    src = _build_src()
    listed = set(ga.AUTO_PRIM_ATTRIBS) | set(ga.AUTO_OVAL_ATTRIBS) | {"strand_factor", "drag_seg"}   # f, drag
    # the steps are wired as listed (the begin input where the table says)
    for node, (var, begin) in _AUTO_STEPS.items():
        m = re.search(r'_wrangle\(sub, "%s", %s, \w+, \[([^\]]*)\]\)' % (node, var), src)
        assert m, node
        ins = [x.strip() for x in m.group(1).split(",")]
        assert (ins.index("begin") if "begin" in ins else None) == begin, (node, ins)
    for node, (var, begin) in _AUTO_STEPS.items():
        if begin is None:
            continue
        body = _vex(src, var)
        prims = set(re.findall(r'\b(?:prim|hasprimattrib)\(\s*%d\s*,\s*"(\w+)"' % begin, body))
        points = set(re.findall(r'\b(?:point|primuv|haspointattrib)\(\s*%d\s*,\s*"(\w+)"' % begin, body))
        assert prims <= listed, (node, sorted(prims - listed))
        assert points <= set(ga.AUTO_POINT_ATTRIBS), (node, sorted(points - set(ga.AUTO_POINT_ATTRIBS)))
        # no read by a name held in a variable, which the lines above could not see
        assert not re.search(r'\b(?:prim|point|primuv)\(\s*%d\s*,\s*[^"\s]' % begin, body), node
    # hairgen's expressions (between hairgen and root_pick in the build)
    seg = src[src.index('hairgen = _node(sub, "hairgen::2.0", "hairgen"'):src.index('pick = _wrangle(sub, "root_pick"')]
    reads = set(re.findall(r'prim\("\.\./foreach_begin", 0, "(\w+)"', seg))
    assert reads <= listed, sorted(reads - listed)


def test_the_made_mesh_verb_runs_the_wrangles_own_vex_on_named_locks():
    """t169 round 4: cook_made_mesh runs made_mesh_vex's VEX as a verb over the spine prims it names: the loop it
    restricts is there once, and channels become the node's values."""
    from apps.houdini import grooming_adapter as ga
    src = _build_src()
    body = _vex(src, "VEX_DRAWN_CARDS")
    assert body.count(ga._MADE_LOOP) == 1

    class _Parm:
        def __init__(self, v):
            self.v = v

        def eval(self):
            return self.v

        def evalAsString(self):
            return str(self.v)

    class _Top:
        def parm(self, name):
            return {"mesh_sides": _Parm("4"), "unit_cm": _Parm(2.5)}.get(name)

    code = ga._made_code(_Top(), 'int N = atoi(chs("../mesh_sides")); float u = chf("../unit_cm");\n' + ga._MADE_LOOP + "}")
    assert 'atoi("4")' in code and "float u = 2.5;" in code
    assert ga._MADE_LOOP not in code and 'foreach (int pr; mm_only)' in code
    # the network: the Python SOP made_mesh and the wrangle holding the VEX, never cooked
    assert '_wrangle(sub, "made_mesh_vex", VEX_DRAWN_CARDS, DETAIL' in src
    assert 'cards = _node(sub, "python", "made_mesh"' in src

