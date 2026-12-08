"""t164: the measured record follows the card's own narrowing to its point (`logic.card_slices`, `cut_outline`,
`measured_sliced`), on a synthetic card: a flattened tube along x whose width tapers to a point."""
from __future__ import annotations

import math

import numpy as np

from tools.fx.grooming import config, logic

L = 20.0
THICK = 0.2


def _width(x):
    """2 wide up to x = 12, then straight down to 0.02 at the tip (a card narrowing fast near its end)."""
    x = np.asarray(x, dtype=float)
    return np.where(x < 12.0, 2.0, 2.0 + (0.02 - 2.0) * (x - 12.0) / (L - 12.0))


def _card(n: int = 81):
    """A ring of 4 points (width x thickness) at n places along x, quads between rings: its edges (e0, e1)."""
    xs = np.linspace(0.0, L, n)
    ring = []
    for x in xs:
        hw = 0.5 * float(_width(x))
        ring.append([(x, -hw, -THICK / 2), (x, hw, -THICK / 2), (x, hw, THICK / 2), (x, -hw, THICK / 2)])
    ring = np.asarray(ring)
    e0, e1 = [], []
    for i in range(n - 1):
        for j in range(4):
            quad = [ring[i, j], ring[i, (j + 1) % 4], ring[i + 1, (j + 1) % 4], ring[i + 1, j]]
            for v in range(4):
                e0.append(quad[v])
                e1.append(quad[(v + 1) % 4])
    return np.asarray(e0), np.asarray(e1)


def _spine(k: int = 21):
    P = np.column_stack([np.linspace(0.0, L, k), np.zeros(k), np.zeros(k)])
    T = np.tile([1.0, 0.0, 0.0], (k, 1))
    X = np.tile([0.0, 1.0, 0.0], (k, 1))
    return P, T, X


def _samples(m: int = 4000, seed: int = 3):
    rng = np.random.default_rng(seed)
    x = rng.uniform(0.0, L, m)
    y = (rng.uniform(-0.5, 0.5, m)) * _width(x)
    z = rng.choice([-THICK / 2, THICK / 2], m)
    return np.column_stack([x, y, z])


def test_card_slices_reads_the_cut_at_each_station():
    P, T, X = _spine()
    e0, e1 = _card()
    st, a, b = logic.card_slices(P, T, X, e0, e1, stations=[5, 15, 19])
    assert set(st.tolist()) == {5, 15, 19}
    for k in (5, 15, 19):
        s_ = st == k
        assert abs(np.ptp(a[s_]) - float(_width(P[k, 0]))) < 1e-9
        assert abs(np.ptp(b[s_]) - THICK) < 1e-9


def test_card_slices_keeps_only_the_nearest_stations_cut():
    """A card folded back (a U) crosses a station's plane twice: the other leg's cut belongs to that leg's station."""
    xs = np.linspace(0.0, 10.0, 11)
    P = np.vstack([np.column_stack([xs, 0 * xs, 0 * xs]), np.column_stack([xs[::-1], 0 * xs, 0 * xs + 3.0])])
    T = np.vstack([np.tile([1.0, 0, 0], (11, 1)), np.tile([-1.0, 0, 0], (11, 1))])
    X = np.tile([0.0, 1.0, 0.0], (22, 1))
    e0, e1 = [], []
    for z in (0.0, 3.0):
        for i in range(40):
            x0, x1 = 10.0 * i / 40, 10.0 * (i + 1) / 40
            quad = [(x0, -1, z), (x1, -1, z), (x1, 1, z), (x0, 1, z)]
            for v in range(4):
                e0.append(quad[v])
                e1.append(quad[(v + 1) % 4])
    st, a, b = logic.card_slices(P, T, X, e0, e1, stations=[5])
    assert len(st) and np.all(st == 5)
    assert np.all(np.abs(b) < 1e-9)                 # only the first leg's cut (the other lies 3 off)
    assert abs(np.ptp(a) - 2.0) < 1e-9


def test_cut_outline_of_a_rectangle_is_the_box():
    a = np.array([-1.0, 1.0, 1.0, -1.0, 0.0, 0.0])
    b = np.array([-0.1, -0.1, 0.1, 0.1, 0.1, -0.1])
    st = np.zeros(6, int)
    R = logic.cut_outline(a, b, st, [2.0], [0.2], np.zeros((1, 2)))
    th = 2 * math.pi * np.arange(config.MEASURED_ANGLES) / config.MEASURED_ANGLES
    box = 1.0 / np.maximum(np.abs(np.cos(th)), np.abs(np.sin(th)))
    assert np.allclose(R[0], box, atol=1e-9)


def test_measured_sliced_follows_the_card_to_its_point():
    P, T, X = _spine()
    e0, e1 = _card()
    S = _samples()
    k = len(P)
    W = np.full(k, 2.0)                       # the samples' widths read the wide part, as on Helen
    D = np.full(k, THICK)
    out = logic.measured_sliced(P, T, X, W, D, np.zeros(k), S, e0, e1)
    Pn, Tn, Xn, Wn, Dn, Tw, u, R, C, added = out
    assert added == 0 and len(Pn) == k
    assert np.allclose(Pn, P)                 # no station added or moved
    full = u >= 1.0 - config.MEASURED_SLICE_SHARE + config.MEASURED_SLICE_BLEND
    for i in np.flatnonzero(full & (u < 1.0)):
        want = float(_width(Pn[i, 0]))
        assert abs(Wn[i] - want) <= 0.03 * want + 1e-9, (i, Wn[i], want)
        assert abs(Dn[i] - THICK) <= 0.03 * THICK
    assert np.all(Wn[~(u >= 1.0 - config.MEASURED_SLICE_SHARE)] == 2.0)   # before the span: as the samples gave


def test_measured_sliced_flipped_is_the_same_reversed():
    P, T, X = _spine()
    e0, e1 = _card()
    S = _samples()
    k = len(P)
    W = np.full(k, 2.0)
    D = np.full(k, THICK)
    fw = logic.measured_sliced(P, T, X, W, D, np.zeros(k), S, e0, e1)
    bw = logic.measured_sliced(P[::-1], -T[::-1], X[::-1], W, D, np.zeros(k), S, e0, e1, at_start=True)
    assert np.allclose(bw[3][::-1], fw[3], atol=1e-9)
    assert np.allclose(bw[4][::-1], fw[4], atol=1e-9)


def test_measured_sliced_run_on_ends_on_the_point():
    """The last `run_on` stations (past the spine's end) never widen, the last is MEASURED_TIP_WIDTH_MIN of the last
    spine station."""
    P, T, X = _spine()
    e0, e1 = _card()
    S = _samples()
    k = len(P)
    W = np.full(k, 2.0)
    D = np.full(k, THICK)
    Wn = logic.measured_sliced(P, T, X, W, D, np.zeros(k), S, e0, e1, run_on=3)[3]
    last = k - 1 - 3
    assert np.all(np.diff(Wn[last:]) <= 1e-12)
    assert abs(Wn[-1] - config.MEASURED_TIP_WIDTH_MIN * Wn[last]) < 1e-12


def test_measured_sliced_without_edges_is_the_samples_section():
    P, T, X = _spine()
    S = _samples()
    k = len(P)
    W = np.full(k, 2.0)
    D = np.full(k, THICK)
    out = logic.measured_sliced(P, T, X, W, D, np.zeros(k), S, np.zeros((0, 3)), np.zeros((0, 3)))
    assert np.array_equal(out[3], W) and np.array_equal(out[4], D)
