"""Loop Open geometry (bpy-free): docs/plans/loop_open_v0_1.md."""

from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path

import numpy as np
import pytest

_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/loop_open_logic.py"
)
_spec = importlib.util.spec_from_file_location("monofx_loop_open_logic", _PATH)
assert _spec and _spec.loader
lo = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = lo
_spec.loader.exec_module(lo)


def _ellipse(n=16, a=1.0, b=0.5, x0=0.0):
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.stack([x0 + a * np.cos(ang), np.zeros(n), b * np.sin(ang)], axis=1)


def _ring_edges(n):
    return [(i, (i + 1) % n) for i in range(n)]


def test_order_closed_loop():
    edges = _ring_edges(8)
    random.Random(3).shuffle(edges)
    order, closed = lo.order_loop(list(range(8)), edges)
    assert closed
    assert sorted(order) == list(range(8))
    for i in range(8):
        a, b = order[i], order[(i + 1) % 8]
        assert (a - b) % 8 in (1, 7)


def test_order_refuses_branch():
    edges = _ring_edges(6) + [(0, 3)]
    with pytest.raises(lo.LoopError):
        lo.order_loop(list(range(6)), edges)


def test_order_refuses_two_loops():
    edges = _ring_edges(4) + [(4 + a, 4 + b) for a, b in _ring_edges(4)]
    with pytest.raises(lo.LoopError):
        lo.order_loop(list(range(8)), edges)


def test_order_refuses_empty():
    with pytest.raises(lo.LoopError):
        lo.order_loop([], [])


def _half_arc(n=9, x_end=0.0):
    ang = np.linspace(np.pi / 2, -np.pi / 2, n)
    pts = np.stack([np.cos(ang), np.zeros(n), 0.5 * np.sin(ang)], axis=1)
    pts[0, 0] = pts[-1, 0] = x_end
    return pts


def test_half_loop_needs_mirror_plane():
    m = lo.Mirror(axis=0, origin=0.0, tol=1e-4)
    lo.check_open_ends(_half_arc(), False, m)
    with pytest.raises(lo.LoopError):
        lo.check_open_ends(_half_arc(x_end=0.01), False, m)


def test_open_without_mirror_refused():
    with pytest.raises(lo.LoopError):
        lo.check_open_ends(_half_arc(), False, None)


def test_closed_needs_no_mirror():
    lo.check_open_ends(_ellipse(), True, None)


def test_frame_eye():
    pos = _ellipse(16, 1.0, 0.5)
    fr = lo.loop_frame(list(range(16)), pos, True, None)
    assert {fr.corner_a, fr.corner_b} == {0, 8}
    assert fr.t[fr.order.index(fr.corner_a)] == pytest.approx(0.0)
    assert fr.t[fr.order.index(fr.corner_b)] == pytest.approx(0.5)
    side1 = [v for v, t in zip(fr.order, fr.t) if 0 < t < 0.5]
    assert all(pos[v, 2] > 0 for v in side1)
    assert fr.width == pytest.approx(2.0)


def test_frame_half_mouth():
    pos = _half_arc(9)
    fr = lo.loop_frame(list(range(9))[::-1], pos, False, lo.Mirror(0, 0.0, 1e-4))
    assert pos[fr.order[0], 2] > 0
    assert fr.t[0] == pytest.approx(0.0) and fr.t[-1] == pytest.approx(1.0)
    assert fr.corner_a == 4 and fr.corner_b is None
    assert fr.t[fr.order.index(4)] == pytest.approx(0.5)
    assert fr.width == pytest.approx(2.0)


def test_control_ts_counts():
    c = lo.control_ts(True, 3)
    assert len(c) == 8 and c[0] == 0 and 0.5 in list(c)
    o = lo.control_ts(False, 3)
    assert len(o) == 9 and o[0] == 0 and o[-1] == 1 and 0.5 in list(o)


def test_pairs_mirror_across_corners():
    ts = lo.control_ts(True, 3)
    pairs = lo.control_pairs(True, 3)
    assert len(pairs) == 3
    for i, j in pairs:
        assert (ts[i] + ts[j]) % 1.0 == pytest.approx(0.0)
    # A half loop also pairs its two ends (the lip centres meet on Close).
    ts = lo.control_ts(False, 2)
    pairs = lo.control_pairs(False, 2)
    assert len(pairs) == 3 and (0, len(ts) - 1) in pairs
    for i, j in pairs:
        assert ts[i] + ts[j] == pytest.approx(1.0)
        assert 0 <= ts[i] < 0.5


def test_fit_sphere():
    rng = np.random.default_rng(1)
    d = rng.normal(size=(200, 3))
    d /= np.linalg.norm(d, axis=1)[:, None]
    pts = np.array([1.0, 2.0, 3.0]) + 1.5 * d + rng.normal(scale=1e-3, size=(200, 3))
    c, r = lo.fit_sphere(pts)
    assert np.allclose(c, [1, 2, 3], atol=1e-2)
    assert r == pytest.approx(1.5, abs=1e-2)


def test_close_meet_linear():
    ctrl = np.array([[0, 0, 1.0], [0, 0, -1.0]])
    out = lo.close_positions(ctrl, [(0, 1)], 0.3, None)
    assert np.allclose(out[:, 2], -0.4)


def test_close_on_sphere_keeps_radius():
    ctrl = np.array([[0, 0.6, 0.8], [0, 0.6, -0.8], [1.0, 0, 0]])
    out = lo.close_positions(ctrl, [(0, 1)], 0.3, np.zeros(3))
    assert np.allclose(np.linalg.norm(out, axis=1), 1.0)
    assert np.allclose(out[2], ctrl[2])


def test_default_names():
    assert lo.default_rig_name(0.5, set()) == "Loop_L"
    assert lo.default_rig_name(0.5, {"Loop_L"}) == "Loop_L.001"
    assert lo.default_rig_name(-0.5, set()) == "Loop_R"
    assert lo.default_rig_name(0.0, set()) == "Loop_C"


def test_shape_key_names():
    assert lo.shape_key_name("Loop_L", "close", set()) == "Loop_L_close"
    assert lo.shape_key_name("Loop_L", "open", set()) == "Loop_L_open"
    assert lo.shape_key_name("Loop_L", "", set()) == "Loop_L_shape"
    assert lo.shape_key_name("Loop_L", "close", {"Loop_L_close"}) == "Loop_L_close.001"


def test_frame_round_loop_corners_on_x():
    """A round loop has no long axis: the corners go along x, not a random diagonal."""
    for start in (0.0, 0.4, 1.1):
        ang = start + np.linspace(0, 2 * np.pi, 24, endpoint=False)
        pos = np.stack([np.cos(ang), np.zeros(24), np.sin(ang)], axis=1)
        fr = lo.loop_frame(list(range(24)), pos, True, None)
        d = pos[fr.corner_b] - pos[fr.corner_a]
        assert abs(d[0]) / np.linalg.norm(d) > 0.97
        side1 = [v for v, t in zip(fr.order, fr.t) if 0 < t < 0.5]
        assert np.mean(pos[side1, 2]) > 0


def test_polyline_params_on_and_between_points():
    line = np.array([[0.0, 0, 0], [1, 0, 0], [2, 0, 0], [2, 0, 1]])
    pts = np.array([[1.0, 0, 0], [1.5, 0.1, 0], [2.0, 0, 0.25]])
    np.testing.assert_allclose(lo.polyline_params(pts, line, False), [1.0, 1.5, 2.25], atol=1e-9)


def test_polyline_params_closed_wraps():
    sq = np.array([[0.0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]])
    pts = np.array([[0.0, 0, 0.5], [0.5, 0, 0]])
    np.testing.assert_allclose(lo.polyline_params(pts, sq, True), [3.5, 0.5], atol=1e-9)


def _closed_mouth(k=3, gap=0.0):
    """Controls of a closed loop along x, lips ``gap`` apart in z, the loop's face toward -y."""
    ts = lo.control_ts(True, k)
    ctrl = []
    for t in ts:
        x = -np.cos(2 * np.pi * t)  # corners at t 0 (x -1) and 0.5 (x 1)
        z = (gap / 2) * (1 if 0 < t < 0.5 else -1 if t > 0.5 else 0)
        ctrl.append([x, -1.0, z])
    return np.array(ctrl)


def test_open_direction_up_and_across():
    ctrl = _closed_mouth()
    d = lo.open_direction(ctrl, True, 3, pivot=np.array([0.0, 0.0, 0.0]), mirror_axis=-1)
    assert np.allclose(d, [0, 0, 1], atol=1e-6)


def test_wide_positions_open_a_closed_mouth():
    ctrl = _closed_mouth()
    out = lo.wide_positions(ctrl, True, 3, height=0.8, upper_share=0.25, d=np.array([0, 0, 1.0]),
                            a_is_up=True, pivot=None)
    # corners stay, the middle pair opens by the whole height, split 1/4 up, 3/4 down
    assert np.allclose(out[[0, 4]], ctrl[[0, 4]])
    assert np.isclose(out[2, 2] - ctrl[2, 2], 0.2) and np.isclose(out[6, 2] - ctrl[6, 2], -0.6)
    # the side pairs open less (parabola: 3/4 at a quarter of the width)
    assert np.isclose(out[1, 2] - out[7, 2], 0.6)
    # the other axes are untouched without a pivot
    assert np.allclose(out[:, :2], ctrl[:, :2])


def test_wide_positions_side_b_up():
    ctrl = _closed_mouth()
    out = lo.wide_positions(ctrl, True, 3, height=0.8, upper_share=0.5, d=np.array([0, 0, 1.0]),
                            a_is_up=False, pivot=None)
    assert out[2, 2] < ctrl[2, 2] and out[6, 2] > ctrl[6, 2]


def test_wide_positions_on_sphere_keep_radius():
    ctrl = _closed_mouth()
    piv = np.array([0.0, 0.5, 0.0])
    out = lo.wide_positions(ctrl, True, 3, height=0.8, upper_share=0.5, d=np.array([0, 0, 1.0]),
                            a_is_up=True, pivot=piv)
    assert np.allclose(np.linalg.norm(out - piv, axis=1), np.linalg.norm(ctrl - piv, axis=1))
    assert out[2, 2] > 0.3 and out[6, 2] < -0.3


def test_wide_positions_half_mouth_seam_opens_most():
    ts = lo.control_ts(False, 3)  # 9 controls: 0 and 8 on the seam, 4 the corner
    ctrl = np.array([[1 - abs(1 - 2 * t), -1.0, 0.0] for t in ts])  # seam x 0, corner x 1
    out = lo.wide_positions(ctrl, False, 3, height=0.4, upper_share=0.5, d=np.array([0, 0, 1.0]),
                            a_is_up=True, pivot=None)
    rise = out[:, 2] - ctrl[:, 2]
    assert np.isclose(rise[0], 0.2) and np.isclose(rise[8], -0.2) and np.isclose(rise[4], 0.0)
    assert 0 < rise[2] < rise[0]


def test_side_a_up_by_controls_then_by_neighbours():
    d = np.array([0, 0, 1.0])
    # open eye: the controls decide
    assert lo.side_a_up(np.array([0, 0, 0.3]), np.array([0, 0, -0.3]), None, None, d, 1.0)
    assert not lo.side_a_up(np.array([0, 0, -0.3]), np.array([0, 0, 0.3]), None, None, d, 1.0)
    # closed lips: the controls tie, the rings around each lip decide
    a, b = np.zeros(3), np.zeros(3)
    assert lo.side_a_up(a, b, np.array([0, 0, 0.02]), np.array([0, 0, -0.03]), d, 1.0)
    assert not lo.side_a_up(a, b, np.array([0, 0, -0.02]), np.array([0, 0, 0.03]), d, 1.0)


def test_shape_key_name_wide():
    assert lo.shape_key_name("Mouth", "wide", set()) == "Mouth_wide"


def test_open_direction_facing_up_goes_to_plus_y():
    ts = lo.control_ts(True, 3)
    ctrl = np.array([[-np.cos(2 * np.pi * t), 0.0, 1.0] for t in ts])
    d = lo.open_direction(ctrl, True, 3, pivot=np.zeros(3), mirror_axis=-1)
    assert np.allclose(d, [0, 1, 0], atol=1e-6)


def _polar(rings=4, segs=16, half=False):
    """Concentric rings (ring 0 the smallest, radius 1 + r) of quads; half: x >= 0 only, ends on x = 0."""
    if half:
        angs = np.linspace(-np.pi / 2, np.pi / 2, segs + 1)
    else:
        angs = np.linspace(0, 2 * np.pi, segs, endpoint=False)
    n = len(angs)
    pos = np.array([[(1 + r) * np.cos(a), 0.0, (1 + r) * np.sin(a)] for r in range(rings) for a in angs])
    pos[np.abs(pos[:, 0]) < 1e-9, 0] = 0.0
    vid = lambda r, i: r * n + i  # noqa: E731
    edges, faces = [], []
    last = n if not half else n - 1
    for r in range(rings):
        for i in range(last):
            edges.append((vid(r, i), vid(r, (i + 1) % n)))
    for r in range(rings - 1):
        for i in range(n):
            edges.append((vid(r, i), vid(r + 1, i)))
        for i in range(last):
            j = (i + 1) % n
            faces.append((vid(r, i), vid(r, j), vid(r + 1, j), vid(r + 1, i)))
    return pos, edges, faces, n


def _within(sel, edges, faces):
    s = set(sel)
    return [e for e in edges if e[0] in s and e[1] in s], [f for f in faces if all(v in s for v in f)]


def test_band_single_loop_is_itself():
    pos, edges, faces, n = _polar()
    sel = list(range(n, 2 * n))
    e, f = _within(sel, edges, faces)
    verts, ledges = lo.band_loop(sel, e, f, pos, None)
    assert sorted(verts) == sel and len(ledges) == n


def test_band_picks_the_smallest_boundary_loop():
    pos, edges, faces, n = _polar(rings=4)
    sel = list(range(n, 4 * n))  # rings 1, 2, 3
    e, f = _within(sel, edges, faces)
    verts, ledges = lo.band_loop(sel, e, f, pos, None)
    assert sorted(verts) == list(range(n, 2 * n))
    order, closed = lo.order_loop(verts, ledges)
    assert closed and len(order) == n


def test_band_two_loops_apart_refused():
    pos, edges, faces, n = _polar(rings=4)
    sel = list(range(0, n)) + list(range(2 * n, 3 * n))
    e, f = _within(sel, edges, faces)
    try:
        lo.band_loop(sel, e, f, pos, None)
    except lo.LoopError:
        return
    raise AssertionError("two loops with a gap are refused")


def test_band_half_mouth_leaves_out_the_seam():
    pos, edges, faces, n = _polar(rings=3, segs=8, half=True)
    sel = list(range(0, 3 * n))
    e, f = _within(sel, edges, faces)
    mirror = lo.Mirror(axis=0, origin=0.0, tol=1e-4)
    verts, ledges = lo.band_loop(sel, e, f, pos, mirror)
    assert sorted(verts) == list(range(0, n))
    order, closed = lo.order_loop(verts, ledges)
    assert not closed and {order[0], order[-1]} == {0, n - 1}


def test_band_refuses_a_patch():
    pos, edges, faces, n = _polar(rings=2, segs=4)
    sel = [0, 1, 4, 5]  # one quad: no loop at all
    e, f = _within(sel, edges, faces)
    try:
        verts, ledges = lo.band_loop(sel, e, f, pos, None)
        lo.order_loop(verts, ledges)
    except lo.LoopError:
        return
    raise AssertionError("a single quad is not a loop")


def test_controls_per_side_inverts_control_ts():
    for closed in (True, False):
        for k in range(1, 8):
            assert lo.controls_per_side(len(lo.control_ts(closed, k)), closed) == k
