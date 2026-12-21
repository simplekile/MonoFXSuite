"""Root area (docs/plans/grooming_territory.md, the user's picks 2026-12-08): a lock's root area is its root oval plus
its Spread walked along the skin; where root areas overlap the locks Share by default; Take, Strength and Root area
layers only arbitrate. Pure logic (`logic.root_area_*`), no Houdini."""
import math

import pytest

from tools.fx.grooming import logic

Z = (0.0, 0.0, 1.0)


def strip(n=40, step=1.0, group="g"):
    """prims along x at y = 0 (a strip of skin, normal +z), linked to their neighbours"""
    P = [(i * step, 0.0, 0.0) for i in range(n)]
    adj = logic.Adjacency(n, [(i, i + 1) for i in range(n - 1)], P)
    return P, [group] * n, adj


def oval(r):
    return logic.Oval((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), r, r)


def owners_of(P, groups, adj, roots, radii, spread, groups_of=None, **kw):
    groups_of = groups_of or {lid: "g" for lid in roots}
    reach = logic.root_area_reach(P, groups, roots, radii, groups_of, spread, adj)
    return logic.root_area_owners(P, groups, roots, radii, groups_of, reach, **kw)


def test_spread_zero_is_the_oval_only():
    P, G, adj = strip()
    own, _w = owners_of(P, G, adj, {1: (5.0, 0, 0), 2: (20.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)}, {1: 0.0, 2: 0.0})
    assert [i for i, o in enumerate(own) if 1 in o] == [4, 5, 6]
    assert [i for i, o in enumerate(own) if 2 in o] == [19, 20, 21]
    assert sum(1 for o in own if not o) == 40 - 6          # no lock reaches: bare


def test_spread_walks_along_the_skin_from_the_oval():
    P, G, adj = strip()
    own, _w = owners_of(P, G, adj, {1: (5.0, 0, 0)}, {1: oval(1.5)}, {1: 2.0})
    assert [i for i, o in enumerate(own) if 1 in o] == [2, 3, 4, 5, 6, 7, 8]


def test_spread_does_not_jump_a_gap_in_the_skin():
    """measured along linked prims: a straight-line neighbour across a cut is not reached"""
    P = [(float(i), 0.0, 0.0) for i in range(10)]
    adj = logic.Adjacency(10, [(i, i + 1) for i in range(9) if i != 6], P)     # cut between 6 and 7
    reach = logic.root_area_reach(P, ["g"] * 10, {1: (5.0, 0, 0)}, {1: oval(0.5)}, {1: "g"}, {1: 5.0}, adj)
    assert sorted(reach[1].tolist()) == [0, 1, 2, 3, 4, 5, 6]


def test_reach_stays_in_the_lock_group():
    P, G, adj = strip(10)
    G = ["a"] * 5 + ["b"] * 5
    reach = logic.root_area_reach(P, G, {1: (3.0, 0, 0)}, {1: oval(0.5)}, {1: "a"}, {1: 10.0}, adj)
    assert sorted(reach[1].tolist()) == [0, 1, 2, 3, 4]


def test_oval_on_no_prim_takes_the_nearest_prim_of_its_group():
    P, G, adj = strip(10)
    reach = logic.root_area_reach(P, G, {1: (3.4, 5.0, 0)}, {1: oval(0.1)}, {1: "g"}, {1: 0.0}, adj)
    assert reach[1].tolist() == [3]


def test_overlap_shares_by_default_with_no_weights():
    P, G, adj = strip()
    own, w = owners_of(P, G, adj, {1: (5.0, 0, 0), 2: (8.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)}, {1: 2.0, 2: 2.0})
    assert own[6] == [1, 2] and own[7] == [2, 1]           # both; nearest root first
    assert all(x == [] for x in w)                         # equal strength: divided evenly, nothing stored


def test_split_cuts_the_overlap_by_distance_over_strength():
    P, G, adj = strip()
    roots, radii = {1: (5.0, 0, 0), 2: (11.0, 0, 0)}, {1: oval(1.0), 2: oval(1.0)}
    split = {1: (1.0, 0.0), 2: (1.0, 0.0)}                  # (Edge, Stack)
    own, _w, dv = owners_of(P, G, adj, roots, radii, {1: 6.0, 2: 6.0}, overlap=split, with_divs=True)
    assert own[7] == [1] and own[9] == [2] and dv[7] == [] and dv[9] == []
    assert sorted(own[8]) == [1, 2] and dv[8] == pytest.approx([2.0, 2.0])     # a tie: half each
    own, _w = owners_of(P, G, adj, roots, radii, {1: 6.0, 2: 6.0}, overlap=split, strength={1: 3.0})
    assert own[9] == [1]                                   # 3 / 4 beats 1 / 2


def test_blend_shares_the_overlap_by_claim():
    P, G, adj = strip()
    roots, radii = {1: (5.0, 0, 0), 2: (9.0, 0, 0)}, {1: oval(1.0), 2: oval(1.0)}
    own, _w, dv = owners_of(P, G, adj, roots, radii, {1: 6.0, 2: 6.0}, overlap={1: (0.0, 0.0), 2: (0.0, 0.0)},
                            with_divs=True)
    # prim 6: d 1 and 3, claims 1 and 1 / 3: shares 3 / 4 and 1 / 4
    assert own[6] == [1, 2] and dv[6] == pytest.approx([4.0 / 3.0, 4.0])


def test_win_next_to_add_shares_about_80_20():
    """the user's OK (2026-12-11): Win (Strength 4, Edge 0, Stack 0) next to an Add lock shares by claim"""
    P, G, adj = strip()
    roots, radii = {1: (5.0, 0, 0), 2: (9.0, 0, 0)}, {1: oval(1.0), 2: oval(1.0)}
    own, _w, dv = owners_of(P, G, adj, roots, radii, {1: 6.0, 2: 6.0}, overlap={1: (0.0, 0.0), 2: (0.0, 1.0)},
                            strength={1: 4.0}, with_divs=True)
    assert own[7] == [1, 2] and dv[7] == pytest.approx([1.25, 5.0])            # equal distance: 80 / 20


def test_add_next_to_add_keeps_full_density_whatever_the_edge():
    P, G, adj = strip()
    roots, radii = {1: (5.0, 0, 0), 2: (7.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)}
    own, w, dv = owners_of(P, G, adj, roots, radii, {1: 0.0, 2: 0.0}, overlap={1: (1.0, 1.0), 2: (0.3, 1.0)},
                           with_divs=True)
    assert sorted(own[6]) == [1, 2] and dv[6] == [1.0, 1.0]


def test_overlap_shares_by_hand():
    f = logic.overlap_shares([1.0, 1.0], [0.0, 0.0], [1.0, 1.0])
    assert f == [1.0, 1.0]
    f = logic.overlap_shares([4.0, 1.0], [0.0, 0.0], [0.0, 1.0])
    assert f == pytest.approx([0.8, 0.2])
    f = logic.overlap_shares([2.0, 1.0], [1.0, 0.0], [0.0, 0.0])
    assert f == pytest.approx([1.0, 0.0], abs=1e-9)
    f = logic.overlap_shares([1.0, 1.0, 1.0], [0.0, 0.0, 0.0], [1.0, 1.0, 0.0])   # two adders and a sharer
    assert f == pytest.approx([0.5, 0.5, 1.0 / 3.0])


def test_presets_and_the_root_guard():
    from tools.fx.grooming import config
    for name, vals in config.OVERLAP_PRESETS.items():
        assert logic.overlap_preset(*vals) == name
    assert logic.overlap_preset(1.0, 0.5, 0.0) == "custom"
    assert logic.overlap_preset(3.0, 1.0, 1.0) == "add"
    guard = {n: logic.keeps_roots_out(*v) for n, v in config.OVERLAP_PRESETS.items()}
    assert guard == {"add": False, "blend": False, "split": True, "win": True}


def test_share_adds_its_full_density_where_it_overlaps():
    """divisors: 1 for every owner of a new split (Share adds), none for one owner"""
    P, G, adj = strip()
    reach = logic.root_area_reach(P, G, {1: (5.0, 0, 0), 2: (7.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)},
                                  {1: "g", 2: "g"}, {1: 0.0, 2: 0.0}, adj)
    own, w, div = logic.root_area_owners(P, G, {1: (5.0, 0, 0), 2: (7.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)},
                                         {1: "g", 2: "g"}, reach, with_divs=True)
    assert sorted(own[6]) == [1, 2] and div[6] == [1.0, 1.0]
    assert own[5] == [1] and div[5] == []
    assert all(x == [] for x in w)


def test_share_joins_inside_another_oval():
    P, G, adj = strip()
    own, _w = owners_of(P, G, adj, {1: (5.0, 0, 0), 2: (8.0, 0, 0)}, {1: oval(1.0), 2: oval(1.0)}, {1: 6.0, 2: 0.0})
    assert own[8] == [2, 1]


def test_mask_black_keeps_the_lock_out_but_not_of_its_oval():
    P, G, adj = strip()
    m = [0.0] * 40
    own, _w = owners_of(P, G, adj, {1: (5.0, 0, 0)}, {1: oval(1.0)}, {1: 3.0}, mask={1: m})
    assert [i for i, o in enumerate(own) if o] == [4, 5, 6]


def test_share_weights_follow_strength_times_mask():
    P, G, adj = strip()
    m = [0.5] * 40
    own, w = owners_of(P, G, adj, {1: (5.0, 0, 0), 2: (8.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)}, {1: 3.0, 2: 3.0},
                       strength={2: 2.0}, mask={1: m})
    i = 7
    assert own[i] == [2, 1]
    assert w[i] == pytest.approx([2.0, 0.5])


def test_local_update_equals_full():
    import random
    rnd = random.Random(3)
    n = 60
    P = [(float(i % 12), float(i // 12), 0.0) for i in range(n)]
    pairs = [(i, i + 1) for i in range(n) if (i + 1) % 12 and i + 1 < n] + [(i, i + 12) for i in range(n - 12)]
    adj = logic.Adjacency(n, pairs, P)
    G = ["g"] * n
    roots = {l: (rnd.uniform(0, 11), rnd.uniform(0, 4), 0.0) for l in range(1, 7)}
    radii = {l: oval(rnd.uniform(0.4, 1.5)) for l in roots}
    spread = {l: rnd.choice([0.0, 1.0, 2.5]) for l in roots}
    gof = {l: "g" for l in roots}
    take = {2: (1.0, 0.0), 5: (0.0, 0.0)}      # (Edge, Stack): a Split and a Blend lock among Add locks
    reach0 = logic.root_area_reach(P, G, roots, radii, gof, spread, adj)
    own0, _ = logic.root_area_owners(P, G, roots, radii, gof, reach0, overlap=take)
    lists0 = logic.root_area_reach_lists(reach0, n)
    for trial in range(20):
        lid = rnd.choice(sorted(roots))
        roots2 = dict(roots)
        roots2[lid] = (rnd.uniform(0, 11), rnd.uniform(0, 4), 0.0)
        spread2 = dict(spread)
        spread2[lid] = rnd.choice([0.0, 1.0, 2.5])
        idx, own_at, lists_at = logic.root_area_update(P, G, roots2, radii, gof, spread2, adj, lists0, {lid},
                                                       overlap=take)
        full_reach = logic.root_area_reach(P, G, roots2, radii, gof, spread2, adj)
        full, _ = logic.root_area_owners(P, G, roots2, radii, gof, full_reach, overlap=take)
        own1 = [list(o) for o in own0]
        lists1 = [list(x) for x in lists0]
        for i, o, rl in zip(idx, own_at, lists_at):
            own1[i] = o
            lists1[i] = rl
        assert own1 == full
        assert lists1 == logic.root_area_reach_lists(full_reach, n)
        roots, spread, own0, lists0 = roots2, spread2, own1, lists1


def test_local_update_touches_only_the_changed_lock_area():
    P, G, adj = strip(40)
    roots = {1: (5.0, 0, 0), 2: (30.0, 0, 0)}
    radii = {1: oval(1.0), 2: oval(1.0)}
    gof = {1: "g", 2: "g"}
    lists0 = logic.root_area_reach_lists(logic.root_area_reach(P, G, roots, radii, gof, {1: 1.0, 2: 1.0}, adj), 40)
    roots2 = {**roots, 1: (7.0, 0, 0)}
    idx, _own, _l = logic.root_area_update(P, G, roots2, radii, gof, {1: 1.0, 2: 1.0}, adj, lists0, {1})
    assert set(idx) == set(range(3, 10))


def _grid(n=72, w=12):
    P = [(float(i % w), float(i // w), 0.0) for i in range(n)]
    pairs = [(i, i + 1) for i in range(n) if (i + 1) % w and i + 1 < n] + [(i, i + w) for i in range(n - w)]
    return P, ["g"] * n, logic.Adjacency(n, pairs, P)


def test_local_update_with_inputs_before_equals_full_on_baked_locks():
    # `before` (t160): a baked lock (Spread no limit, a mask of its old skin) whose root, Take, Strength or Spread
    # changed re-decides only where it grew before or grows now, and gives the full split's owners, weights and lists
    import random
    rnd = random.Random(11)
    P, G, adj = _grid()
    n = len(P)
    ids = list(range(1, 8))
    roots = {l: (rnd.uniform(0, 11), rnd.uniform(0, 5), 0.0) for l in ids}
    radii = {l: oval(rnd.uniform(0.4, 1.4)) for l in ids}
    spread = {l: (None if l % 2 else rnd.choice([0.0, 1.0, 2.5])) for l in ids}
    gof = {l: "g" for l in ids}
    mask = {l: [1.0 if rnd.random() < 0.25 else 0.0 for _ in range(n)] for l in ids if l % 2}
    strength = {l: 1.0 for l in ids}
    take = {3}
    ov = lambda t: {l: (1.0, 0.0) for l in t}        # noqa: E731  the Split locks
    reach0 = logic.root_area_reach(P, G, roots, radii, gof, spread, adj)
    own0, w0 = logic.root_area_owners(P, G, roots, radii, gof, reach0, overlap=ov(take), strength=strength,
                                      mask=mask)
    lists0 = logic.root_area_reach_lists(reach0, n)
    small = 0
    for trial in range(60):
        lid = rnd.choice(ids)
        was = (roots[lid], radii[lid], lid in take, strength[lid])
        roots2, spread2, strength2, take2 = dict(roots), dict(spread), dict(strength), set(take)
        kind = trial % 4
        if kind == 0:
            roots2[lid] = (roots[lid][0] + rnd.uniform(-2, 2), roots[lid][1] + rnd.uniform(-2, 2), 0.0)
        elif kind == 1:
            take2 ^= {lid}
        elif kind == 2:
            strength2[lid] = rnd.choice([0.0, 0.5, 1.0, 2.0])
        else:
            spread2[lid] = rnd.choice([None, 0.0, 1.0, 2.5])
        got = logic.root_area_update(P, G, roots2, radii, gof, spread2, adj, lists0, {lid}, overlap=ov(take2),
                                     strength=strength2, mask=mask, with_weights=True, before={lid: was})
        idx, own_at, lists_at, w_at = got
        full_reach = logic.root_area_reach(P, G, roots2, radii, gof, spread2, adj)
        full, fw = logic.root_area_owners(P, G, roots2, radii, gof, full_reach, overlap=ov(take2), strength=strength2,
                                          mask=mask)
        own1, w1, lists1 = [list(o) for o in own0], [list(x) for x in w0], [list(x) for x in lists0]
        for i, o, rl, ww in zip(idx, own_at, lists_at, w_at):
            own1[i], lists1[i], w1[i] = o, rl, ww
        assert own1 == full, (trial, kind, lid)
        assert w1 == fw, (trial, kind, lid)
        assert lists1 == logic.root_area_reach_lists(full_reach, n)
        small += len(idx) < n
        roots, spread, strength, take, own0, w0, lists0 = roots2, spread2, strength2, take2, own1, w1, lists1
    assert small > 30
