"""t250: a drawn lock's curve kinds (`lock_curve`): through (today's Catmull-Rom), smooth (cubic B-spline), bezier."""
import numpy as np
import pytest

from tools.fx.grooming import config, lock_curve as lc, logic

H = np.array([[0.0, 0.0, 0.0], [0.02, 0.05, 0.01], [0.06, 0.09, 0.0], [0.12, 0.11, -0.02], [0.18, 0.08, -0.03]])
UNIT = 100.0


def test_through_is_todays_curve_bit_for_bit():
    assert np.array_equal(lc.points(H), logic.curve_points(H))
    assert np.array_equal(lc.spine(H, 25), logic.drawn_spine(H, 25))
    assert np.array_equal(lc.handle_places(H), logic.drawn_handle_places(H))


def test_unknown_kind_is_refused_and_none_is_through():
    assert lc.clean_kind(None) == lc.THROUGH
    assert lc.clean_kind("") == lc.THROUGH
    with pytest.raises(ValueError):
        lc.clean_kind("nurbs")


def test_bezier_with_through_arms_is_the_same_curve():
    A = lc.through_arms(H).reshape(len(H), 6)
    assert np.abs(lc.points(H, lc.BEZIER, A) - logic.curve_points(H)).max() < 1e-12


def test_smooth_starts_on_the_root_ends_on_the_tip_and_differs():
    C = lc.points(H, lc.SMOOTH)
    assert np.allclose(C[0], H[0]) and np.allclose(C[-1], H[-1])
    assert logic.curve_gap(C, logic.curve_points(H)) > 1e-3


def test_smooth_through_goes_through_the_points_at_their_places():
    S = lc.smooth_through(H)
    assert np.abs(lc.on_curve(S, lc.SMOOTH) - H).max() < 1e-12


@pytest.mark.parametrize("K", [2, 3, 4, 7])
def test_smooth_any_count(K):
    Q = logic.at_lengths(logic.curve_points(H), np.linspace(0, logic.arc_lengths(logic.curve_points(H))[-1], K))
    C = lc.points(Q, lc.SMOOTH)
    assert np.allclose(C[0], Q[0]) and np.allclose(C[-1], Q[-1])
    assert len(lc.handle_places(Q, lc.SMOOTH)) == K


def test_convert_through_to_bezier_is_exact():
    new, arms, gap = lc.convert(H, lc.THROUGH, lc.BEZIER, unit_cm=UNIT)
    assert gap < 1e-9 and len(arms) == len(H)
    assert np.array_equal(new, H)


def test_convert_through_to_smooth_keeps_the_handles_on_the_curve():
    new, arms, gap = lc.convert(H, lc.THROUGH, lc.SMOOTH, unit_cm=UNIT)
    assert arms == [] and len(new) == len(H)
    assert np.allclose(new[0], H[0]) and np.allclose(new[-1], H[-1])
    assert gap < 0.25      # cm, on a 22 cm lock with 5 handles: measured 0.205


@pytest.mark.parametrize("a,b", [(lc.SMOOTH, lc.THROUGH), (lc.SMOOTH, lc.BEZIER), (lc.BEZIER, lc.THROUGH),
                                 (lc.BEZIER, lc.SMOOTH)])
def test_convert_round_trips_stay_close(a, b):
    start, arms0, _ = lc.convert(H, lc.THROUGH, a, unit_cm=UNIT)
    new, arms, gap = lc.convert(start, a, b, arms0, unit_cm=UNIT)
    assert gap < 0.5, (a, b, gap)
    assert np.allclose(lc.points(new, b, arms)[0], H[0])


def test_resample_keeps_the_root_and_shape():
    for kind in lc.KINDS:
        h, arms, _ = lc.convert(H, lc.THROUGH, kind, unit_cm=UNIT)
        new, a2, gap = lc.resample(h, 8, kind, arms, UNIT)
        assert len(new) == 8 and np.allclose(new[0], H[0])
        assert gap < 0.25, (kind, gap)
        if kind == lc.BEZIER:
            assert len(a2) == 8


def test_split_bezier_keeps_the_curve():
    arms = lc.through_arms(H).reshape(len(H), 6).tolist()
    new, a2, j = lc.split_bezier(H, arms, 0.4)
    assert len(new) == len(H) + 1 and 0 < j < len(new) - 1
    assert logic.curve_gap(lc.points(new, lc.BEZIER, a2), lc.points(H, lc.BEZIER, arms)) < 1e-5    # sampling only: 0.0003 cm


def test_clean_arms():
    assert lc.clean_arms(None) == []
    with pytest.raises(ValueError):
        lc.clean_arms([[0, 0, 0, 0, 0]])
    with pytest.raises(ValueError):
        lc.clean_arms([[0, 0, 0, 0, 0, float("nan")]])
    with pytest.raises(ValueError):
        lc.clean_arms([[0] * 6], K=2)


def test_mirror_and_transform_arms():
    arms = [[1, 2, 3, 4, 5, 6]]
    assert lc.mirror_arms(arms) == [[-1, 2, 3, -4, 5, 6]]
    assert lc.transform_arms(arms, lambda A: A * 2) == [[2, 4, 6, 8, 10, 12]]


def test_handle_places_rise_from_0_to_1():
    for kind in lc.KINDS:
        h, arms, _ = lc.convert(H, lc.THROUGH, kind, unit_cm=UNIT)
        p = lc.handle_places(h, kind, arms)
        assert p[0] == pytest.approx(0.0) and p[-1] == pytest.approx(1.0)
        assert np.all(np.diff(p) > 0)
