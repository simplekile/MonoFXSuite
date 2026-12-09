"""The drag preview's carry (`tools.fx.grooming.carry`, t160): points bound to a spine follow it."""
import math
import time

import numpy as np

from tools.fx.grooming import carry


def _spine(n=48, bend=0.0):
    t = np.linspace(0.0, 1.0, n)
    return np.stack([t * 10.0, bend * np.sin(t * math.pi), np.zeros(n)], axis=1)


def test_place_on_the_same_spine_gives_the_points_back():
    S = _spine(bend=2.0)
    rng = np.random.default_rng(1)
    X = S[rng.integers(5, 43, 300)] + rng.normal(0, 0.2, (300, 3))
    b = carry.bind(X, S)
    assert np.abs(carry.place(b, S, S) - X).max() < 1e-9


def test_a_moved_spine_carries_the_points_rigidly_where_it_moves_rigidly():
    S = _spine()
    X = S[10:40] + np.array([0.0, 0.3, 0.1])
    b = carry.bind(X, S)
    S2 = S + np.array([0.0, 0.0, 5.0])
    assert np.abs(carry.place(b, S2, S) - (X + [0.0, 0.0, 5.0])).max() < 1e-9
    # turned 90 deg about z through the root: offsets turn with it
    R = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    assert np.abs(carry.place(b, S @ R.T, S) - X @ R.T).max() < 1e-9


def test_width_and_depth_scale_the_offset_across():
    S = _spine()
    X = S[10:40] + np.array([0.0, 0.4, 0.2])
    b = carry.bind(X, S, spine_axis=np.tile([0.0, 1.0, 0.0], (48, 1)))
    got = carry.place(b, S, S, np.tile([0.0, 1.0, 0.0], (48, 1)), width=2.0, depth=0.5)
    assert np.abs(got[:, 1] - 0.8).max() < 1e-9          # W = y
    assert np.abs(got[:, 2] - 0.1).max() < 1e-9          # B = T x W = z


def test_a_tick_is_far_under_the_live_budget():
    S = _spine(bend=1.0)
    X = np.repeat(S, 60, axis=0) + np.random.default_rng(2).normal(0, 0.3, (48 * 60, 3))
    b = carry.bind(X, S)
    S2 = _spine(bend=3.0)
    t = time.perf_counter()
    for _ in range(10):
        carry.place(b, S2, S)
    assert (time.perf_counter() - t) / 10 < 0.01


def test_pick_strands_spreads_evenly():
    assert list(carry.pick_strands([3] * 5, 10)) == [0, 1, 2, 3, 4]
    got = carry.pick_strands([3] * 1000, 48)
    assert len(got) == 48 and got[0] == 0 and got[-1] == 999
