"""MONO Lash core (tools/fx/lash/core.py): the measured rules of a lash, checked on a synthetic eye."""
import json
import math
import os

import numpy as np
import pytest

from tools.fx.lash.core import (RANGED, SCALED, Lid, chains, eye_axes, eyes_from_lines, frame, generate_lid, lid_pair,
                                place_roots, ramp, value)

PRESETS = json.load(open(os.path.join(os.path.dirname(__file__), "..", "tools", "fx", "lash", "presets.json"),
                         encoding="utf-8"))
W = 3.0                      # eye width, cm


def _raw(P, **kw):
    """a preset lid whose ramps are read as the values themselves (Value 1, Min 0, Max 1)"""
    P = {k: v for k, v in P.items() if not k.endswith(("_base", "_min", "_max"))}
    P.update(kw)
    return P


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


def test_frame_keeps_its_side_near_the_corners():
    """a lower lid with a wave near its inner corner (Su's edge loop): roots there lie beside the opening's
    centre, and a per-root side test turned a up, curling those lashes into the eye"""
    s = np.linspace(0, 1, 60)
    up = np.c_[3 * s, .6 * np.sin(np.pi * s), np.zeros_like(s)]
    dn = np.c_[3 * s, -.25 * np.sin(np.pi * s) + .15 * np.sin(3 * np.pi * s) * (s < .34), np.zeros_like(s)]
    U, D = Lid(up), Lid(dn)
    f0, c = eye_axes(U, D, (0, 0, 1))
    us = np.linspace(.02, .98, 49)
    assert (frame(D, us, f0, c)[2][:, 1] < -.5).all()
    assert (frame(U, us, f0, c)[2][:, 1] > .5).all()


def test_upper_lash_leaves_at_its_elevation_and_curls_up():
    U, D, f0, c = _lids()
    P = _raw(PRESETS["YN"]["upper"], count=1, start=.5, end=.5000001, clumped=0)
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
    P = _raw(PRESETS["Su"]["upper"], count=1, start=.5, end=.5000001, clumped=0)
    P["length"] = [[0, .3], [1, .3]]
    s = generate_lid(U, f0, c, P, W, np.random.default_rng(1), length_mult=1.5)[0]["pts"]
    L = np.linalg.norm(np.diff(s, axis=0), axis=1).sum()
    assert abs(L / (.3 * W * 1.5) - 1) < 1e-3                # the arc, sampled as a polyline


def test_fan_turns_toward_the_outer_corner():
    U, D, f0, c = _lids()
    P = _raw(PRESETS["YN"]["upper"], count=1, start=.5, end=.5000001, clumped=0)
    P["fan"] = [[0, 30], [1, 30]]
    s = generate_lid(U, f0, c, P, W, np.random.default_rng(1))[0]["pts"]
    assert s[-1][0] - s[0][0] > .1                      # outer corner is +x on the left eye


def test_density_ramp_moves_roots():
    rng = np.random.default_rng(3)
    u = place_roots(400, 0, 1, [[0, .2], [.5, .2], [.51, 2], [1, 2]], rng)
    assert (u > .5).sum() > 3 * (u < .5).sum()


def _groups(S):
    out = {}
    for s in S:
        out.setdefault(s["clump"], []).append(s)
    return out


def test_clumps_gather_tips_not_roots():
    U, D, f0, c = _lids()
    P = dict(PRESETS["YN"]["upper"], clumped=0, stray=0)
    free = generate_lid(U, f0, c, P, W, np.random.default_rng(5))
    P = dict(PRESETS["YN"]["upper"], clumped=1, clump_size=6, clump_size_var=0, clump_amount=.9, clump_amount_var=0,
             stray=0)
    cl = generate_lid(U, f0, c, P, W, np.random.default_rng(5))
    assert np.allclose([s["pts"][0] for s in free], [s["pts"][0] for s in cl])
    G = _groups(cl)
    assert all(len(g) >= 2 for g in G.values())

    def spread(S):
        out = []
        for g in _groups(S).values():
            tips = np.array([s["pts"][-1] for s in g])
            out.append(np.linalg.norm(tips - tips.mean(0), axis=1).mean())
        return np.mean(out)
    # the same strands grouped like `cl`, without the pull
    for s, t in zip(free, cl):
        s["clump"] = t["clump"]
    assert spread(cl) < .3 * spread(free)


def test_clumps_are_contiguous_along_the_lid():
    U, D, f0, c = _lids()
    S = generate_lid(U, f0, c, dict(PRESETS["ALS"]["upper"]), W, np.random.default_rng(2))
    seq = [s["clump"] for s in sorted(S, key=lambda s: s["u"])]
    assert seq == sorted(seq)


def test_clumped_share_and_single_lashes():
    U, D, f0, c = _lids()
    for share in (.3, .7):
        P = dict(PRESETS["ALS"]["upper"], count=300, clumped=share)
        S = generate_lid(U, f0, c, P, W, np.random.default_rng(4))
        n_in = sum(len(g) for g in _groups(S).values() if len(g) > 1)
        assert abs(n_in / 300 - share) < .03


def test_clump_size_variation_mixes_big_and_small():
    U, D, f0, c = _lids()
    P = dict(PRESETS["ALS"]["upper"], count=400, clumped=1, clump_size=4, clump_size_var=0)
    even = [len(g) for g in _groups(generate_lid(U, f0, c, P, W, np.random.default_rng(6))).values()]
    assert set(even[:-1]) == {4}                 # the last clump takes what is left
    P["clump_size_var"] = 1
    mixed = [len(g) for g in _groups(generate_lid(U, f0, c, P, W, np.random.default_rng(6))).values()]
    mixed = [k for k in mixed if k > 1]          # a lash left over when the clumps are drawn stays single
    assert 3.3 < np.mean(mixed) < 4.7
    assert min(mixed) == 2 and max(mixed) >= 9   # many small clumps, a few big ones (an exponential tail)
    assert np.median(mixed) <= 3


def test_strays_turn_about_the_root():
    U, D, f0, c = _lids()
    P = dict(PRESETS["Su"]["upper"], clumped=0, stray=0)
    base = generate_lid(U, f0, c, P, W, np.random.default_rng(8))
    P.update(stray=.5, stray_angle=20)
    st = generate_lid(U, f0, c, P, W, np.random.default_rng(8))
    assert np.allclose([s["pts"][0] for s in base], [s["pts"][0] for s in st])
    turned = [s for s in st if s.get("stray")]
    assert .35 < len(turned) / len(st) < .65
    for a, b in zip(base, st):
        da, db = a["pts"][1] - a["pts"][0], b["pts"][1] - b["pts"][0]
        ang = math.degrees(math.acos(np.clip(da @ db / np.linalg.norm(da) / np.linalg.norm(db), -1, 1)))
        assert ang < 20.5 and (ang > 9.5 if b.get("stray") else ang < 1e-3)


def test_lower_lid_has_no_lashes_at_the_inner_corner_in_every_preset():
    for name, P in PRESETS.items():
        assert P["lower"]["start"] >= .05, name      # measured: LD .073, Su .085, the rest above .1


def test_upper_lashes_are_longer_than_lower():
    for name, P in PRESETS.items():
        if name == "ShaJia":
            continue                                    # card lashes, read coarsely
        assert value(P["upper"], "length", .7) > value(P["lower"], "length", .7), name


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
    P = dict(PRESETS["YN"]["lower"], count=1, start=.5, end=.5000001, clumped=0, elevation_min=60, elevation_max=60,
             curl_base=40)
    P["curl"] = [[0, 1], [1, 1]]
    plane_y = -.6                                  # a "cheek" the strand must stay above
    crosses = lambda pts: bool((pts[:, 1] < plane_y).any())
    free = generate_lid(D, f0, c, P, W, np.random.default_rng(1))[0]
    kept = generate_lid(D, f0, c, P, W, np.random.default_rng(1), crosses=crosses)[0]
    assert crosses(free["pts"]) and not crosses(kept["pts"])
    assert kept["turned"] > 0 and not kept["crossing"]
    assert np.allclose(kept["pts"][0], free["pts"][0])
    L = lambda q: np.linalg.norm(np.diff(q, axis=0), axis=1).sum()
    assert abs(L(kept["pts"]) - L(free["pts"])) < 1e-9          # turned, not bent or cut


def test_value_times_ramp_and_min_max():
    P = {"length": [[0, .5], [1, 1]], "length_base": .4, "fan": [[0, 0], [1, 1]], "fan_min": -10, "fan_max": 30}
    assert abs(value(P, "length", 0) - .2) < 1e-9 and abs(value(P, "length", 1) - .4) < 1e-9
    assert abs(value(P, "fan", 0) + 10) < 1e-9 and abs(value(P, "fan", .5) - 10) < 1e-9
    assert value({"curl": [[0, 70], [1, 70]]}, "curl", .3) == 70     # no Value / Min / Max: the ramp alone


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_preset_ramps_are_normalised(name):
    for lid in ("upper", "lower"):
        P = PRESETS[name][lid]
        for k in SCALED:
            assert max(abs(b) for _, b in P[k]) == pytest.approx(1, abs=1e-3) and f"{k}_base" in P, (lid, k)
        for k in RANGED:
            v = [b for _, b in P[k]]
            assert min(v) >= -1e-6 and max(v) <= 1 + 1e-6 and P[f"{k}_min"] <= P[f"{k}_max"], (lid, k)


def test_width_ramp_thins_lashes_toward_the_corners():
    U, D, f0, c = _lids()
    P = dict(PRESETS["YN"]["upper"], clumped=0, stray=0)
    S = generate_lid(U, f0, c, P, W, np.random.default_rng(1))
    span = P["end"] - P["start"]
    by_v = sorted(((s["u"] - P["start"]) / span, s["thick"]) for s in S)
    assert by_v[0][1] < .7 and by_v[-1][1] < .7 and max(t for _, t in by_v) == pytest.approx(1, abs=1e-6)
    P.pop("width")                           # a lid without the ramp (nodes saved before it): full Width everywhere
    assert {s["thick"] for s in generate_lid(U, f0, c, P, W, np.random.default_rng(1))} == {1.0}


def test_lid_runs_on_past_the_corners_along_the_other_lid():
    up, dn = _eye()
    U, D = lid_pair(up, dn)
    assert np.allclose(U.pos([0, .5, 1]), Lid(up).pos([0, .5, 1]))        # 0..1 unchanged
    p = U.pos([1.2])[0]                                                     # past the outer corner: on the lower line
    assert np.min(np.linalg.norm(Lid(dn).P - p, axis=1)) < .02 and p[1] < 0
    q = D.pos([-.2])[0]                                                     # before the lower's inner corner: upper line
    assert np.min(np.linalg.norm(Lid(up).P - q, axis=1)) < .02 and q[1] > 0
    assert abs(np.linalg.norm(U.pos([1.2])[0] - U.pos([1.0])[0]) - .2 * U.length) < .05 * U.length
    f0, c = eye_axes(U, D, (0, 0, 1))
    for u in (1.1, 1.2, 1.3):                                               # still away from the opening
        t, f, a = frame(U, np.array([u]), f0, c)
        assert a[0] @ (U.pos([u])[0] - c) > 0


def test_lid_runs_straight_on_when_lids_do_not_meet():
    up, dn = _eye()
    U, _ = lid_pair(up, dn + np.array([0, -.5, 0]))                        # corners apart: along the end tangent
    t = Lid(up).tan([1.0])[0]
    d = U.pos([1.2])[0] - U.pos([1.0])[0]
    assert d @ t / np.linalg.norm(d) > .99


def test_end_past_one_makes_lashes_past_the_corner():
    U, D = lid_pair(*_eye())
    f0, c = eye_axes(U, D, (0, 0, 1))
    P = dict(PRESETS["YN"]["upper"], start=.8, end=1.3, clumped=0, stray=0)
    us = np.array([s["u"] for s in generate_lid(U, f0, c, P, W, np.random.default_rng(1))])
    assert us.max() > 1.2 and len(us) == P["count"]
