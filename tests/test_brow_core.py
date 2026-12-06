"""MONO Brow core (tools/fx/brow/core.py): the rules the user set for a brow, checked in the brow plane."""
import json
import math
import os

import numpy as np
import pytest

from tools.fx.brow.core import Curve, generate

PRESETS = json.load(open(os.path.join(os.path.dirname(__file__), "..", "tools", "fx", "brow", "presets.json"),
                         encoding="utf-8"))


def _arch(n=60, peak=.55, height=.06, tail=-.12):
    u = np.linspace(0, 1, n)
    y = np.where(u < peak, height * np.sin(u / peak * math.pi / 2), height + (tail - height) * ((u - peak) / (1 - peak)) ** 2)
    return np.column_stack([u, y])


def _band(P):
    xs, hs = zip(*P["band"])
    return lambda u: float(np.interp(u, xs, hs))


def _curve(P, **kw):
    return Curve(_arch(), _band(P), **kw)


def _turns(pts):
    d = np.diff(pts, axis=0)
    return np.diff(np.unwrap(np.arctan2(d[:, 1], d[:, 0])))


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_every_strand_bends_once_clockwise(name):
    for s in generate(_curve(PRESETS[name]), PRESETS[name], n=150, seed=3):
        assert _turns(s["pts"]).max() <= 1e-9          # heading only turns clockwise: one bend, no kink


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_count_and_both_layers(name):
    S = generate(_curve(PRESETS[name]), PRESETS[name], n=150, seed=3)
    assert abs(len(S) - 150) <= 8
    top = sum(s["layer"] == "top" for s in S) / len(S)
    assert .25 < top < .75


def test_follow_one_lands_the_tip_on_the_curve():
    P = dict(PRESETS["YN"])
    C = _curve(P)
    S = [s for s in generate(C, P, n=180, seed=5) if s["u"] > .98]
    assert S
    d = C.to_sd(np.array([s["pts"][-1] for s in S]))[:, 1]
    assert np.abs(d).max() < 1e-3


def test_one_tail_not_two():
    P = PRESETS["LD"]
    S = generate(_curve(P), P, n=180, seed=5)
    tail = [s for s in S if s["u"] > .9]
    tips = {L: np.array([s["pts"][-1] for s in tail if s["layer"] == L]) for L in ("bottom", "top")}
    assert len(tips["bottom"]) and len(tips["top"])
    assert abs(tips["bottom"][:, 1].mean() - tips["top"][:, 1].mean()) < .03


def test_the_tail_keeps_drooping_past_the_drawn_end():
    C = _curve(PRESETS["YN"])
    end = C.world(C.L, 0)[0]
    past = C.world(C.L + .2, 0)[0]
    t_end = C.T[int(np.argmin(abs(C.s - C.L)))]
    straight = end + t_end * .2
    assert past[1] < straight[1] - .005                  # it bends down, not on along the last tangent


def test_roots_end_leaves_the_rest_of_the_curve_to_the_tips():
    P = PRESETS["YN"]
    full = Curve(_arch(), _band(P))
    part = Curve(_arch(), _band(P), root_len=full.L * .8)
    S = generate(part, P, n=150, seed=2)
    roots = np.array([s["pts"][0] for s in S])
    assert part.to_sd(roots)[:, 0].max() <= part.L * 1.05


def test_outlines_hold_the_roots():
    P = PRESETS["YN"]
    C = Curve(_arch(), _band(P), sides=lambda u: (.03, .05))
    roots = np.array([s["pts"][0] for s in generate(C, P, n=150, seed=4)])
    d = C.to_sd(roots)[:, 1]
    assert d.min() >= -.03 - 1e-6 and d.max() <= .05 + 1e-6


def test_limit_keeps_strands_inside_the_band_and_their_length():
    P = dict(PRESETS["ShaJia"])
    C = _curve(P)
    free = generate(C, P, n=150, seed=4)
    P["tip_limit"] = .15
    lim = generate(C, P, n=150, seed=4)
    for s in lim:
        sd = C.to_sd(s["pts"])
        over = sd[:, 1] - np.array([C.above(C.u_at(x), .5) + .15 * C.h(C.u_at(x)) for x in sd[:, 0]])
        assert over.max() <= 1e-3
        assert _turns(s["pts"]).max() <= 1e-9
    assert abs(np.median([s["length"] for s in lim]) - np.median([s["length"] for s in free])) < .01
