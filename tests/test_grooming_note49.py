"""MONO Grooming v0.3 note 49 (the user, 2026-12-04; plan `docs/plans/grooming_v0_3.md` "W2 phase B part 2"): a lock's
root area is its section at the root handle, the oval Width x Depth turned by its tilt and laid on the skin; it is the
footprint of the skin split; the section floor goes (a warning instead). The pure parts."""
from __future__ import annotations

import math
import random

import numpy as np
import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import logic
from tools.fx.grooming.logic import Oval


def test_root_oval_lays_the_section_on_the_skin_and_turns_with_the_tilt():
    # a lock lying along +z on a skin facing +y, its width across (+x): width axis x, depth axis along the lock
    o = logic.root_oval((1, 0, 0), (0, 0, 1), (0, 1, 0), 0.0, 2.0, 0.6)
    assert np.allclose(o.a, (1, 0, 0)) and o.sa == pytest.approx(1.0) and o.sb == pytest.approx(0.3)
    assert abs(np.dot(o.a, o.b)) < 1e-12 and abs(np.dot(o.b, (0, 1, 0))) < 1e-12
    # a quarter turn of tilt about the tangent turns the width axis onto the minor axis (cross(t, a) = -y here),
    # which lies along the normal: laid on the skin it is degenerate, so the oval becomes a circle of the larger half
    q = logic.root_oval((1, 0, 0), (0, 0, 1), (0, 1, 0), math.pi / 2, 2.0, 0.6)
    assert q.sa == pytest.approx(1.0) and q.sb == pytest.approx(1.0)
    # a lock standing up from the skin (tangent = normal): a tilt turns the oval in the skin's plane
    s = logic.root_oval((1, 0, 0), (0, 1, 0), (0, 1, 0), math.pi / 2, 2.0, 0.6)
    assert np.allclose(np.abs(s.a), (0, 0, 1), atol=1e-12)


def test_footprint_covers_a_radius_or_an_oval():
    o = Oval((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, 0.3)
    r = (0.0, 0.0, 0.0)
    assert logic.footprint_covers((0.9, 0, 0), r, o) and not logic.footprint_covers((0, 0, 0.4), r, o)
    assert logic.footprint_covers((0, 0, 0.29), r, o)
    assert not logic.footprint_covers((0.0, 0, 0), r, Oval(o.a, o.b, 0.0, 0.3))        # a zero half covers nothing
    assert logic.footprint_covers((0, 0, 0.4), r, 0.5) and not logic.footprint_covers((0, 0, 0.6), r, 0.5)


def _scene(seed=3, n=600, locks=7):
    rng = random.Random(seed)
    pts = [(rng.uniform(-3, 3), 0.0, rng.uniform(-3, 3)) for _ in range(n)]
    roots = {i + 1: (rng.uniform(-2, 2), 0.0, rng.uniform(-2, 2)) for i in range(locks)}
    fps = {}
    for lid in roots:
        ang = rng.uniform(0, math.pi)
        a = (math.cos(ang), 0.0, math.sin(ang))
        fps[lid] = Oval(a, (-a[2], 0.0, a[0]), rng.uniform(0.2, 1.2), rng.uniform(0.05, 0.6))
    fps[1] = 0.7                                   # a lock still on a radius (mixed is allowed)
    groups = {lid: ("a" if lid % 2 else "b") for lid in roots}
    pg = ["a" if p[0] < 0.4 else "b" for p in pts]
    near = [[(abs(p[0] - roots[l][0]) + 0.1 * l, l) for l in roots] for p in pts]
    return pts, roots, fps, groups, pg, near


def test_region_owners_with_ovals_numpy_matches_the_reference():
    pts, roots, fps, groups, pg, near = _scene()
    a = logic._region_owners_numpy(pts, roots, fps, groups, pg, logic.MeshNear.from_lists(near), 0.05, True)
    b = logic._region_owners_python(pts, roots, fps, groups, pg, near, 0.05, True)
    assert a == b
    # every point a footprint covers goes to the locks covering it, nearest first
    for p, g, own in zip(pts, pg, a):
        cov = sorted((logic._dist(p, roots[l]), l) for l in roots if groups[l] == g and
                     logic.footprint_covers(p, roots[l], fps[l]))
        if cov:
            assert own == [l for _d, l in cov]


def test_a_narrow_oval_takes_less_skin_than_the_old_circle():
    pts, roots, fps, groups, pg, near = _scene(seed=5, n=2000, locks=4)
    circle = {lid: 0.6 for lid in roots}
    oval = {lid: Oval((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 0.6, 0.15) for lid in roots}
    def covered(fp):
        return sum(1 for p, g in zip(pts, pg) for l in roots if groups[l] == g and
                   logic.footprint_covers(p, roots[l], fp[l]))
    assert covered(oval) < 0.5 * covered(circle)


def test_footprint_owners_takes_the_oval_of_a_drawn_lock():
    xs, zs = np.meshgrid(np.linspace(-2, 2, 41), np.linspace(-2, 2, 41))
    P = np.stack([xs.ravel(), np.zeros(xs.size), zs.ravel()], 1)
    owners = [[7]] * len(P)
    o = Oval((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, 0.25)
    sel, gave = ga.footprint_owners(P, owners, (0, 0, 0), o)
    assert gave == [7] and all(logic.footprint_covers(P[i], (0, 0, 0), o) for i in sel)
    assert len(sel) == sum(1 for p in P if logic.footprint_covers(p, (0, 0, 0), o))
    # a drawn lock lying along +z on that skin: its oval is its width across, its depth along
    H = [(0.0, 0.0, 0.0), (0.0, 0.05, 0.05), (0.0, 0.08, 0.1)]
    d = ga.drawn_root_oval(P * 0.01, H, 100.0, 2.0, 0.6)
    assert d.sa == pytest.approx(0.01, rel=1e-3) and d.sb == pytest.approx(0.003, rel=1e-3)
    assert abs(d.a[0]) > 0.99



def test_weighted_split_gives_the_open_skin_by_oval_distance_over_influence():
    # two roots 1 apart on x, round ovals of half 0.1: lock 2's influence 3 x lock 1's moves the boundary to 0.25
    roots = {1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.1, 0.1), 2: Oval((1, 0, 0), (0, 0, 1), 0.1, 0.1)}
    pts = [(x, 0.0, 0.0) for x in (0.05, 0.2, 0.3, 0.6)]
    groups = {1: "g", 2: "g"}
    owners = logic.region_owners(pts, roots, ovals, groups, ["g"] * 4, influence={1: 1.0, 2: 3.0}, every_lock=False)
    assert owners == [[1], [1], [2], [2]]
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 4, every_lock=False) == [[1], [1], [1], [2]]
    # the oval's shape carries over: lock 1 long along x (0.4 x 0.1) reaches 4 x further along x than across
    ovals[1] = Oval((1, 0, 0), (0, 0, 1), 0.4, 0.1)
    owners = logic.region_owners([(0.7, 0, 0), (0.0, 0, 0.7)], roots, ovals, groups, ["g"] * 2,
                                 influence={1: 1.0, 2: 1.0}, every_lock=False)
    assert owners == [[1], [1]]       # x: 0.7 / 0.4 = 1.75 against lock 2's 0.3 / 0.1 = 3; z: 7 against 12.2
    owners = logic.region_owners([(0.9, 0, 0)], roots, ovals, groups, ["g"], influence={1: 1.0, 2: 1.0},
                                 every_lock=False)
    assert owners == [[2]]            # 2.25 against 1


def test_oval_distance_is_one_on_the_oval():
    o = Oval((1, 0, 0), (0, 0, 1), 0.4, 0.1)
    assert logic.oval_distance((0.4, 0, 0), (0, 0, 0), o) == pytest.approx(1.0)
    assert logic.oval_distance((0, 0.0, 0.1), (0, 0, 0), o) == pytest.approx(1.0)
    # t119: the normal part counts, over the larger half (an ellipsoid, not a cylinder through the head)
    assert logic.oval_distance((0, 0.3, 0.1), (0, 0, 0), o) == pytest.approx(1.25)
    assert logic.oval_distance((1, 0, 0), (0, 0, 0), Oval((1, 0, 0), (0, 0, 1), 0.0, 0.1)) == math.inf
    assert logic.oval_distance((0.3, 0.4, 0), (0, 0, 0), 0.5) == pytest.approx(1.0)
    assert logic.oval_distance((0.3, 0.4, 0), (0, 0, 0), 0.0) == math.inf


def test_an_oval_does_not_cover_skin_behind_it_along_its_normal():
    """t119 (drawn_01 on Helen's forehead took skin at the back of the head beside hair_back_18, 14 cm behind it
    along its normal: the oval was a cylinder). A point on the far side is not inside; one on the oval is."""
    o = Oval((1, 0, 0), (0, 0, 1), 0.01, 0.003)
    assert not logic.footprint_covers((0.0, -0.14, 0.0), (0, 0, 0), o)
    assert logic.footprint_covers((0.005, 0.0, 0.001), (0, 0, 0), o)
    got = logic.region_owners([(0.0, -0.14, 0.0)], {1: (0.0, 0.0, 0.0), 2: (0.0, -0.145, 0.0)},
                              {1: o, 2: Oval((1, 0, 0), (0, 0, 1), 0.01, 0.01)}, {1: "g", 2: "g"}, ["g"],
                              every_lock=False)
    assert got == [[2]]


def test_influence_zero_takes_only_the_oval_and_all_zero_leaves_the_open_skin_bare():
    roots = {1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.15, 0.15), 2: Oval((1, 0, 0), (0, 0, 1), 0.15, 0.15)}
    pts = [(0.1, 0.0, 0.0), (0.3, 0.0, 0.0), (0.9, 0.0, 0.0)]
    groups = {1: "g", 2: "g"}
    got = logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, influence={1: 0.0, 2: 1.0}, every_lock=False)
    assert got == [[1], [2], [2]]                 # lock 1 keeps its oval; its neighbour takes the open skin
    got = logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, influence={1: 0.0, 2: 0.0}, every_lock=False)
    assert got == [[1], [], [2]]                  # Influence 0 everywhere: the open skin is bare
    py = logic._region_owners_python(pts, roots, ovals, groups, ["g"] * 3, None, 0.0, False, {1: 0.0, 2: 0.0})
    assert py == got


def test_max_reach_leaves_far_skin_bare():
    """Max reach (lead, 2026-12-06): a straight-line distance from the root, not oval sizes; past it the lock is not
    there, by the weighted rule, the fallback or every_lock."""
    roots = {1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.1, 0.1), 2: Oval((1, 0, 0), (0, 0, 1), 0.1, 0.1)}
    pts = [(0.2, 0.0, 0.0), (0.45, 0.0, 0.0), (0.0, 0.0, 0.5)]
    groups = {1: "g", 2: "g"}
    kw = dict(influence={1: 1.0, 2: 1.0}, every_lock=False)
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, reach={1: 0.3, 2: 0.3}, **kw) ==         [[1], [], []]                             # 0.2 from lock 1; 0.45 / 0.55 and 0.5 / 1.12 past both reaches
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, reach={1: 0.3, 2: 0.6}, **kw) ==         [[1], [2], []]                            # lock 2 reaches 0.55
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, reach={1: 0.3, 2: None}, **kw) ==         [[1], [2], [2]]                           # None: no limit
    # the mesh limit's fallback (lock 2's mesh is the only one over the far point) stops at the reach too
    near = [[(0.0, 1)], [(0.0, 2)], [(0.0, 2)]]
    got = logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, near, reach={1: 0.3, 2: 0.6}, mesh_over=0.1,
                              **kw)
    assert got == [[1], [2], []]
    # every_lock: a lock whose nearest point lies past its reach gets none
    far = logic.region_owners(pts, {1: (0.0, 0.0, 0.0), 3: (5.0, 0.0, 0.0)}, {1: 0.1, 3: 0.1}, {1: "g", 3: "g"},
                              ["g"] * 3, influence={1: 1.0, 3: 1.0}, reach={1: 1.0, 3: 1.0})
    assert all(3 not in o for o in far)


def test_max_reach_never_cuts_the_lock_s_own_root_oval():
    """The user's pick 3 after the L1-L5 repro (2026-12-06): Max reach dragged to 1 cm emptied skin inside
    hair_base_20's own oval, which its neighbours took. The reach is raised to the oval's farthest point; a reach past
    it is kept as it was."""
    o = Oval((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 2.0, 0.8)           # a 4 x 1.6 cm root oval, scene units = cm
    radii = {1: o, 2: Oval((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 0.5, 0.5), 3: 0.7, 4: Oval(o.a, o.b, 0.0, 0.3)}
    got = logic.reach_floor({1: 1.0, 2: 25.0, 3: None, 4: 1.0}, radii)
    assert got[1] == pytest.approx(2.0) and got[1] >= 2.0
    assert got[2] == 25.0 and got[3] is None and got[4] == 1.0     # kept: past the oval, no limit, no oval
    assert logic.reach_floor({3: 0.5}, radii)[3] == pytest.approx(0.7)
    # lock 1 at Max reach 1 cm keeps every point of its oval; its neighbour 3 cm away takes none of them
    roots = {1: (0.0, 0.0, 0.0), 2: (3.0, 0.0, 0.0)}
    pts = [(x * 0.25, 0.0, z * 0.2) for x in range(-8, 9) for z in range(-4, 5)]
    inside = [i for i, p in enumerate(pts) if logic.footprint_covers(p, roots[1], o)]
    assert len(inside) > 40 and any(math.dist(pts[i], roots[1]) > 1.0 for i in inside)
    fp = {1: o, 2: radii[2]}
    kw = dict(influence={1: 1.0, 2: 1.0}, every_lock=False)
    for f in (logic._region_owners_numpy, logic._region_owners_python):
        cut = f(pts, roots, fp, {1: "g", 2: "g"}, ["g"] * len(pts), None, 0.0, False, kw["influence"],
                {1: 1.0, 2: None})
        assert any(1 not in cut[i] for i in inside)                  # before: the reach cut the oval
        own = f(pts, roots, fp, {1: "g", 2: "g"}, ["g"] * len(pts), None, 0.0, False, kw["influence"],
                logic.reach_floor({1: 1.0, 2: None}, fp))
        assert all(own[i] == [1] for i in inside)


def test_max_reach_setting():
    from tools.fx.grooming import controller, model
    assert model.BUILTIN_DEFAULTS["influence"] == 1.0 and "influence" in model.SETTING_KEYS
    assert "influence_max" not in model.SETTING_KEYS
    # t119: Helen's farthest owned skin, 18.0 cm (lead split) and 20.3 cm (mesh-limited split): 25 leaves none bare
    assert model.BUILTIN_DEFAULTS["max_reach_cm"] == 25.0
    assert controller.SETTING_UNITS["max_reach_cm"] == "cm"


def test_weighted_numpy_matches_the_reference():
    rng = random.Random(49)
    for trial in range(40):
        k = rng.randint(1, 7)
        roots = {i: (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.2, 0.2)) for i in range(1, k + 1)}
        fps = {}
        for i in roots:
            if rng.random() < 0.2:
                fps[i] = rng.choice([0.0, rng.uniform(0.05, 0.3)])       # a circle footprint (drawn before note 49)
                continue
            a = np.array([rng.uniform(-1, 1), rng.uniform(-1, 1), 0.0]); a /= np.linalg.norm(a) or 1.0
            fps[i] = Oval(tuple(a), (-a[1], a[0], 0.0), rng.choice([0.0, rng.uniform(0.01, 0.3)]), rng.uniform(0, 0.2))
        infl = {i: rng.choice([0.0, rng.uniform(0.2, 3.0)]) for i in roots}
        lim = None if rng.random() < 0.3 else {i: rng.choice([None, rng.uniform(0.2, 2.5)]) for i in roots}
        groups = {i: rng.choice("gh") for i in roots}
        n = rng.randint(0, 60)
        pts = [(rng.uniform(-1.2, 1.2), rng.uniform(-1.2, 1.2), rng.uniform(-0.3, 0.3)) for _ in range(n)]
        pg = [rng.choice("ghx") for _ in range(n)]
        every = rng.random() < 0.5
        mask = None if rng.random() < 0.3 else {i: [rng.choice([0.0, 1.0, rng.uniform(0, 1)]) for _ in range(n)]
                                                 for i in roots if rng.random() < 0.6}
        a = logic._region_owners_numpy(pts, roots, fps, groups, pg, None, 0.0, every, infl, lim, mask)
        b = logic._region_owners_python(pts, roots, fps, groups, pg, None, 0.0, every, infl, lim, mask)
        assert a == b, trial


def test_the_users_example_equal_ovals_six_radii_apart():
    # radius 1 ovals at x = 0 (A) and x = 6 (B): the boundary at 3; A = 0.5 -> 2 from A; A = 2 -> 4 from A
    roots = {1: (0.0, 0.0, 0.0), 2: (6.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 1.0, 1.0), 2: Oval((1, 0, 0), (0, 0, 1), 1.0, 1.0)}
    xs = [x / 10 for x in range(11, 50)]
    pts = [(x, 0.0, 0.0) for x in xs]
    groups = {1: "g", 2: "g"}

    def boundary(a):
        got = logic.region_owners(pts, roots, ovals, groups, ["g"] * len(pts), influence={1: a, 2: 1.0},
                                  every_lock=False)
        return max(x for x, o in zip(xs, got) if o == [1])
    # a tie (equal score) goes to the lowest id, A
    assert boundary(1.0) == pytest.approx(3.0) and boundary(0.5) == pytest.approx(2.0)
    assert boundary(2.0) == pytest.approx(4.0)


def test_influence_mask_is_a_factor_that_never_acts_inside_the_oval():
    roots = {1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.15, 0.15), 2: Oval((1, 0, 0), (0, 0, 1), 0.15, 0.15)}
    pts = [(0.1, 0.0, 0.0), (0.3, 0.0, 0.0), (0.4, 0.0, 0.0)]
    groups = {1: "g", 2: "g"}
    kw = dict(influence={1: 1.0, 2: 1.0}, every_lock=False)
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, **kw) == [[1], [1], [1]]
    # lock 1's mask 0 on all three: its oval stays its own, the open skin goes to lock 2
    m = {1: [0.0, 0.0, 0.0]}
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, influence_mask=m, **kw) == [[1], [2], [2]]
    # both 0 at the last point: bare there
    m = {1: [1.0, 1.0, 0.0], 2: [1.0, 1.0, 0.0]}
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, influence_mask=m, **kw) == [[1], [1], []]
    # a mask of 1 everywhere is the plain split; a mask scales the parm (parm 2 x mask 0.5 = 1)
    m = {1: [1.0] * 3, 2: [1.0] * 3}
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, influence_mask=m, **kw) == [[1], [1], [1]]
    got = logic.region_owners(pts, roots, ovals, groups, ["g"] * 3, influence={1: 2.0, 2: 1.0},
                              influence_mask={1: [0.5] * 3}, every_lock=False)
    assert got == [[1], [1], [1]]


def test_mesh_limit_a_lock_claims_open_skin_only_under_its_own_mesh():
    # lock 1 small influence-heavy oval near, but its mesh is not over the point; lock 2's mesh is
    roots = {1: (0.0, 0.0, 0.0), 2: (5.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5), 2: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5)}
    pts = [(1.0, 0.0, 0.0), (2.0, 0.0, 0.0)]
    groups = {1: "g", 2: "g"}
    near = [[(3.0, 1), (0.2, 2)], [(0.3, 1), (0.25, 2)]]
    st = {}
    got = logic.region_owners(pts, roots, ovals, groups, ["g", "g"], near, 0.1, every_lock=False,
                              influence={1: 1.0, 2: 1.0}, mesh_over=0.1, stats=st)
    # point 0: only lock 2's mesh is over it -> 2 although 1's oval is nearer; point 1: both pass -> nearer oval 1
    assert got == [[2], [1]] and st["mesh_fallback"] == 0
    # without the mesh limit the nearer oval takes point 0
    assert logic.region_owners(pts, roots, ovals, groups, ["g", "g"], None, 0.0, every_lock=False,
                               influence={1: 1.0, 2: 1.0}) == [[1], [1]]


def test_above_influence_one_a_lock_reaches_past_the_mesh_limit():
    """The user's pick 1 after the L1-L5 repro (2026-12-06): at Influence 1 the mesh limit stays as built; above 1 the
    lock is a candidate on skin under a neighbour's mesh too, by the same least d / Influence, within its reach."""
    roots = {1: (0.0, 0.0, 0.0), 2: (5.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5), 2: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5)}
    pts = [(1.0, 0.0, 0.0), (2.0, 0.0, 0.0)]
    groups = {1: "g", 2: "g"}
    near = [[(3.0, 1), (0.2, 2)], [(0.3, 1), (0.25, 2)]]
    for f in (logic._region_owners_numpy, logic._region_owners_python):
        nr = logic.MeshNear.from_lists(near) if f is logic._region_owners_numpy else near

        def split(i1, rch=None):
            return f(pts, roots, ovals, groups, ["g", "g"], nr, 0.1, False, {1: i1, 2: 1.0}, rch, None, 0.1)
        assert split(1.0) == [[2], [1]]                 # at 1: point 0 lies under lock 2's mesh only -> 2
        assert split(1.5) == [[1], [1]]                 # above 1: lock 1's d / Influence (2 / 1.5) beats 2's (8)
        assert split(1.5, {1: 0.9, 2: None}) == [[2], [2]]      # past its reach it is not there
        # its mask brings the effective influence back to 1 there: the mesh limit holds
        assert f(pts, roots, ovals, groups, ["g", "g"], nr, 0.1, False, {1: 2.0, 2: 1.0}, None,
                 {1: [0.5, 1.0]}, 0.1) == [[2], [1]]


def test_above_influence_one_the_lock_grows_by_distance_from_its_territory():
    """The user's pick "grow by distance" (2026-12-06): past its mesh a lock above Influence 1 is a candidate only
    within (Influence - 1) x band of its territory (where it passes the mesh limit or its oval covers); at 1 and below
    the split is the same with or without a band."""
    roots = {1: (0.0, 0.0, 0.0), 2: (10.0, 0.0, 0.0)}
    ovals = {lid: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5) for lid in roots}
    groups = {1: "g", 2: "g"}
    xs = [0.2, 1.0, 1.5, 2.5, 4.0, 7.0]
    pts = [(x, 0.0, 0.0) for x in xs]
    # lock 1's mesh covers x <= 1 (its territory: 0.2 and 1.0); lock 2's mesh is over every point
    near = [([(0.0, 1)] if x <= 1.0 else []) + [(0.05, 2)] for x in xs]
    for f in (logic._region_owners_numpy, logic._region_owners_python):
        nr = logic.MeshNear.from_lists(near) if f is logic._region_owners_numpy else near

        def own1(i1, band):
            got = f(pts, roots, ovals, groups, ["g"] * len(pts), nr, 0.0, False, {1: i1, 2: 1.0}, None, None, 0.1,
                    math.inf, None, math.inf, band)
            return [x for x, o in zip(xs, got) if o == [1]]
        assert own1(1.0, 1.0) == own1(1.0, None) == [0.2, 1.0]
        assert own1(1.5, 1.0) == [0.2, 1.0, 1.5]          # band 0.5 from x = 1
        assert own1(2.0, 1.0) == [0.2, 1.0, 1.5]          # band 1: 2.5 lies 1.5 away
        assert own1(3.0, 1.0) == [0.2, 1.0, 1.5, 2.5]     # band 2; 4.0 is 3 away
        assert own1(3.0, None) == xs                      # no band: d / Influence alone (7.0: 14 / 3 < 6)


def test_below_influence_one_the_lock_gives_up_a_share_of_its_depth():
    """The user's pick (a) (2026-12-06): the lock competes as at 1, then gives up, from its edge inwards, the skin whose
    depth (distance to the nearest point it does not own) is at most (1 - Influence) x its deepest point's depth, never
    its own root oval; its neighbours take it by the usual rule. At 1 (and with `shrink` off) the split is as before."""
    roots = {1: (0.0, 0.0, 0.0), 2: (10.0, 0.0, 0.0)}
    ovals = {lid: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5) for lid in roots}
    groups = {1: "g", 2: "g"}
    xs = [k * 0.25 for k in range(41)]
    pts = [(x, 0.0, 0.0) for x in xs]
    for f in (logic._region_owners_numpy, logic._region_owners_python):
        def own1(i1, shrink):
            got = f(pts, roots, ovals, groups, ["g"] * len(pts), None, 0.0, False, {1: i1, 2: 1.0}, None, None, 0.0,
                    math.inf, None, math.inf, None, None, shrink)
            return [x for x, o in zip(xs, got) if o == [1]]
        at1 = own1(1.0, False)
        assert at1 == [x for x in xs if x <= 5.0] == own1(1.0, True)
        # deepest: 0 at 5.25 from the first point it does not own; 0.5 gives up depths up to 2.625
        assert own1(0.5, True) == [x for x in xs if x <= 2.5]
        assert own1(0.0, True) == [0.0, 0.25, 0.5]                 # all but its root oval
        counts = [len(own1(i, True)) for i in (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)]
        assert counts == sorted(counts) and max(b - a for a, b in zip(counts, counts[1:])) <= 6, counts


def test_influence_moves_a_fringe_lock_s_skin_monotonically():
    """Pick 1: from 0.15 to 3 a lock's skin never shrinks as its Influence grows (bang_11 / bang_03 on Helen did not
    move at all between 0.15 and 3 with the mesh limit alone)."""
    rng = random.Random(11)
    pts = [(rng.uniform(-3, 3), 0.0, rng.uniform(-3, 3)) for _ in range(900)]
    roots = {1: (0.0, 0.0, 0.0), 2: (1.5, 0.0, 0.0), 3: (-1.5, 0.0, 0.3), 4: (0.2, 0.0, 1.6)}
    ovals = {lid: Oval((1, 0, 0), (0, 0, 1), 0.4, 0.25) for lid in roots}
    groups = {lid: "g" for lid in roots}
    # every lock's mesh lies over its own side; lock 1's (the fringe lock) over a narrow band only
    near = [[(abs(p[0] - roots[l][0]) + abs(p[2] - roots[l][2]) * (3.0 if l == 1 else 0.5), l) for l in roots]
            for p in pts]
    counts = []
    for i1 in (0.15, 0.3, 0.5, 1.0, 1.5, 2.0, 3.0):
        own = logic.region_owners(pts, roots, ovals, groups, ["g"] * len(pts), near, 0.0, influence={
            1: i1, 2: 1.0, 3: 1.0, 4: 1.0}, mesh_over=0.05, oval_max=10.0)
        counts.append(sum(1 for o in own if 1 in o))
    assert counts == sorted(counts) and counts[-1] > counts[3] > counts[0], counts


def test_mesh_limit_falls_back_to_the_nearest_mesh_and_counts_it():
    roots = {1: (0.0, 0.0, 0.0), 2: (5.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5), 2: Oval((1, 0, 0), (0, 0, 1), 0.5, 0.5)}
    pts = [(1.0, 0.0, 0.0), (4.0, 0.0, 0.0), (2.0, 0.0, 0.0)]
    groups = {1: "g", 2: "g"}
    near = [[(9.0, 1), (8.0, 2)], [(0.2, 2)], []]
    for use_np in (True, False):
        st = {}
        f = logic._region_owners_numpy if use_np else logic._region_owners_python
        # mesh over point 0 is past mesh_over_max: falls back to nearest mesh (2); point 1: lock 2's mesh passes, the
        # weighted rule gives it 2; point 2: no mesh at all -> nearest root (1)
        got = f(pts, roots, ovals, groups, ["g"] * 3, near, 0.1, False, {1: 1.0, 2: 1.0}, None, None, 0.1, 3.0, st)
        assert got == [[2], [2], [1]] and st["mesh_fallback"] == 2, use_np
        # a reach of 3.5 keeps lock 2 off point 0 (4 from its root): only lock 1 is there, its mesh past mesh_over_max ->
        # fallback 1; point 2 (3 from lock 2, 2 from lock 1) keeps its nearest root
        st = {}
        got = f(pts, roots, ovals, groups, ["g"] * 3, near, 0.1, False, {1: 1.0, 2: 1.0}, {1: 3.5, 2: 3.5}, None, 0.1,
                3.0, st)
        assert got == [[1], [2], [1]], use_np


def test_past_ten_oval_sizes_the_fallback_decides():
    """config.REGION_WEIGHT_OVALS (lead, 2026-12-06): the weighted pick takes a lock only within 10 sizes of its root
    oval; past that the fallback (nearest mesh) decides, as with the Influence limit it was kept from."""
    from tools.fx.grooming import config
    assert config.REGION_WEIGHT_OVALS == 10.0
    roots = {1: (0.0, 0.0, 0.0), 2: (3.0, 0.0, 0.0)}
    ovals = {1: Oval((1, 0, 0), (0, 0, 1), 0.1, 0.1), 2: Oval((1, 0, 0), (0, 0, 1), 0.1, 0.1)}
    pts = [(0.9, 0.0, 0.0), (1.2, 0.0, 0.0)]                 # 9 / 12 sizes from lock 1, 21 / 18 from lock 2
    near = [[(0.1, 1), (0.05, 2)], [(0.1, 1), (0.05, 2)]]    # lock 2's mesh nearest; both pass the mesh limit (0.1)
    kw = dict(influence={1: 1.0, 2: 1.0}, mesh_over=0.1, every_lock=False)
    groups = {1: "g", 2: "g"}
    # without the cap the least d / Influence wins everywhere: lock 1
    assert logic.region_owners(pts, roots, ovals, groups, ["g"] * 2, near, **kw) == [[1], [1]]
    # with it: 9 sizes stays lock 1's; at 12 / 18 no lock is within 10, so the nearest mesh (lock 2) takes it
    capped = logic.region_owners(pts, roots, ovals, groups, ["g"] * 2, near, oval_max=config.REGION_WEIGHT_OVALS, **kw)
    assert capped == [[1], [2]]
    py = logic._region_owners_python(pts, roots, ovals, groups, ["g"] * 2, near, 0.0, False, {1: 1.0, 2: 1.0}, None,
                                     None, 0.1, math.inf, None, config.REGION_WEIGHT_OVALS)
    assert py == capped


def test_mesh_limit_numpy_matches_the_reference():
    rng = random.Random(4949)
    for trial in range(60):
        k = rng.randint(1, 7)
        roots = {i: (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.2, 0.2)) for i in range(1, k + 1)}
        fps = {}
        for i in roots:
            if rng.random() < 0.2:
                fps[i] = rng.choice([0.0, rng.uniform(0.05, 0.3)])
                continue
            a = np.array([rng.uniform(-1, 1), rng.uniform(-1, 1), 0.0]); a /= np.linalg.norm(a) or 1.0
            fps[i] = Oval(tuple(a), (-a[1], a[0], 0.0), rng.choice([0.0, rng.uniform(0.01, 0.3)]), rng.uniform(0, 0.2))
        infl = {i: rng.choice([0.0, rng.uniform(0.2, 3.0)]) for i in roots}
        lim = None if rng.random() < 0.3 else {i: rng.choice([None, rng.uniform(0.2, 2.5)]) for i in roots}
        groups = {i: rng.choice("gh") for i in roots}
        n = rng.randint(0, 60)
        pts = [(rng.uniform(-1.2, 1.2), rng.uniform(-1.2, 1.2), rng.uniform(-0.3, 0.3)) for _ in range(n)]
        pg = [rng.choice("ghx") for _ in range(n)]
        near = [[(rng.choice([rng.uniform(0, 1.5), 0.5]), rng.randint(1, k + 1)) for _ in range(rng.randint(0, 5))]
                for _ in range(n)]
        every = rng.random() < 0.5
        mask = None if rng.random() < 0.3 else {i: [rng.choice([0.0, 1.0, rng.uniform(0, 1)]) for _ in range(n)]
                                                 for i in roots if rng.random() < 0.6}
        over, omax, share = rng.choice([0.0, 0.1, 0.5]), rng.choice([math.inf, 0.8]), rng.choice([0.0, 0.1])
        sa, sb = {}, {}
        a = logic._region_owners_numpy(pts, roots, fps, groups, pg, logic.MeshNear.from_lists(near), share, every,
                                       infl, lim, mask, over, omax, sa)
        om = rng.choice([math.inf, rng.uniform(1.0, 8.0)])
        pb = rng.choice([None, 0.0, rng.uniform(0.05, 1.0)])     # pick 1 band
        sk = rng.choice([False, True])          # Influence below 1 gives up a share of the lock's depth
        a = logic._region_owners_numpy(pts, roots, fps, groups, pg, logic.MeshNear.from_lists(near), share, every,
                                       infl, lim, mask, over, omax, sa := {}, om, pb, None, sk)
        b = logic._region_owners_python(pts, roots, fps, groups, pg, near, share, every, infl, lim, mask, over, omax,
                                        sb, om, pb, None, sk)
        assert a == b and sa == sb, trial


def _knn_adjacency(pts, k=4):
    """Each point linked to its k nearest (both ways): the touching prims of a random scalp."""
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
    pairs = []
    for i in range(len(P)):
        d = np.sqrt(((P - P[i]) ** 2).sum(axis=1))
        pairs += [(i, int(j)) for j in np.argsort(d, kind="stable")[1:k + 1].tolist()]
    return logic.Adjacency(len(P), pairs, P)


def test_numpy_split_equals_python_along_the_skin():
    """The user's pick "Influence growth stays connected, measured along the skin" (2026-12-06): with an adjacency the
    numpy split and the reference give the same owners."""
    rng = random.Random(77)
    for trial in range(300):
        roots, fps, infl, lim, groups, pts, pg, near = _random_split(rng)
        mask = None if rng.random() < 0.5 else {i: [rng.choice([0.0, 1.0, rng.uniform(0, 1)]) for _ in pts]
                                                 for i in roots if rng.random() < 0.6}
        adj = _knn_adjacency(pts, rng.randint(2, 8))
        pb = rng.uniform(0.05, 1.0)
        terr = logic.band_geodesic(pts, pg, roots, fps, groups, near, infl, adj, pb, lim, 0.1, math.inf, mask)
        every = rng.random() < 0.5
        sa, sb = {}, {}
        a = logic._region_owners_numpy(pts, roots, fps, groups, pg, logic.MeshNear.from_lists(near), 0.1, every,
                                       infl, lim, mask, 0.1, math.inf, sa, math.inf, pb, terr, True)
        b = logic._region_owners_python(pts, roots, fps, groups, pg, near, 0.1, every, infl, lim, mask, 0.1,
                                        math.inf, sb, math.inf, pb, terr, True)
        assert a == b and sa == sb, trial


def test_growth_above_one_stays_linked_to_the_territory():
    """Above Influence 1 a lock keeps only the prims a chain of its own prims links to its territory (the prims where
    it passes the mesh limit or its root oval covers): no detached patch."""
    rng = random.Random(78)
    seen = 0
    for trial in range(300):
        roots, fps, infl, lim, groups, pts, pg, near = _random_split(rng)
        infl = {i: rng.choice([1.0, rng.uniform(1.0, 3.0), rng.uniform(0.0, 1.0)]) for i in roots}
        adj = _knn_adjacency(pts, rng.randint(2, 6))
        pb = rng.uniform(0.2, 2.0)
        out = logic.region_owners(pts, roots, fps, groups, pg, near, 0.1, every_lock=False, influence=infl, reach=lim,
                                  mesh_over=0.1, past_band=pb, shrink=True, adjacency=adj)
        terr = logic.band_geodesic(pts, pg, roots, fps, groups, near, infl, adj, pb, lim, 0.1)
        assert not logic._detached(out, terr), trial
        seen += any(i not in T.seeds and lid in out[i] for lid, T in terr.items() for i in range(len(pts)))
    assert seen > 20         # locks really grew past their territory


def test_the_band_above_one_is_measured_along_the_skin():
    """A row of prims bent into a U: the far arm is near in a straight line but far along the skin, so a lock on one
    arm does not reach it within its band."""
    xs = [(k * 0.1, 0.0, 0.0) for k in range(11)] + [(1.0, 0.1 * k, 0.0) for k in range(1, 11)] +          [(1.0 - 0.1 * k, 1.0, 0.0) for k in range(1, 11)]
    pairs = [(i, i + 1) for i in range(len(xs) - 1)]
    adj = logic.Adjacency(len(xs), pairs, xs)
    roots = {1: (0.0, 0.0, 0.0), 2: (0.0, 1.0, 0.0)}
    fps = {1: Oval((1, 0, 0), (0, 1, 0), 0.05, 0.05), 2: Oval((1, 0, 0), (0, 1, 0), 0.05, 0.05)}
    groups = {1: "g", 2: "g"}
    near = [[(0.0, 1)] if i <= 2 else [(0.0, 2)] for i in range(len(xs))]      # lock 1's mesh over its first prims
    terr = logic.band_geodesic(xs, ["g"] * len(xs), roots, fps, groups, near, {1: 2.0, 2: 1.0}, adj, 1.0)
    T = terr[1]
    assert T.seeds == frozenset({0, 1, 2})
    assert T.at(xs[12]) == pytest.approx(1.0)     # 1.0 along the U from prim 2 (0.2): 0.8 + 0.2
    assert T.at(xs[30]) == math.inf             # 1.0 away in a straight line, 2.8 along the skin
    out = logic.region_owners(xs, roots, fps, groups, ["g"] * len(xs), near, influence={1: 2.0, 2: 1.0},
                              mesh_over=0.0, past_band=1.0, shrink=True, adjacency=adj)
    assert {i for i, o in enumerate(out) if 1 in o} == set(range(13))     # its band along the skin, no further
    assert all(1 not in out[i] for i in range(20, len(xs)))


def test_a_far_piece_of_the_territory_is_kept_but_does_not_grow():
    """The lead's (a) (2026-12-06): a lock's mesh over a patch away from its root (bang_03's forehead patch) keeps that
    patch as at 1, but above 1 it grows only from the piece of its territory that holds its root oval."""
    xs = [(k * 0.1, 0.0, 0.0) for k in range(31)]
    adj = logic.Adjacency(len(xs), [(i, i + 1) for i in range(len(xs) - 1)], xs)
    roots = {1: (0.0, 0.0, 0.0), 2: (3.0, 0.0, 0.0)}
    fps = {lid: Oval((1, 0, 0), (0, 1, 0), 0.05, 0.05) for lid in roots}
    groups = {1: "g", 2: "g"}
    near = [[(0.0, 1)] if i <= 2 or 20 <= i <= 22 else [(0.0, 2)] for i in range(len(xs))]
    kw = dict(mesh_over=0.0, past_band=0.2, shrink=True, adjacency=adj, oval_max=math.inf)
    at1 = logic.region_owners(xs, roots, fps, groups, ["g"] * len(xs), near, influence={1: 1.0, 2: 1.0}, **kw)
    assert {i for i, o in enumerate(at1) if 1 in o} == {0, 1, 2, 20, 21, 22}
    at2 = logic.region_owners(xs, roots, fps, groups, ["g"] * len(xs), near, influence={1: 2.0, 2: 1.0}, **kw)
    assert {i for i, o in enumerate(at2) if 1 in o} == {0, 1, 2, 3, 4, 20, 21, 22}   # 0.2 from its root's piece


def _random_split(rng, n_locks=7, n_pts=80):
    k = rng.randint(1, n_locks)
    roots = {i: (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.2, 0.2)) for i in range(1, k + 1)}
    fps = {}
    for i in roots:
        if rng.random() < 0.2:
            fps[i] = rng.choice([0.0, rng.uniform(0.05, 0.3)])
            continue
        a = np.array([rng.uniform(-1, 1), rng.uniform(-1, 1), 0.0]); a /= np.linalg.norm(a) or 1.0
        fps[i] = Oval(tuple(a), (-a[1], a[0], 0.0), rng.choice([0.0, rng.uniform(0.01, 0.3)]), rng.uniform(0, 0.2))
    infl = {i: rng.choice([0.0, rng.uniform(0.2, 3.0)]) for i in roots}
    lim = {i: rng.choice([rng.uniform(0.2, 2.5), None]) for i in roots}
    groups = {i: rng.choice("gh") for i in roots}
    n = rng.randint(1, n_pts)
    pts = [(rng.uniform(-1.2, 1.2), rng.uniform(-1.2, 1.2), rng.uniform(-0.3, 0.3)) for _ in range(n)]
    pg = [rng.choice("ghx") for _ in range(n)]
    near = [[(rng.uniform(0, 1.5), lid) for lid in roots if rng.random() < 0.8] for _ in range(n)]
    return roots, fps, infl, lim, groups, pts, pg, near


def test_local_region_update_equals_the_full_split():
    """Note 30: after a lock is moved, resized, added or deleted, the local update gives the full split's owners."""
    rng = random.Random(30)
    kw = dict(mesh_share=0.1, mesh_over=0.1)
    checked = 0
    for trial in range(400):
        roots, fps, infl, lim, groups, pts, pg, near = _random_split(rng)
        kw["oval_max"] = rng.choice([math.inf, rng.uniform(1.0, 8.0)])
        kw["past_band"] = rng.choice([None, rng.uniform(0.05, 1.0)])      # pick 1's band
        kw["shrink"] = rng.choice([False, True])      # Influence below 1 gives up a share of the lock's depth
        kw["adjacency"] = _knn_adjacency(pts, 4) if kw["past_band"] and rng.random() < 0.5 else None   # along the skin
        st0 = {}
        old = logic.region_owners(pts, roots, fps, groups, pg, near, influence=infl, reach=lim, stats=st0, **kw)
        r2, f2, i2, l2, g2, near2 = dict(roots), dict(fps), dict(infl), dict(lim), dict(groups), [list(x) for x in near]
        what = rng.choice(["move", "resize", "add", "delete", "group", "mesh", "reach", "influence"])
        lid = rng.choice(sorted(roots))
        if what == "move":
            r2[lid] = (rng.uniform(-1, 1), rng.uniform(-1, 1), 0.0)
        elif what == "resize":
            f2[lid] = Oval((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), rng.uniform(0.01, 0.6), rng.uniform(0.01, 0.4))
        elif what == "add":
            lid = max(roots) + 1
            r2[lid] = (rng.uniform(-1, 1), rng.uniform(-1, 1), 0.0)
            f2[lid] = Oval((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), rng.uniform(0.01, 0.3), rng.uniform(0.01, 0.3))
            i2[lid], l2[lid], g2[lid] = rng.uniform(0.2, 3.0), rng.choice([rng.uniform(0.2, 2.5), None]),                 rng.choice("gh")
            for row in near2:
                if rng.random() < 0.8:
                    row.append((rng.uniform(0, 1.5), lid))
        elif what == "delete":
            for dct in (r2, f2, i2, l2):
                del dct[lid]
            near2 = [[e for e in row if e[1] != lid] for row in near2]
        elif what == "group":
            g2[lid] = "h" if groups[lid] == "g" else "g"
        elif what == "reach":
            l2[lid] = rng.choice([rng.uniform(0.2, 2.5), None])
        elif what == "influence":     # pick 1: across 1, where the mesh limit starts or stops holding
            i2[lid] = rng.choice([0.0, 0.5, 1.0, rng.uniform(1.01, 3.0)])
        else:   # a drawn lock reshaped: its mesh moves
            near2 = [[(rng.uniform(0, 1.5), l) if l == lid else (d, l) for d, l in row] for row in near2]
        full = logic.region_owners(pts, r2, f2, g2, pg, near2, influence=i2, reach=l2, **kw)
        st = {}
        cache: dict = {}      # per scalp (region_candidates' reach columns), kept across the updates of one trial
        near_old = logic._nearest_points(pts, pg, roots, groups, reach=lim) if trial % 2 else None
        local = logic.region_owners_local(pts, r2, f2, g2, pg, old, {lid}, near2, influence=i2, reach=l2,
                                          mesh_old=near, groups_old=groups, stats=st, nearest_old=near_old,
                                          roots_old=roots, reach_old=lim, first_old=st0.get("first"),
                                          given_old=st0.get("given") if trial % 3 else None, cache=cache, **kw)
        assert local == full, (trial, what)
        checked += st["points"] < len(pts)
        if kw["shrink"] and lid in i2:   # the slider dragged on, from the local split's own record
            i3 = dict(i2)
            i3[lid] = rng.choice([0.0, rng.uniform(0.0, 1.0), 1.0, rng.uniform(1.0, 3.0)])
            moved = set() if i2[lid] < 1.0 and i3[lid] < 1.0 else {lid}     # under 1 only: the first split stays
            # the depth searches of the last update kept for locks whose territory and inputs stayed (given_old), the
            # caches of the scalp (cache) shared across the updates
            st3: dict = {}
            again = logic.region_owners_local(pts, r2, f2, g2, pg, local, moved, near2, influence=i3, reach=l2,
                                              mesh_old=near2, groups_old=g2, stats=st3, nearest_old=st["nearest"],
                                              roots_old=r2, reach_old=l2, first_old=st["first"],
                                              given_old=st.get("given"), cache=cache, **kw)
            assert again == logic.region_owners(pts, r2, f2, g2, pg, near2, influence=i3, reach=l2, **kw), trial
            if "first" in st3:       # and once more, nothing changed: every lock's depth search taken as it was
                same = logic.region_owners_local(pts, r2, f2, g2, pg, again, set(), near2, influence=i3, reach=l2,
                                                 mesh_old=near2, groups_old=g2, stats={}, nearest_old=st3["nearest"],
                                                 roots_old=r2, reach_old=l2, first_old=st3["first"],
                                                 given_old=st3.get("given"), cache=cache, **kw)
                assert same == again, trial
    assert checked > 20      # the local update really skipped points in many trials


def test_past_reach_equals_the_exact_distance_test():
    """t119 speed: region_candidates' reach test takes numpy's distance away from the limit and the exact one near
    it: the same answer as `_dist_rows(...) > lim` everywhere, ties on the limit included."""
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(7)
    p = rng.uniform(-0.15, 0.15, (3000, 3))
    r = rng.uniform(-0.1, 0.1, (9, 3))
    exact = logic._dist_rows(np, p, r)
    lims = np.r_[exact[:9, :].diagonal(), 0.0][:9]          # each limit is a point's own distance: a tie on it
    assert np.array_equal(logic._past_reach(np, p, r, lims), exact > lims[None, :])
    lims = rng.uniform(0.05, 0.25, 9)
    assert np.array_equal(logic._past_reach(np, p, r, lims), exact > lims[None, :])
