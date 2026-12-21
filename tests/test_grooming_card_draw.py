"""t250: a drawn lock made from a card of the hair mesh, and Measure from card (`tools.fx.grooming.card_draw`)."""
import math

import numpy as np
import pytest

from apps.houdini import grooming_adapter as adapter
from tools.fx.grooming import card_draw, config, logic, model

UNIT = 1.0    # cm a scene unit


def _card(n=40, length=20.0, twist_deg=0.0, w0=3.0, w1=1.0, bend=4.0):
    """A card along +z rising off a scalp at the origin, bent in x, its width axis turning by twist_deg."""
    u = np.linspace(0, 1, n)
    P = np.stack([bend * u ** 2, np.zeros(n), length * u], axis=1)
    T = np.gradient(P, axis=0)
    T /= np.linalg.norm(T, axis=1, keepdims=True)
    ang = np.radians(twist_deg) * u
    base = np.cross((0.0, 1.0, 0.0), T)        # as drawn_spine_arrays: skin normal +y x tangent
    base /= np.linalg.norm(base, axis=1, keepdims=True)
    A = base * np.cos(ang)[:, None] + np.cross(T, base) * np.sin(ang)[:, None]
    W = w0 + (w1 - w0) * u
    D = 0.3 * W
    return card_draw.CardShape(P, W, D, A)


def test_guide_follows_its_card_within_the_stroke_tolerance():
    card = _card()
    H, gap = card_draw.guide_handles(card, card.P[0], UNIT)
    assert gap <= config.STROKE_TOL_CM
    assert config.HANDLES_MIN <= len(H) <= config.HANDLES_MAX
    C = logic.curve_points(H)
    far = max(np.min(np.linalg.norm(card.P - c, axis=1)) for c in C)
    assert far < config.STROKE_TOL_CM + 0.05
    assert np.allclose(H[0], card.P[0])


def test_rooted_at_puts_the_end_nearest_the_root_first():
    card = _card()
    rev = card.reversed()
    assert np.allclose(rev.rooted_at(card.P[0]).P[0], card.P[0])
    assert np.allclose(card.rooted_at(card.P[-1]).P[0], card.P[-1])


def test_signed_turn_is_right_handed_and_ignores_the_axis_sign():
    t = np.array([0.0, 0.0, 1.0])
    a = np.array([1.0, 0.0, 0.0])
    b = np.array([math.cos(0.4), math.sin(0.4), 0.0])
    assert card_draw.signed_turn(a, b, t) == pytest.approx(0.4)
    assert card_draw.signed_turn(a, -b, t) == pytest.approx(0.4)
    assert card_draw.signed_turn(b, a, t) == pytest.approx(-0.4)


def test_unwrap_keeps_a_long_twist():
    raw = [card_draw.signed_turn((1, 0, 0), (math.cos(x), math.sin(x), 0), (0, 0, 1)) for x in np.linspace(0, 3, 7)]
    out = card_draw.unwrap_axis_turns(raw)
    assert out[-1] == pytest.approx(3.0, abs=1e-9)


def _measure(card, twist_deg=0.0):
    H, _gap = card_draw.guide_handles(card, card.P[0], UNIT)
    a = adapter.drawn_spine_arrays(H, 48, UNIT, 1.0, 1.0, 1.0, root_on_skin=card.P[0], skin_normal=(0.0, 1.0, 0.0))
    shares = logic.lock_shares([], len(H))
    return H, card_draw.measure(card, a["P"], a["tangent"], a["axis"], shares, UNIT)


def test_measure_reads_width_depth_and_twist_at_each_handle():
    card = _card(twist_deg=70.0)
    H, m = _measure(card, 70.0)
    assert m.width_cm == pytest.approx(3.0, abs=0.05)
    assert m.depth_cm == pytest.approx(0.9, abs=0.05)
    assert m.widths[0] == pytest.approx(1.0, abs=1e-6)
    assert m.widths[-1] == pytest.approx(1.0 / 3.0, abs=0.03)
    assert m.tilt[0] == pytest.approx(0.0, abs=0.02)
    assert math.degrees(m.tilt[-1]) == pytest.approx(70.0, abs=2.0)
    assert all(b >= a - 1e-6 for a, b in zip(m.tilt, m.tilt[1:]))
    assert max(m.off_cm) < config.STROKE_TOL_CM + 0.05


def test_measure_on_an_untwisted_card_leaves_no_tilt():
    _H, m = _measure(_card())
    assert max([abs(t) for t in m.tilt], default=0.0) < 0.02


def test_measure_keeps_sections_in_their_range():
    card = _card(w0=50.0, w1=0.0001)
    _H, m = _measure(card)
    lo, hi = config.SECTION_RANGE
    assert m.width_cm <= config.DRAWN_WIDTH_RANGE_CM[1]
    assert all(lo <= w <= hi for w in m.widths)


def test_nearest_card_picks_the_card_under_the_guide_and_none_far_away():
    a, b = _card(), _card()
    b = card_draw.CardShape(b.P + (5.0, 0, 0), b.W, b.D, b.A)
    H, _ = card_draw.guide_handles(a, a.P[0], UNIT)
    assert card_draw.nearest_card(H, {"a": a, "b": b}, UNIT) == "a"
    assert card_draw.nearest_card(np.asarray(H) + (0, 30.0, 0), {"a": a, "b": b}, UNIT) == ""


def test_a_lock_from_a_card_round_trips_and_an_old_lock_keeps_its_bytes():
    def groom(**kw):
        lk = model.Lock(id=3, name="hair_01", group="g", source=config.SOURCE_DRAWN,
                        curve=[(0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 2.0), (0.0, 0.0, 3.0)], **kw)
        return model.GroomData(groups=[model.Group(id="g", name="g")], locks=[lk], id_high=3)
    text = groom(card="hair_01", curve_kind="bezier", arms=[[0.0] * 6] * 4).to_json()
    back = model.GroomData.from_json(text).locks[0]
    assert back.card == "hair_01" and back.curve_kind == "bezier" and len(back.arms) == 4
    plain = groom().to_json()
    assert '"card"' not in plain and '"curve_kind"' not in plain and '"arms"' not in plain
    once = model.GroomData.from_json(plain).to_json()
    assert model.GroomData.from_json(once).to_json() == once
