"""Territory (docs/plans/grooming_territory.md, the user's picks 2026-12-08): a lock's territory is its root oval plus
its Spread walked along the skin; where territories overlap the locks Share by default; Take, Strength and Territory
layers only arbitrate. Pure logic (`logic.territory_*`), no Houdini."""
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
    reach = logic.territory_reach(P, groups, roots, radii, groups_of, spread, adj)
    return logic.territory_owners(P, groups, roots, radii, groups_of, reach, **kw)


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
    reach = logic.territory_reach(P, ["g"] * 10, {1: (5.0, 0, 0)}, {1: oval(0.5)}, {1: "g"}, {1: 5.0}, adj)
    assert sorted(reach[1].tolist()) == [0, 1, 2, 3, 4, 5, 6]


def test_spread_none_is_unlimited_within_the_linked_group():
    P = [(float(i), 0.0, 0.0) for i in range(10)]
    adj = logic.Adjacency(10, [(i, i + 1) for i in range(9) if i != 6], P)
    reach = logic.territory_reach(P, ["g"] * 10, {1: (5.0, 0, 0)}, {1: oval(0.5)}, {1: "g"}, {1: None}, adj)
    assert sorted(reach[1].tolist()) == [0, 1, 2, 3, 4, 5, 6]


def test_reach_stays_in_the_lock_group():
    P, G, adj = strip(10)
    G = ["a"] * 5 + ["b"] * 5
    reach = logic.territory_reach(P, G, {1: (3.0, 0, 0)}, {1: oval(0.5)}, {1: "a"}, {1: 10.0}, adj)
    assert sorted(reach[1].tolist()) == [0, 1, 2, 3, 4]


def test_oval_on_no_prim_takes_the_nearest_prim_of_its_group():
    P, G, adj = strip(10)
    reach = logic.territory_reach(P, G, {1: (3.4, 5.0, 0)}, {1: oval(0.1)}, {1: "g"}, {1: 0.0}, adj)
    assert reach[1].tolist() == [3]


def test_overlap_shares_by_default_with_no_weights():
    P, G, adj = strip()
    own, w = owners_of(P, G, adj, {1: (5.0, 0, 0), 2: (8.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)}, {1: 2.0, 2: 2.0})
    assert own[6] == [1, 2] and own[7] == [2, 1]           # both; nearest root first
    assert all(x == [] for x in w)                         # equal strength: divided evenly, nothing stored


def test_take_wins_outside_ovals_by_distance_over_strength():
    P, G, adj = strip()
    roots, radii = {1: (5.0, 0, 0), 2: (11.0, 0, 0)}, {1: oval(1.0), 2: oval(1.0)}
    own, _w = owners_of(P, G, adj, roots, radii, {1: 6.0, 2: 6.0}, take={1, 2})
    assert own[7] == [1] and own[9] == [2] and own[8] in ([1], [2])
    own, _w = owners_of(P, G, adj, roots, radii, {1: 6.0, 2: 6.0}, take={1, 2}, strength={1: 3.0})
    assert own[9] == [1]                                   # d 4 / 3 beats d 2 / 1


def test_take_beats_share_inside_another_lock_oval():
    """the user's call (2026-12-08): Take wins where shapes overlap, inside a Share lock's oval too"""
    P, G, adj = strip()
    own, _w = owners_of(P, G, adj, {1: (5.0, 0, 0), 2: (8.0, 0, 0)}, {1: oval(1.0), 2: oval(1.0)}, {1: 6.0, 2: 0.0},
                        take={1})
    assert own[7] == [1] and own[8] == [1] and own[9] == [1]
    assert own[5] == [1]


def test_take_wins_where_two_root_ovals_overlap_at_spread_zero():
    P, G, adj = strip()
    roots, radii = {1: (5.0, 0, 0), 2: (7.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)}
    own, _w = owners_of(P, G, adj, roots, radii, {1: 0.0, 2: 0.0})
    assert own[6] == [1, 2] or own[6] == [2, 1]             # Share both: an overlap
    own, _w = owners_of(P, G, adj, roots, radii, {1: 0.0, 2: 0.0}, take={2})
    assert own[6] == [2] and own[5] == [1] and own[7] == [2]
    own, _w = owners_of(P, G, adj, roots, radii, {1: 0.0, 2: 0.0}, take={1, 2}, strength={1: 3.0})
    assert own[6] == [1]                                   # both Take: least d / e (1 / 3 beats 1 / 1)


def test_share_adds_its_full_density_where_it_overlaps():
    """divisors: 1 for every owner of a new split (Share adds), none for one owner"""
    P, G, adj = strip()
    reach = logic.territory_reach(P, G, {1: (5.0, 0, 0), 2: (7.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)},
                                  {1: "g", 2: "g"}, {1: 0.0, 2: 0.0}, adj)
    own, w, div = logic.territory_owners(P, G, {1: (5.0, 0, 0), 2: (7.0, 0, 0)}, {1: oval(1.5), 2: oval(1.5)},
                                         {1: "g", 2: "g"}, reach, with_divs=True)
    assert sorted(own[6]) == [1, 2] and div[6] == [1.0, 1.0]
    assert own[5] == [1] and div[5] == []
    assert all(x == [] for x in w)


def test_baked_owners_still_divide_and_a_new_owner_adds():
    """an older scene's baked split keeps dividing among its own owners; a lock that is not baked there adds"""
    P, G, adj = strip(12)
    old = [[], [1], [1], [1, 2], [2], [2], [], [3], [3, 1], [3], [], []]
    roots = {1: (2.0, 0, 0), 2: (4.0, 0, 0), 3: (8.0, 0, 0)}
    radii = {l: oval(0.4) for l in roots}
    masks = logic.territory_bake(old, sorted(roots))
    divide = {l: [v > 0 for v in masks[l]] for l in roots}
    gof = {l: "g" for l in roots}
    reach = logic.territory_reach(P, G, roots, radii, gof, {l: None for l in roots}, adj)
    own, w, div = logic.territory_owners(P, G, roots, radii, gof, reach, mask=masks, divide=divide, with_divs=True)
    assert [sorted(o) for o in own] == [sorted(o) for o in old]
    assert all(x == [] for x in div)                        # every owner baked: the split's own count divides
    roots4 = {**roots, 4: (3.0, 0, 0)}
    radii4 = {**radii, 4: oval(0.4)}
    gof4 = {**gof, 4: "g"}
    reach4 = logic.territory_reach(P, G, roots4, radii4, gof4, {**{l: None for l in roots}, 4: 0.0}, adj)
    own, w, div = logic.territory_owners(P, G, roots4, radii4, gof4, reach4, mask=masks, divide=divide,
                                         with_divs=True)
    assert own[3] == [4, 1, 2] or sorted(own[3]) == [1, 2, 4]
    got = dict(zip(own[3], div[3]))
    assert got == {4: 1.0, 1: 2.0, 2: 2.0}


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


def test_bake_reproduces_owners():
    """old scenes: one white mask per lock where it owns skin, unlimited Spread, Share: the same owners"""
    P, G, adj = strip(12)
    old = [[], [1], [1], [1, 2], [2], [2], [], [3], [3, 1], [3], [], []]
    roots = {1: (2.0, 0, 0), 2: (4.0, 0, 0), 3: (8.0, 0, 0)}
    radii = {l: oval(0.4) for l in roots}
    masks = logic.territory_bake(old, sorted(roots))
    reach = logic.territory_reach(P, G, roots, radii, {l: "g" for l in roots}, {l: None for l in roots}, adj)
    own, w = logic.territory_owners(P, G, roots, radii, {l: "g" for l in roots}, reach, mask=masks)
    assert [sorted(o) for o in own] == [sorted(o) for o in old]
    assert all(x == [] for x in w)


def test_bake_gives_every_lock_a_mask_even_without_skin():
    masks = logic.territory_bake([[1], []], [1, 2])
    assert list(masks[1]) == [1.0, 0.0] and list(masks[2]) == [0.0, 0.0]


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
    take = {2, 5}
    reach0 = logic.territory_reach(P, G, roots, radii, gof, spread, adj)
    own0, _ = logic.territory_owners(P, G, roots, radii, gof, reach0, take=take)
    lists0 = logic.territory_reach_lists(reach0, n)
    for trial in range(20):
        lid = rnd.choice(sorted(roots))
        roots2 = dict(roots)
        roots2[lid] = (rnd.uniform(0, 11), rnd.uniform(0, 4), 0.0)
        spread2 = dict(spread)
        spread2[lid] = rnd.choice([0.0, 1.0, 2.5])
        idx, own_at, lists_at = logic.territory_update(P, G, roots2, radii, gof, spread2, adj, lists0, {lid},
                                                       take=take)
        full_reach = logic.territory_reach(P, G, roots2, radii, gof, spread2, adj)
        full, _ = logic.territory_owners(P, G, roots2, radii, gof, full_reach, take=take)
        own1 = [list(o) for o in own0]
        lists1 = [list(x) for x in lists0]
        for i, o, rl in zip(idx, own_at, lists_at):
            own1[i] = o
            lists1[i] = rl
        assert own1 == full
        assert lists1 == logic.territory_reach_lists(full_reach, n)
        roots, spread, own0, lists0 = roots2, spread2, own1, lists1


def test_local_update_touches_only_the_changed_lock_area():
    P, G, adj = strip(40)
    roots = {1: (5.0, 0, 0), 2: (30.0, 0, 0)}
    radii = {1: oval(1.0), 2: oval(1.0)}
    gof = {1: "g", 2: "g"}
    lists0 = logic.territory_reach_lists(logic.territory_reach(P, G, roots, radii, gof, {1: 1.0, 2: 1.0}, adj), 40)
    roots2 = {**roots, 1: (7.0, 0, 0)}
    idx, _own, _l = logic.territory_update(P, G, roots2, radii, gof, {1: 1.0, 2: 1.0}, adj, lists0, {1})
    assert set(idx) == set(range(3, 10))


def test_an_oval_change_of_a_lock_without_limit_redecides_only_its_two_ovals():
    # a baked lock (Spread no limit) reaches its whole group: Width re-decides only where its oval's inside changed
    P, G, adj = strip(40)
    roots = {1: (5.0, 0, 0), 2: (30.0, 0, 0)}
    radii = {1: oval(1.0), 2: oval(1.0)}
    gof = {1: "g", 2: "g"}
    spread = {1: None, 2: None}
    reach0 = logic.territory_reach(P, G, roots, radii, gof, spread, adj)
    lists0 = logic.territory_reach_lists(reach0, 40)
    own0, _w = logic.territory_owners(P, G, roots, radii, gof, reach0, take={2})
    radii2 = {**radii, 1: oval(3.0)}
    idx, own, lists = logic.territory_update(P, G, roots, radii2, gof, spread, adj, lists0, {1}, take={2},
                                             oval_only={1: oval(1.0)})
    assert set(idx) == set(range(2, 9))
    full_reach = logic.territory_reach(P, G, roots, radii2, gof, spread, adj)
    full, _w = logic.territory_owners(P, G, roots, radii2, gof, full_reach, take={2})
    own1 = [list(o) for o in own0]
    for i, o in zip(idx, own):
        own1[i] = o
    assert own1 == full
    # a Take lock's distance counts everywhere: no shortcut for it
    idx, _own, _l = logic.territory_update(P, G, roots, radii, gof, spread, adj, lists0, {2}, take={2},
                                           oval_only={2: oval(2.0)})
    assert len(idx) == 40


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
    reach0 = logic.territory_reach(P, G, roots, radii, gof, spread, adj)
    own0, w0 = logic.territory_owners(P, G, roots, radii, gof, reach0, take=take, strength=strength, mask=mask)
    lists0 = logic.territory_reach_lists(reach0, n)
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
        got = logic.territory_update(P, G, roots2, radii, gof, spread2, adj, lists0, {lid}, take=take2,
                                     strength=strength2, mask=mask, with_weights=True, before={lid: was})
        idx, own_at, lists_at, w_at = got
        full_reach = logic.territory_reach(P, G, roots2, radii, gof, spread2, adj)
        full, fw = logic.territory_owners(P, G, roots2, radii, gof, full_reach, take=take2, strength=strength2,
                                          mask=mask)
        own1, w1, lists1 = [list(o) for o in own0], [list(x) for x in w0], [list(x) for x in lists0]
        for i, o, rl, ww in zip(idx, own_at, lists_at, w_at):
            own1[i], lists1[i], w1[i] = o, rl, ww
        assert own1 == full, (trial, kind, lid)
        assert w1 == fw, (trial, kind, lid)
        assert lists1 == logic.territory_reach_lists(full_reach, n)
        small += len(idx) < n
        roots, spread, strength, take, own0, w0, lists0 = roots2, spread2, strength2, take2, own1, w1, lists1
    assert small > 30


def test_a_root_move_of_a_baked_lock_redecides_its_skin_and_ovals_only():
    P, G, adj = strip(40)
    roots = {1: (5.0, 0, 0), 2: (30.0, 0, 0)}
    radii = {1: oval(1.0), 2: oval(1.0)}
    gof = {1: "g", 2: "g"}
    spread = {1: None, 2: None}
    mask = {1: [1.0 if 3 <= i <= 9 else 0.0 for i in range(40)], 2: [1.0 if i >= 25 else 0.0 for i in range(40)]}
    lists0 = logic.territory_reach_lists(logic.territory_reach(P, G, roots, radii, gof, spread, adj), 40)
    roots2 = {**roots, 1: (6.0, 0, 0)}
    idx, _o, _l = logic.territory_update(P, G, roots2, radii, gof, spread, adj, lists0, {1}, mask=mask,
                                         before={1: (roots[1], radii[1], False, 1.0)})
    assert set(idx) == set(range(3, 10))


# ---- t168: stacked Exclusive locks (Helen's hair_bang_07, its roots split under Exclusive) ----

def _stack(monkeypatch, on=True, divide=True):
    from tools.fx.grooming import config
    monkeypatch.setattr(config, "TERRITORY_STACKED", on)
    monkeypatch.setattr(config, "TERRITORY_STACKED_DIVIDE", divide)
    P, G, adj = strip(50)
    # 7: a wide oval (bang_07); 2: a small one on the same root (bang_01, a lower id wins the tie at d 0); 3: a small
    # one rooted inside 7's oval; 4 / 5: side by side
    roots = {7: (10.0, 0, 0), 2: (10.0, 0, 0), 3: (13.0, 0, 0), 4: (30.0, 0, 0), 5: (33.5, 0, 0)}
    radii = {7: oval(4.5), 2: oval(1.5), 3: oval(1.5), 4: oval(2.5), 5: oval(2.5)}
    spread = {lid: 0.0 for lid in roots}
    return owners_of(P, G, adj, roots, radii, spread, take=set(roots), with_divs=True)


def test_today_a_small_oval_rooted_inside_takes_the_wide_locks_middle(monkeypatch):
    own, _w, _d = _stack(monkeypatch, on=False)
    mine = [i for i, o in enumerate(own) if 7 in o]
    assert 10 not in mine and len(mine) < 9                 # the root and the middle went to 2 / 3


def test_stacked_exclusive_locks_each_keep_their_whole_oval(monkeypatch):
    own, _w, divs = _stack(monkeypatch)
    assert [i for i, o in enumerate(own) if 7 in o] == list(range(6, 15))     # all of 7's oval, one piece
    assert [i for i, o in enumerate(own) if 2 in o] == [9, 10, 11]
    assert [i for i, o in enumerate(own) if 3 in o] == [12, 13, 14]
    assert sorted(own[10]) == [2, 7] and divs[10] == [2.0, 2.0]                # divided: as dense as one lock
    assert own[7] == [7] and divs[7] == []


def test_stacked_exclusive_locks_add_when_asked(monkeypatch):
    own, _w, divs = _stack(monkeypatch, divide=False)
    assert sorted(own[13]) == [3, 7] and divs[13] == [1.0, 1.0]


def test_side_by_side_exclusive_locks_still_cut_their_overlap(monkeypatch):
    """roots outside each other's oval: one owner a prim, as before (least d / e)"""
    own, _w, _d = _stack(monkeypatch)
    for i in range(28, 36):
        assert len(own[i]) == 1
    assert own[31] == [4] and own[32] == [5]
