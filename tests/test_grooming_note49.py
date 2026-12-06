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
