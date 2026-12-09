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
