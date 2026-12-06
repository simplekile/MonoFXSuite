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


def test_nothing_in_overlap_changes_nothing():
    own = _compete({1, 2})
    assert logic.overlap_owners(own, PTS, ROOTS, {}, GROUPS, GRP, None, set()) == own
    assert logic.owner_weights(own, set()) is None


def test_overlap_lock_shares_its_oval_and_mesh_points():
    own = _compete({1, 2})
    radii = {3: 1.0}                                   # footprint x = 4..6
    near = [[] for _ in PTS]
    for i in (7, 8):                                   # its mesh lies over x = 7, 8 too
        near[i] = [(0.2, 3)]
    stats = {}
    out = logic.overlap_owners(own, PTS, ROOTS, radii, GROUPS, GRP, near, {3}, stats=stats)
    got = [i for i, o in enumerate(out) if 3 in o]
    assert got == [4, 5, 6, 7, 8]
    for i in range(11):                                # the Compete owners stay, in their order
        assert out[i][: len(own[i])] == own[i]
    assert stats["overlap"][3] == {"points": 5, "shared": 5}
    assert own[5] == out[5][:-1]                       # input not changed
    assert 3 not in own[5]


def test_reach_mask_and_group_limit_the_mesh_points():
    own = _compete({1, 2})
    near = [[(0.1, 3)] for _ in PTS]
    out = logic.overlap_owners(own, PTS, ROOTS, {3: 0.0}, GROUPS, GRP, near, {3}, reach={3: 2.0})
    assert [i for i, o in enumerate(out) if 3 in o] == [3, 4, 5, 6, 7]
    mask = {3: np.array([0.0 if i < 5 else 1.0 for i in range(11)])}
    out = logic.overlap_owners(own, PTS, ROOTS, {3: 0.0}, GROUPS, GRP, near, {3}, influence_mask=mask)
    assert [i for i, o in enumerate(out) if 3 in o] == list(range(5, 11))
    grp = ["g"] * 6 + ["h"] * 5
    out = logic.overlap_owners(own, PTS, ROOTS, {3: 0.0}, GROUPS, grp, near, {3})
    assert [i for i, o in enumerate(out) if 3 in o] == list(range(6))


def test_overlap_lock_with_nothing_gets_its_nearest_point():
    own = _compete({1, 2})
    out = logic.overlap_owners(own, PTS, ROOTS, {3: 0.0}, GROUPS, GRP, None, {3})
    assert [i for i, o in enumerate(out) if 3 in o] == [5]


def test_oval_footprint():
    own = _compete({1, 2})
    ov = logic.Oval((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 2.0, 0.5)
    out = logic.overlap_owners(own, PTS, ROOTS, {3: ov}, GROUPS, GRP, None, {3})
    assert [i for i, o in enumerate(out) if 3 in o] == [3, 4, 5, 6, 7]


def test_weights_by_effective_influence():
    owners = [[1], [1, 3], [2, 3], [2]]
    w = logic.owner_weights(owners, {3}, influence={1: 1.0, 2: 1.0, 3: 0.5})
    assert w == [[], [1.0, 0.5], [1.0, 0.5], []]
    mask = {3: [1.0, 0.0, 1.0, 1.0]}
    w = logic.owner_weights(owners, {3}, influence={1: 0.0, 2: 1.0, 3: 1.0}, influence_mask=mask)
    assert w[1] == [1.0, 1.0]                          # all 0: evenly
    assert w[2] == [1.0, 1.0]
    assert logic.owner_weights([[1], [2]], {3}) is None


def test_an_overlap_lock_keeps_its_own_compete_skin_at_full_density():
    """The user's pick 2 after the L1-L5 repro (2026-12-06): skin an Overlap lock owns in the Compete split stays its
    own at full density (weighs as Compete); only skin it is added on over other owners is split by influence."""
    compete = [[3], [3], [1], [2], [1, 2]]
    owners = [[3], [3], [1, 3], [2], [1, 2]]          # lock 3 added over lock 1 at point 2
    w = logic.owner_weights(owners, {3}, influence={1: 1.0, 2: 1.0, 3: 0.5}, compete=compete)
    assert w == [[], [], [1.0, 0.5], [], []]
    assert logic.owner_weights(compete, {3}, influence={3: 0.5}, compete=compete) is None   # added nowhere
    # before pick 2 (no Compete owners given) an Overlap lock's points weigh by influence everywhere
    assert logic.owner_weights(owners, {3}, influence={1: 1.0, 2: 1.0, 3: 0.5})[0] == [0.5]


def test_listed_is_not_over_the_mesh_limit_decides():
    """region_mesh lists every lock of the group at every point: only a mesh within mesh_over of the nearest counts."""
    own = _compete({1, 2})
    near = [[(0.2, 1), (0.25, 3)] if i in (7, 8) else [(0.2, 1), (2.0, 3)] for i in range(11)]
    out = logic.overlap_owners(own, PTS, ROOTS, {3: 0.0}, GROUPS, GRP, near, {3}, mesh_over=0.1)
    assert [i for i, o in enumerate(out) if 3 in o] == [5, 7, 8]            # its root point (radius 0) and the mesh
    out = logic.overlap_owners(own, PTS, ROOTS, {3: 0.0}, GROUPS, GRP, near, {3}, mesh_over=0.1, mesh_over_max=0.22)
    assert [i for i, o in enumerate(out) if 3 in o] == [5]          # none over: only its root point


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
