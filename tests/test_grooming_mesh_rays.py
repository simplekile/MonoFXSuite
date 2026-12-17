"""The made mesh's ring stays light on a measured lock (the user, 2026-12-17: "why does the mesh have so many faces"):
the rays its many outlines asked for together were 89-126 of 128 (hair_base_06: 5,858 faces)."""
from __future__ import annotations

import inspect
import math

import numpy as np

from tools.fx.grooming import config, effects as fx, effects_net as net

K = config.SECTION_RAYS
TH = 2 * math.pi * np.arange(K) / K
CS = np.stack([np.cos(TH), np.sin(TH)], 1)


def _cards(n: int = 25):
    """A measured card's outlines along it: lens shaped, its ridge wandering from one side to the other, its edges sharp."""
    out = []
    for i in range(n):
        ridge = 0.6 * math.sin(3.0 * i / n)
        x = np.r_[np.linspace(1, -1, 33), np.linspace(-1, 1, 33)[1:-1]]
        bump = np.where(x > ridge, (1 - x) / (1 - ridge), (1 + x) / (1 + ridge)) ** 0.7
        y = np.where(np.arange(len(x)) < 33, bump, -0.6 * bump)
        out.append(np.asarray(fx.table(list(zip(x, y))), dtype=float))
    return out


def _off(X, rays):
    """(farthest a dropped point lies from the ring, the same only where it lies outside) for the ring through X[:, rays]."""
    far, outside = 0.0, 0.0
    for q, a in enumerate(rays):
        b = rays[(q + 1) % len(rays)]
        for j in range(1, (b - a) % K):
            A, B, P = X[:, a], X[:, b], X[:, (a + j) % K]
            ab = B - A
            t = np.clip(((P - A) * ab).sum(1) / (ab ** 2).sum(1), 0, 1)
            d = np.linalg.norm(P - A - t[:, None] * ab, axis=1)
            side = (P - A)[:, 0] * ab[:, 1] - (P - A)[:, 1] * ab[:, 0]        # > 0: away from the centre
            far, outside = max(far, d.max()), max(outside, np.where(side > 0, d, 0).max())
    return far, outside


def test_a_measured_locks_ring_is_capped_and_takes_the_best_rays():
    R = np.stack(_cards())
    size = np.tile([1.0, 0.15], (len(R), 1))             # a flat card: 2 cm wide, 0.3 cm thick
    rays, lean = net.section_ring(list(R), envelope=False, sizes=size)
    assert len(rays) <= config.SECTION_RING_MAX == 24 and rays == sorted(set(rays))
    X = R[:, :, None] * CS * size[:, None]
    far = _off(X, rays)[0]
    even = [_off(X, [(s + round(i * K / 24)) % K for i in range(24)])[0] for s in range(6)]
    assert far < 0.6 * min(even)                         # not an even spread
    # the card's two thin edges are still there
    assert any(min(r, K - r) <= 1 for r in rays) and any(abs(r - K // 2) <= 1 for r in rays)
    assert len(lean) == len(R) * len(rays) and 1.0 <= min(lean) and max(lean) < 1.2


def test_the_corners_lean_out_by_half_of_what_is_cut_off():
    R = np.stack([fx.key_table({"u": 0, "shape": "ellipse"})])
    rays, lean = net.section_ring(list(R))
    X = R[:, :, None] * CS
    Y = X.copy()
    Y[:, rays] *= np.asarray(lean).reshape(1, -1)[..., None]
    plain, leaned = _off(X, rays)[1], _off(Y, rays)[1]
    assert 0 < leaned < 0.7 * plain


def test_a_shape_that_needs_fewer_rays_is_left_as_it_is():
    star = fx.key_table({"u": 0, "shape": "star", "points": 5, "inner": 0.45})
    diamond = fx.key_table({"u": 0, "shape": "diamond"})
    for tabs in ([star], [diamond], [diamond, star]):
        want = sorted({int(j) for R in tabs for j in net._dp_closed(np.asarray(R)[:, None] * CS, net.SECTION_RING_TOL)})
        assert net.section_ring(tabs) == (want, [])


def test_the_network_reads_the_lean_for_the_made_mesh_only():
    src = open(inspect.getsourcefile(net).replace("effects_net.py", "build_hda.py"), encoding="utf-8").read()
    made = src[src.index("VEX_DRAWN_CARDS = "):src.index("VEX_RIG_MESH = ")]
    assert src.count("fx_sec_lean") == made.count("fx_sec_lean") == 1 and "if (len(LN) > 0) rr *= LN[j];" in made
    assert "fx_sec_lean" in net.ARRAY_ATTRIBS            # never in a lock's hair key (grooming_fx.KEY_SKIP_ATTRIBS)


def test_every_ring_of_a_lock_outgrows_its_section_by_the_same_share():
    """hair_base_20's root ring leaned out 0.44 % past its section, the narrowest ring not at all: a waist (0.0301)."""
    def longest(A, B):
        return np.linalg.norm(A[:, None] - B[None], axis=2).max()
    for size in ([1.0, 0.15], [1.0, 0.6], [1.0, 1.0]):
        R = np.stack(_cards())
        X = R[:, :, None] * CS * np.asarray(size)
        rays, lean = net.section_ring(list(R), sizes=np.tile(size, (len(R), 1)))
        assert max(lean) > 1.0
        ring = X[:, rays] * np.asarray(lean).reshape(len(R), -1)[..., None]
        share = [longest(c, c) / longest(o, o) for o, c in zip(X, ring)]
        assert max(share) - min(share) < 5e-4
