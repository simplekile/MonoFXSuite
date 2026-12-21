"""t248 (the user, 2026-12-17, hair_back_08 after Measure again: "sai từ phần guide"): the guide and the strands of a card
that ends on a slant. The guide jumped to the long side once the short one had ended, then hooked out to the point; the
rails of the narrow edge ran on along the end edge and took a bundle of strands across the others' ends."""
from __future__ import annotations

import inspect
from pathlib import Path

import numpy as np
import pytest

from tests.test_grooming_tip_rings import N, STATIONS, _card, _far
from tools.fx.grooming import config, logic

ROOT = Path(__file__).resolve().parents[1]


def _measure(F, P):
    """(guide points, tangents, axes, rails) as `grooming_adapter.measure_records` measures a Loop card; a tool before
    t248 has no `slanted_record` and stops at the first reading."""
    cr = logic.card_rings(F, P, first=P[:N].mean(0))
    assert cr.why == ""
    rec = logic.loop_record(P, cr, STATIONS, faces=F)
    runs, nr = logic.card_rails(P, F, cr, P[:, 2])
    rails = logic.rail_record(P, runs, nr, rec[0], rec[2], tangents=rec[1])
    if rails is None:
        rec = logic.loop_record(P, cr, STATIONS, faces=F, cut_tip=False)
    LP, LT, LA, LW, LD, _tw, _u, LR, LC = rec
    tips = logic.tip_rings(P, F, cr, LP, LT, LA, LW, LD, LR, LC, P[:, 2])
    again = logic.slanted_record(P, F, cr, P[:, 2], LP, LT) if tips and hasattr(logic, "slanted_record") else None
    if again is not None:
        rec, rails, tips = again
    return [np.asarray(v, float).reshape(-1, 3) for v in rec[:3]] + [rails, tips]


def _turns(X):
    d = np.diff(X, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return np.degrees(np.arccos(np.clip((d[1:] * d[:-1]).sum(1), -1, 1)))


def _on_rails(SP, T, A, rails):
    """Each rail's places in space, as the HDA's `rail_at` puts them back (u over 1: the last segment run on)."""
    nt, nb, S = (int(v) for v in rails[:3])
    Q = np.asarray(rails[4 + nt + nb:], float).reshape(-1, 3)
    x = Q[:, 0] * (len(SP) - 1)
    i = np.clip(np.floor(x).astype(int), 0, len(SP) - 2)
    w = (x - i)[:, None]
    c, w = SP[i] * (1 - w) + SP[i + 1] * w, np.minimum(w, 1)
    a, b = (V[i] * (1 - w) + V[i + 1] * w for V in (A, np.cross(T, A)))
    a, b = (v / np.linalg.norm(v, axis=1, keepdims=True) for v in (a, b))
    return (c + a * Q[:, 1:2] + b * Q[:, 2:]).reshape(nt + nb, S, 3)


@pytest.mark.parametrize("slant", [1.0, 2.0, -2.0])
def test_the_guide_of_a_slanted_card_runs_down_its_middle_with_no_hook(slant):
    F, P = _card(slant)
    SP, *_ = _measure(F, P)
    assert _turns(SP).max() < 6.0
    assert np.linalg.norm(SP[-1] - P[-N:].mean(0)) < 0.15                # the middle of the end edge, not its point
    assert np.abs(SP[:, 0]).max() < 0.2                                 # a straight card: never off to one side


@pytest.mark.parametrize("slant", [1.0, 2.0, -2.0])
def test_every_rail_of_a_slanted_card_flows_to_its_end_edge(slant):
    F, P = _card(slant)
    SP, T, A, rails, _tips = _measure(F, P)
    assert rails is not None
    R = _on_rails(SP, T, A, rails)
    assert _far(R[:, -1], P[-N:]) < 0.05                                # short on the short side, long at the point
    way = R[:, -1] - R[:, -4]
    way /= np.linalg.norm(way, axis=1, keepdims=True)
    assert np.degrees(np.arccos(way[:, 2].min())) < 12.0                # down the lock, none along the end edge
    assert R[:, -1, 2].max() - R[:, -1, 2].min() > 2.5 * abs(slant)


def test_strands_keep_their_depth_to_a_slanted_end():
    """The cap share is 1: past it the HDA draws the strands inside out to the two sides and smooths their path, from the
    middle of the lock on here (a hollow lock, the bend's corner cut off)."""
    F, P = _card(2.0)
    assert _measure(F, P)[3][3] == 1.0


def test_a_card_that_narrows_to_its_point_is_measured_as_before():
    F, P = _card(0.0, point=0.03)
    cr = logic.card_rings(F, P, first=P[:N].mean(0))
    rec = logic.loop_record(P, cr, STATIONS, faces=F)
    runs, nr = logic.card_rails(P, F, cr, P[:, 2])
    got = _measure(F, P)
    assert got[4] is None
    assert np.array_equal(got[0], np.asarray(rec[0]).reshape(-1, 3))
    assert got[3] == logic.rail_record(P, runs, nr, rec[0], rec[2], tangents=rec[1])
    assert max(got[3][4 + int(got[3][0] + got[3][1])::3]) <= 1.0        # no place past the guide's end


def test_rails_whose_strands_swing_between_two_places_are_seen():
    """A tube curled tighter than it is thick: on its inner side u runs back along the guide. The places alone look
    fine, what the HDA reads between them does not."""
    K, S = 49, 6
    t = np.linspace(0, 1.6 * np.pi, K)
    SP = np.column_stack([np.cos(t), np.sin(t), 0 * t])
    T = np.column_stack([-np.sin(t), np.cos(t), 0 * t])
    A = np.tile([0.0, 0.0, 1.0], (K, 1))

    def rails(depth):
        out = [2.0, 2.0, float(S), 1.0, 0.0, 1.0, 0.0, 1.0]
        for b, a in ((depth, -0.3), (depth, 0.3), (0.0, -0.3), (0.0, 0.3)):
            for k in range(S):
                u = k / (S - 1) if b == 0 else [0.0, 0.25, 0.65, 0.35, 0.75, 1.0][k]
                out += [u, a, b]
        return out
    assert logic._rail_turn_between(rails(0.4), SP, A, T) > config.MEASURED_RAIL_STRAND_TURN
    flat = rails(0.0)
    for j in range(2):                                                   # the same places along the guide, in order
        for k in range(S):
            flat[8 + (j * S + k) * 3] = k / (S - 1)
    assert logic._rail_turn_between(flat, SP, A, T) < config.MEASURED_RAIL_STRAND_TURN


def test_the_hda_reads_a_place_past_the_guides_end():
    """`spine_v` runs on past the end by itself; the frame and the edits' scale there are the end's."""
    vex = (ROOT / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")        # it imports hou
    vex = vex[vex.index("vector rail_at("):vex.index("float rail_pick(")]
    assert "w = min(max(u, rd[len(rd) - 1]), 1)" in vex and "ue = min(u, 1)" in vex
    assert "spine_f(SW, ue)" in vex and "spine_v(SP, u)" in vex


def test_measure_reads_a_slanted_card_again():
    src = (ROOT / "apps/houdini/grooming_adapter.py").read_text(encoding="utf-8")
    assert "logic.slanted_record(" in src[src.index("tips = logic.tip_rings("):]
    assert "slant_from" in inspect.signature(logic.loop_record).parameters


def test_strands_fill_a_slanted_card_to_its_edges_whatever_the_cross_spread():
    """cross_spread 0.63 (the user's Helen) left hair_back_03's strands at 0.78 of the half width: its corner was bare."""
    src = (ROOT / "tools/fx/grooming/build_hda.py").read_text(encoding="utf-8")
    vex = src[src.index('VEX_ROOT_SPREAD = """'):src.index("# t165 round 3 (the user, 2026-12-09")]
    after = vex[vex.index("if (rd[3] >= 1)"):]
    assert 'setprimattrib(0, "fit_s", pr, ps[pr])' in after and 'setprimattrib(0, "fit_t", pr, pt[pr])' in after
    assert '"root_spread", VEX_ROOT_SPREAD, DETAIL, [take_keep, begin])' in src
