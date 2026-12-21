"""Note 49, Influence Mode Overlap: logic.overlap_owners / owner_weights."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tools.fx.grooming import logic  # noqa: E402

np = pytest.importorskip("numpy")

# a strip of 11 skin points on x = 0..10, one group "g"
PTS = [(float(x), 0.0, 0.0) for x in range(11)]
GRP = ["g"] * 11
ROOTS = {1: (2.0, 0.0, 0.0), 2: (8.0, 0.0, 0.0), 3: (5.0, 0.0, 0.0)}
GROUPS = {1: "g", 2: "g", 3: "g"}


def _compete(ids):
    roots = {k: v for k, v in ROOTS.items() if k in ids}
    return logic.region_owners(PTS, roots, {k: 0.0 for k in roots}, GROUPS, GRP)


def test_w2c_carry_keeps_weights_with_their_owners(monkeypatch):
    """grooming_scalp.carry_owners: each owner's weight comes along from the old point it came by; a prim given an
    owner without a weight gets [] (evenly)."""
    from apps.houdini import grooming_masks as gm, grooming_scalp as gs

    def nearest(a, b):
        a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
        return ((a[:, None, :] - b[None, :, :]) ** 2).sum(2).argmin(1)

    monkeypatch.setattr(gm, "_nearest", nearest)
    old = [(0.0, 0, 0), (1.0, 0, 0), (2.0, 0, 0), (3.0, 0, 0)]
    owners = [[1], [1, 3], [2, 3], [2]]
    dists = [[0.1], [0.1, 0.2], [0.1, 0.3], [0.1]]
    weights = [[], [1.0, 0.5], [1.0, 1.0], []]
    o, d, w = gs.carry_owners(old, owners, dists, [(1.0, 0, 0), (2.0, 0, 0)], weights=weights)
    assert o[0][:2] == [1, 3] and w[0][:2] == [1.0, 0.5]
    assert all(len(wi) in (0, len(oi)) for oi, wi in zip(o, w))
    o, d, w = gs.carry_owners(old, owners, dists, [(0.4, 0, 0), (2.6, 0, 0)], weights=weights)
    assert w == [[], []] or all(len(wi) in (0, len(oi)) for oi, wi in zip(o, w))
    o2, d2 = gs.carry_owners(old, owners, dists, [(1.0, 0, 0), (2.0, 0, 0)])
    assert o2 == gs.carry_owners(old, owners, dists, [(1.0, 0, 0), (2.0, 0, 0)], weights=weights)[0]
