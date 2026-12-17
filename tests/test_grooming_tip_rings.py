"""t245 (the user, 2026-12-17, two wireframes of a lock's tail): a card that ends on a slant. The made mesh ended in steps
or a square stub, since every ring was cut square to the spine; its last rings now turn into the card's own end edge."""
from __future__ import annotations

import inspect
import math

import numpy as np
import pytest

from tools.fx.grooming import config, effects as fx, effects_net as net, logic, model

N = 24                                                          # points a loop
STATIONS = 25


def _card(slant: float, loops: int = 21, length: float = 12.0, wave: float = 0.0, point: float = 1.0):
    """A flattened tube along z, 3 wide: every lengthwise edge runs from z = 0 to its own end, `slant` x across the card
    past `length` (the loops lean more and more towards the end), with a `wave` in the end
    edge; `point`: the share of its width left there."""
    a = 2 * math.pi * np.arange(N) / N
    x, y = 1.5 * np.cos(a), np.sin(a)
    end = length + slant * x + wave * np.cos(3 * a)
    P, F = [], []
    for i in range(loops):
        s = i / (loops - 1)
        P += list(np.column_stack([x * (1 - (1 - point) * s ** 2), (0.25 - 0.17 * s ** 4) * y, s * length + s ** 3 * (end - length)]))
    for i in range(loops - 1):
        for j in range(N):
            F.append([N * i + j, N * i + (j + 1) % N, N * (i + 1) + (j + 1) % N, N * (i + 1) + j])
    return F, np.asarray(P, float)


def _record(F, P):
    cr = logic.card_rings(F, P, first=P[:N].mean(0))
    assert cr.why == ""
    LP, LT, LA, LW, LD, LTw, LU, LR, LC = logic.loop_record(P, cr, STATIONS, faces=F)
    extra = {}
    if hasattr(logic, "tip_rings"):                             # absent before t245: the sections to the end
        extra["tip_rings"] = logic.tip_rings(P, F, cr, LP, LT, LA, LW, LD, LR, LC, P[:, 2])
    return model.Measured.make(u=LU, points=LP, tangent=LT, axis=LA, width=LW, depth=LD, twist=LTw, outline=LR,
                               centre=LC, method=config.MEASURE_LOOP, **extra)


def _rings(m):
    """The record's rings in space, one a station, as the network lays them: the sections, then the tip rings."""
    SP, T, A = (np.asarray(m.values(n)).reshape(-1, 3) for n in ("points", "tangent", "axis"))
    W, D = np.asarray(m.values("width")), np.asarray(m.values("depth"))
    R, C = np.asarray(m.values("outline")).reshape(m.k, -1), np.asarray(m.values("centre")).reshape(m.k, 2)
    th = 2 * math.pi * np.arange(R.shape[1]) / R.shape[1]
    out = []
    for i in range(m.k):
        B = np.cross(T[i], A[i])
        out.append(SP[i] + np.outer((C[i, 0] + R[i] * np.cos(th)) * W[i] / 2, A[i])
                   + np.outer((C[i, 1] + R[i] * np.sin(th)) * D[i] / 2, B))
    if getattr(m, "tip_rings", ""):
        v = np.asarray(m.values("tip_rings"))
        i0, places = int(v[1]), int(v[2])
        for k, Y in enumerate(v[4:].reshape(-1, places, 4)):
            x = Y[:, 0] * (m.k - 1)
            i = np.clip(np.floor(x).astype(int), 0, m.k - 2)
            w = (x - i)[:, None]
            c, t, a = (V[i] * (1 - w) + V[i + 1] * w for V in (SP, T, A))
            t /= np.linalg.norm(t, axis=1, keepdims=True)
            a -= t * (a * t).sum(1)[:, None]
            a /= np.linalg.norm(a, axis=1, keepdims=True)
            out[i0 + 1 + k] = c + a * Y[:, 1:2] + np.cross(t, a) * Y[:, 2:3] + t * Y[:, 3:4]
    return out


def _far(A, B):
    """The farthest a point of A lies from the closed line through B."""
    a, e = B, np.roll(B, -1, axis=0) - B
    t = np.clip(((A[:, None] - a) * e).sum(-1) / np.maximum((e * e).sum(1), 1e-30), 0, 1)
    return float(np.linalg.norm(a + t[..., None] * e - A[:, None], axis=2).min(1).max())


@pytest.mark.parametrize("slant, wave", [(0.05, 0.0), (0.8, 0.0), (1.5, 0.0), (1.2, 0.25)])
def test_the_last_ring_lies_on_a_slanted_cards_end_edge(slant, wave):
    F, P = _card(slant, wave=wave)
    last, edge = _rings(_record(F, P))[-1], P[-N:]
    assert _far(edge, last) < 0.08 and _far(last, edge) < 0.08
    assert np.linalg.norm(last - edge[np.argmax(edge[:, 2])], axis=1).min() < 0.02        # the card's own point


def test_the_rings_lean_evenly_into_the_end_edge_and_never_cross():
    R = _rings(_record(*_card(1.5)))
    lean = []
    for Q in R[len(R) // 2:]:
        q = Q - Q.mean(0)
        n = np.linalg.svd(q, full_matrices=False)[2][2]
        lean.append(math.degrees(math.acos(min(1.0, abs(n[2])))))
    assert lean[0] < 12 and lean[-1] == pytest.approx(math.degrees(math.atan(1.5)), abs=2)
    assert max(abs(b - a) for a, b in zip(lean, lean[1:])) < 12                            # no step
    # each side of the card: a ring is past the one before it all along it
    for side in (-1.4, 0.0, 1.4):
        z = [Q[np.argmin(np.abs(Q[:, 0] - side))][2] for Q in R[len(R) // 2:]]
        assert min(np.diff(z)) > 0


def test_a_card_that_narrows_to_a_point_gets_no_tip_rings_and_keeps_its_record():
    m = _record(*_card(0.0, point=0.03))
    assert m.tip_rings == "" and "tip_rings" not in model.measured_raw(m)


def test_the_record_keeps_its_tip_rings_and_refuses_broken_ones():
    m = _record(*_card(1.2))
    raw = model.measured_raw(m)
    assert model.clean_measured(raw) == m
    assert model.measured_digest(m) != model.measured_digest(model.clean_measured({**raw, "tip_rings": ""}))
    v = list(m.values("tip_rings"))
    assert model.tip_rings_ok(v, m.k) and v[0] == m.k
    assert m.k - 1 - int(v[1]) >= config.MEASURED_TIP_RINGS                                # room to lean over
    for bad in (v[:-1], [], [v[0] + 1] + v[1:], v[:1] + [m.k - 1.0] + v[2:], v[:3] + [v[2]] + v[4:]):
        assert not model.tip_rings_ok(bad, m.k)


def test_the_made_mesh_keeps_the_cards_point_and_its_rings_go_clear():
    m = _record(*_card(1.5, wave=0.25))
    th = np.asarray(m.values("outline")).reshape(m.k, -1)
    kr = config.SECTION_RAYS
    at = np.arange(kr) * th.shape[1] / kr
    keys = [(float(u), [float(np.interp(a, np.arange(th.shape[1] + 1), np.r_[r, r[:1]])) for a in at], -1.0)
            for u, r in zip(m.values("u"), th)]
    rays, lean, tips = net.tip_ring(m, keys)
    v = m.values("tip_rings")
    n = m.k - 1 - int(v[1])
    assert len(rays) <= config.SECTION_RING_MAX and rays == sorted(set(rays))
    assert round(v[3] * kr / v[2]) % kr in rays                                             # the card's point is a corner
    assert len(lean) == len(keys) * len(rays) and len(tips) == n * len(rays)
    assert tips[-len(rays):] == pytest.approx([1.0] * len(rays))                            # the end edge itself


def test_strip_crossings_counts_only_rings_that_go_through_each_other():
    a = 2 * math.pi * np.arange(12) / 12
    ring = np.column_stack([np.cos(a), 0.2 * np.sin(a), 0 * a])
    clear = np.stack([ring + [0, 0, 0.5 * i] for i in range(4)])
    assert net._strip_crossings(clear) == 0
    leant = clear.copy()
    leant[1:, :, 2] += 0.2 * ring[:, 0]                         # leaning together is fine
    assert net._strip_crossings(leant) == 0
    poked = clear.copy()
    poked[2, 3, 1] = -0.4                                       # one corner pushed out through the other sheet
    assert net._strip_crossings(poked) > 0


def test_a_locks_key_holds_its_tip_rings():
    from apps.houdini import grooming_adapter as ga
    assert {ga.ATTR_TIP_RINGS, ga.ATTR_TIP_RING_N} <= ga._KEY_SKIP_ATTRIBS                  # only with a record
    src = inspect.getsource(ga.cook_lock_keys)
    assert "lock_key([meas[row], rail_n[row], rails[row], tips[row]]" in src


def _bent(F, P, at=6.0, turn=1.1, tight=1.3, wide=5.0):
    """The card bent in its width by `turn` over `tight` round `at`, its loops turning over `wide`: they lean, so the card's
    own sides never meet, while sections square to the spine go through each other inside the bend."""
    def ease(z, span):
        t = np.clip((z - at) / span + 0.5, 0, 1)
        return turn * t * t * (3 - 2 * t)
    g = np.linspace(-1, 20, 4201)
    step = np.column_stack([np.sin(ease(g, tight)), np.cos(ease(g, tight))]) * (g[1] - g[0])
    line = np.cumsum(step, axis=0)
    z, x = P[:, 2], P[:, 0]
    c = np.column_stack([np.interp(z, g, line[:, 0]), np.interp(z, g, line[:, 1])])
    a = ease(z, wide)
    return F, np.column_stack([c[:, 0] + x * np.cos(a), P[:, 1], c[:, 1] - x * np.sin(a)])


@pytest.mark.parametrize("at, slant", [(7.0, 0.5), (7.5, 0.5), (8.0, 0.35)])
def test_a_lock_bent_tighter_than_it_is_wide_does_not_go_through_itself(at, slant):
    # the Goat's hair_neck_19 / 21: the tip rings began past the bend, and the square sections inside it crossed
    F, P = _bent(*_card(slant, loops=41), at=at)
    m = _record(F, P)
    R = np.asarray([Q[::2] for Q in _resampled(m)])
    assert m.tip_rings
    assert net._strip_crossings(R[m.k // 3:]) == 0
    assert _far(P[-N:], _rings(m)[-1]) < 0.12                                              # the end edge as before


def _resampled(m, places=48):
    out = []
    for Q in _rings(m):
        x = np.arange(places) * len(Q) / places
        i, f = x.astype(int), (x % 1)[:, None]
        out.append(Q[i] * (1 - f) + Q[(i + 1) % len(Q)] * f)
    return out


def test_section_advance_is_1_on_a_straight_lock_and_under_0_where_sections_cross():
    k = 9
    z = np.arange(k, dtype=float)
    flat = (np.ones(k) * 3, np.ones(k), np.ones((k, 16)), np.zeros((k, 2)))
    axis = np.tile([1.0, 0, 0], (k, 1))
    straight = logic.section_advance(np.column_stack([0 * z, 0 * z, z]), np.tile([0, 0, 1.0], (k, 1)), axis, *flat)
    assert straight == pytest.approx(np.ones(k - 1))
    for radius, crossed in ((3.0, False), (1.0, True)):                                    # half the width: 1.5
        a = z * 0.2
        P = radius * np.column_stack([1 - np.cos(a), 0 * a, np.sin(a)])
        T, A = np.column_stack([np.sin(a), 0 * a, np.cos(a)]), np.column_stack([np.cos(a), 0 * a, -np.sin(a)])
        adv = logic.section_advance(P, T, A, *flat)
        assert adv == pytest.approx(np.full(k - 1, 1 - 1.5 / radius), abs=0.01) and (adv.max() < 0) == crossed
