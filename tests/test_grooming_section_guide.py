"""t164: the true-size section guide at a picked handle (`points_view.section_cut`, `section_shape`,
`section_guide`): the made mesh cut at the handle's plane gives the ellipse's size and angle."""
from __future__ import annotations

import math

import numpy as np

from tools.fx.grooming import points_view as pv


def _card(width=2.0, depth=0.2, turn_deg=0.0, n=41, length=10.0, z=0.0, back=False):
    """A flattened tube along x (or back along -x), width on y, depth on z, turned about x: (points, triangles)."""
    a = math.radians(turn_deg)
    ring = np.array([[0, -width / 2, -depth / 2], [0, width / 2, -depth / 2], [0, width / 2, depth / 2],
                     [0, -width / 2, depth / 2]], float)
    R = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    xs = np.linspace(0.0, length, n)
    P = np.concatenate([(ring @ R.T) + [x, 0.0, z] for x in xs])
    T = []
    for i in range(n - 1):
        for j in range(4):
            q = (i * 4 + j, i * 4 + (j + 1) % 4, (i + 1) * 4 + (j + 1) % 4, (i + 1) * 4 + j)
            T += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
    return P, np.array(T)


def test_a_turned_flat_card_reads_its_size_and_angle():
    P, T = _card(turn_deg=30.0)
    c = [5.1, 0.0, 0.0]
    sh = pv.section_shape(pv.section_cut(P, T, c, [1, 0, 0]), c, [1, 0, 0], [0, 1, 0])
    assert abs(sh["width"] - 2.0) < 1e-9 and abs(sh["depth"] - 0.2) < 1e-9
    assert abs(math.degrees(sh["angle"]) - 30.0) < 1e-6
    # the handle's own tilt is already 30 deg: the cut lies along it
    sh2 = pv.section_shape(pv.section_cut(P, T, c, [1, 0, 0]), c, [1, 0, 0], [0, 1, 0], tilt=math.radians(30))
    assert abs(sh2["angle"]) < 1e-6 and abs(sh2["width"] - 2.0) < 1e-9


def test_the_cut_keeps_the_piece_nearest_the_handle():
    """A second card 3 units off crosses the same plane: its cut is another place's."""
    P1, T1 = _card()
    P2, T2 = _card(width=5.0, z=3.0)
    P = np.concatenate([P1, P2])
    T = np.concatenate([T1, T2 + len(P1)])
    cut = pv.section_cut(P, T, [4.9, 0, 0], [1, 0, 0])
    assert len(cut) and np.all(np.abs(cut[:, 2]) < 0.2)
    sh = pv.section_shape(cut, [4.9, 0, 0], [1, 0, 0], [0, 1, 0])
    assert abs(sh["width"] - 2.0) < 1e-9


def test_a_round_cut_takes_the_tilted_axis_and_a_miss_is_none():
    P, T = _card(width=1.0, depth=1.0)
    c = [5.0, 0, 0]
    sh = pv.section_shape(pv.section_cut(P, T, c, [1, 0, 0]), c, [1, 0, 0], [0, 1, 0])
    assert sh["angle"] == 0.0 and abs(sh["width"] - 1.0) < 1e-9
    assert len(pv.section_cut(P, T, [50.0, 0, 0], [1, 0, 0])) == 0
    assert pv.section_shape(np.zeros((0, 3)), c, [1, 0, 0], [0, 1, 0]) is None


def test_an_off_centre_cut_keeps_its_place():
    P, T = _card()
    P = P + [0.0, 0.7, 0.0]                          # the card lies 0.7 to the side of the handle
    c = [5.0, 0, 0]
    sh = pv.section_shape(pv.section_cut(P, T, c, [1, 0, 0]), c, [1, 0, 0], [0, 1, 0])
    assert np.allclose(sh["offset"], (0.7, 0.0))


def test_the_guide_is_the_ellipse_the_axes_and_follows_a_drag():
    sh = {"angle": math.radians(30), "width": 2.0, "depth": 0.4, "offset": (0.0, 0.0)}
    g = pv.section_guide([0, 0, 0], [1, 0, 0], [0, 1, 0], sh)
    assert g["ellipse"].shape == (48, 3) and np.allclose(g["ellipse"][:, 0], 0.0)
    assert abs(np.linalg.norm(g["width"][1] - g["width"][0]) - 2.0) < 1e-9
    w = g["width"][1] - g["width"][0]
    assert abs(math.degrees(math.atan2(w[2], w[1])) - 30.0) < 1e-6
    span = np.concatenate(g["depth"])
    assert abs(np.ptp(span @ np.array([0, -math.sin(math.radians(30)), math.cos(math.radians(30))])) - 0.4) < 1e-9
    big = pv.section_guide([0, 0, 0], [1, 0, 0], [0, 1, 0], sh, width_x=1.5, depth_x=0.5,
                           tilt=math.radians(10))
    assert abs(np.linalg.norm(big["width"][1] - big["width"][0]) - 3.0) < 1e-9
    w = big["width"][1] - big["width"][0]
    assert abs(math.degrees(math.atan2(w[2], w[1])) - 40.0) < 1e-6   # the tilt drag turns it live
