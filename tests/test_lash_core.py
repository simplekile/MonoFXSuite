"""MONO Lash core (tools/fx/lash/core.py): the measured rules of a lash, checked on a synthetic eye."""
import json
import math
import os

import numpy as np
import pytest

from tools.fx.lash.core import Lid, chains, eye_axes, eyes_from_lines, frame, generate_lid, place_roots, ramp

PRESETS = json.load(open(os.path.join(os.path.dirname(__file__), "..", "tools", "fx", "lash", "presets.json"),
                         encoding="utf-8"))
W = 3.0                      # eye width, cm


def _eye(sx=1, n=40):
    """An almond eye looking down +z at x = sx * 3: upper and lower lids, inner -> outer corner."""
    u = np.linspace(0, 1, n)
    x = sx * (1.5 + W * u)
    up = np.column_stack([x, .55 * np.sin(math.pi * u) ** .8, .3 * np.sin(math.pi * u)])
    dn = np.column_stack([x, -.4 * np.sin(math.pi * u) ** 1.2, .25 * np.sin(math.pi * u)])
    return up, dn


def _lids(sx=1):
    up, dn = _eye(sx)
    U, D = Lid(up), Lid(dn)
    f0, c = eye_axes(U, D, (0, 0, 1))
    return U, D, f0, c


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_counts_and_range(name):
    U, D, f0, c = _lids()
    for lid, L in (("upper", U), ("lower", D)):
        P = PRESETS[name][lid]
        S = generate_lid(L, f0, c, P, W, np.random.default_rng(1))
        assert len(S) == P["count"]
        us = np.array([s["u"] for s in S])
        assert us.min() >= P["start"] - 1e-9 and us.max() <= P["end"] + 1e-9


def test_forward_axis_points_out_of_the_face():
    U, D, f0, c = _lids()
    assert f0 @ np.array([0, 0, 1.0]) > .9


def test_frame_points_away_from_the_opening():
    U, D, f0, c = _lids()
    _t, _f, a = frame(U, np.array([.5]), f0, c)
    assert a[0][1] > .9                      # upper lid: up
    _t, _f, a = frame(D, np.array([.5]), f0, c)
    assert a[0][1] < -.9                     # lower lid: down


def test_upper_lash_leaves_at_its_elevation_and_curls_up():
    U, D, f0, c = _lids()
    P = dict(PRESETS["YN"]["upper"], count=1, start=.5, end=.5000001, clumps=0)
    P["elevation"] = [[0, -20], [1, -20]]
    P["curl"] = [[0, 90], [1, 90]]
    P["fan"] = [[0, 0], [1, 0]]
    s = generate_lid(U, f0, c, P, W, np.random.default_rng(1))[0]["pts"]
    d = np.diff(s, axis=0)
    el = np.degrees(np.arctan2(d[:, 1], d[:, 2]))       # at mid lid f ~ +z, a ~ +y
    assert abs(el[0] - (-20 + 90 / (2 * (len(s) - 1)))) < 5   # f is the opening plane's normal, not exactly +z
    assert np.all(np.diff(el) > 0)                       # turns one way only: one bend, no kink
    assert abs((el[-1] - el[0]) - 90 * (len(s) - 2) / (len(s) - 1)) < 3


def test_length_is_x_eye_width():
    U, D, f0, c = _lids()
    P = dict(PRESETS["Su"]["upper"], count=1, start=.5, end=.5000001, clumps=0)
    P["length"] = [[0, .3], [1, .3]]
    s = generate_lid(U, f0, c, P, W, np.random.default_rng(1), length_mult=1.5)[0]["pts"]
    L = np.linalg.norm(np.diff(s, axis=0), axis=1).sum()
    assert abs(L / (.3 * W * 1.5) - 1) < 1e-3                # the arc, sampled as a polyline


def test_fan_turns_toward_the_outer_corner():
    U, D, f0, c = _lids()
    P = dict(PRESETS["YN"]["upper"], count=1, start=.5, end=.5000001, clumps=0)
    P["fan"] = [[0, 30], [1, 30]]
    s = generate_lid(U, f0, c, P, W, np.random.default_rng(1))[0]["pts"]
    assert s[-1][0] - s[0][0] > .1                      # outer corner is +x on the left eye


def test_density_ramp_moves_roots():
    rng = np.random.default_rng(3)
    u = place_roots(400, 0, 1, [[0, .2], [.5, .2], [.51, 2], [1, 2]], rng)
    assert (u > .5).sum() > 3 * (u < .5).sum()


def test_clumps_gather_tips_not_roots():
    U, D, f0, c = _lids()
    P = dict(PRESETS["YN"]["upper"], clumps=0, clump_amount=0)
    free = generate_lid(U, f0, c, P, W, np.random.default_rng(5))
    P = dict(PRESETS["YN"]["upper"], clumps=12, clump_amount=.9)
    cl = generate_lid(U, f0, c, P, W, np.random.default_rng(5))
    assert np.allclose([s["pts"][0] for s in free], [s["pts"][0] for s in cl])
    assert len({s["clump"] for s in cl}) == 12

    def spread(S):
        out = []
        for g in {s["clump"] for s in S if "clump" in s}:
            tips = np.array([s["pts"][-1] for s in S if s["clump"] == g])
            out.append(np.linalg.norm(tips - tips.mean(0), axis=1).mean())
        return np.mean(out)
    # the same strands grouped like `cl`, without the pull
    for s, t in zip(free, cl):
        s["clump"] = t["clump"]
    assert spread(cl) < .3 * spread(free)


def test_lower_lid_has_no_lashes_at_the_inner_corner_in_every_preset():
    for name, P in PRESETS.items():
        assert P["lower"]["start"] >= .05, name      # measured: LD .073, Su .085, the rest above .1


def test_upper_lashes_are_longer_than_lower():
    for name, P in PRESETS.items():
        if name == "ShaJia":
            continue                                    # card lashes, read coarsely
        assert ramp(P["upper"]["length"], .7) > ramp(P["lower"]["length"], .7), name


def test_eyes_from_two_open_lines_any_direction():
    up, dn = _eye(1)
    upR, dnR = _eye(-1)
    E = eyes_from_lines([(dn[::-1], False), (up, False), (upR[::-1], False), (dnR, False)])
    assert sorted(e["side"] for e in E) == ["L", "R"]
    for e in E:
        sx = 1 if e["side"] == "L" else -1
        assert abs(e["upper"][0][0]) < abs(e["upper"][-1][0])      # inner -> outer
        assert abs(e["lower"][0][0]) < abs(e["lower"][-1][0])
        assert e["upper"][:, 1].mean() > e["lower"][:, 1].mean()
        assert np.sign(e["upper"][:, 0].mean()) == sx


def test_eyes_from_a_closed_loop():
    up, dn = _eye(1)
    loop = np.vstack([up, dn[::-1][1:-1]])
    E = eyes_from_lines([(loop, True)])
    assert len(E) == 1
    e = E[0]
    assert np.allclose(e["upper"][0], up[0]) and np.allclose(e["upper"][-1], up[-1])
    assert e["upper"][:, 1].mean() > 0 > e["lower"][:, 1].mean()


def test_chains_from_edges():
    open_ = [(1, 2), (3, 2), (3, 4)]
    loop = [(10, 11), (11, 12), (12, 13), (13, 10)]
    C = chains(open_ + loop)
    got = {tuple(sorted(p)): cl for p, cl in C}
    assert got[(1, 2, 3, 4)] is False
    assert got[(10, 11, 12, 13)] is True
    path = [p for p, cl in C if not cl][0]
    assert path in ([1, 2, 3, 4], [4, 3, 2, 1])


def test_keep_off_turns_a_crossing_strand_toward_the_eye():
    U, D, f0, c = _lids()
    P = dict(PRESETS["YN"]["lower"], count=1, start=.5, end=.5000001, clumps=0)
    P["elevation"] = [[0, 60], [1, 60]]
    P["curl"] = [[0, 40], [1, 40]]
    plane_y = -.6                                  # a "cheek" the strand must stay above
    crosses = lambda pts: bool((pts[:, 1] < plane_y).any())
    free = generate_lid(D, f0, c, P, W, np.random.default_rng(1))[0]
    kept = generate_lid(D, f0, c, P, W, np.random.default_rng(1), crosses=crosses)[0]
    assert crosses(free["pts"]) and not crosses(kept["pts"])
    assert kept["turned"] > 0 and not kept["crossing"]
    assert np.allclose(kept["pts"][0], free["pts"][0])
    L = lambda q: np.linalg.norm(np.diff(q, axis=0), axis=1).sum()
    assert abs(L(kept["pts"]) - L(free["pts"])) < 1e-9          # turned, not bent or cut
