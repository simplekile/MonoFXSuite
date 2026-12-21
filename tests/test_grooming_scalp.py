"""v0.3 W2C (notes 33 / 36 / 37): the scalp's grid and a new scalp, the pure rules (tools/fx/grooming/scalp.py)."""

import math

import numpy as np
import pytest

from tools.fx.grooming import scalp as sc


def _sphere(n=400, r=10.0, seed=1):
    rng = np.random.default_rng(seed)
    v = rng.normal(size=(n, 3))
    v[:, 1] = np.abs(v[:, 1])
    return r * v / np.linalg.norm(v, axis=1, keepdims=True)


def _rot(deg, axis=(0.0, 1.0, 0.0)):
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    t = math.radians(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K


def test_fit_finds_move_turn_and_scale():
    P = _sphere()
    R = _rot(20, (0.3, 1, 0.1))
    Q = 1.1 * P @ R.T + np.array([1.0, -2.0, 0.5])
    s, R2, t, rms = sc.fit(P, Q)
    assert s == pytest.approx(1.1, abs=1e-9) and np.allclose(R2, R, atol=1e-9) and rms < 1e-9
    assert np.allclose(sc.apply(s, R2, t, P), Q, atol=1e-9)
    # no reflection, even for a mirrored copy
    _s, Rm, _t, _r = sc.fit(P, P * np.array([-1.0, 1.0, 1.0]))
    assert np.linalg.det(Rm) > 0


def test_uv_shared_tells_a_shared_uv_from_another_layout():
    P = _sphere(800)
    scaled = 0.9 * P + 0.3                        # same uv, the scalp scaled and moved: still shared
    assert sc.uv_shared(scaled, P, gap=0.05, unit_cm=1.0)[0]
    rng = np.random.default_rng(3)
    shuffled = P[rng.permutation(len(P))]         # another layout: uv neighbours land anywhere
    shared, p90 = sc.uv_shared(P, shuffled, gap=0.05, unit_cm=1.0)
    assert not shared and p90 > 5


def test_uv_shared_allows_a_coarser_grid_its_own_gap():
    P = _sphere(800)
    noisy = P + np.random.default_rng(4).normal(scale=0.6, size=P.shape)    # ~1 cm off: a coarse old grid
    assert not sc.uv_shared(P, noisy, gap=0.0, unit_cm=1.0)[0]
    assert sc.uv_shared(P, noisy, gap=0.5, unit_cm=1.0)[0]


def test_signature_and_compare():
    P = _sphere()
    old = sc.signature(P, 300)
    assert sc.compare(old, sc.signature(P, 300), 1.0) == {"changed": False, "topology": None, "size": None,
                                                         "moved_cm": None}
    d = sc.compare(old, sc.signature(P * 1.1, 300), 1.0)
    assert d["changed"] and d["size"] == pytest.approx(1.1) and d["topology"] is None
    d = sc.compare(old, sc.signature(P[:-10], 290), 1.0)
    assert d["topology"] == (400, 390)
    d = sc.compare(old, sc.signature(P + [0.0, 0.0, 2.0], 300), 1.0)
    assert d["moved_cm"] == pytest.approx(2.0) and d["size"] is None
    assert sc.compare(None, sc.signature(P, 1), 1.0)["changed"] is False     # a split from before the record
    back = sc.sig_from_list(sc.sig_to_list(old), old["digest"])
    assert back == old


def test_change_text_says_what_changed_and_what_to_do():
    assert sc.change_text({"changed": False}) == ""
    t = sc.change_text({"changed": True, "topology": (4120, 6880), "size": 1.1, "moved_cm": None}, "uv", 0.03)
    assert t.startswith("Scalp changed since Update regions: topology changed (4,120 -> 6,880 points), size x1.10")
    assert "carried by UV" in t and "3% of the skin far" in t and "Fit to the new scalp" in t
    assert t.endswith("Update regions once the hair mesh matches the new scalp")
    t = sc.change_text({"changed": True, "topology": (10, 12)}, "position", 0.0)
    assert "by the closest position" in t and "Fit" not in t and "far" not in t and t.endswith("then Update regions")


def test_carried_text():
    assert sc.carried_text("uv", 0.0) == "Mask layers were painted on another scalp grid: carried by UV, check them"
    t = sc.carried_text("position", 0.25)
    assert "by the closest position" in t and "25% of the skin far" in t


def test_method_of_and_level_text():
    assert sc.method_of(0) == "bilinear" and sc.method_of(1) == "catmullclark" and sc.method_of("catmullclark") == \
        "catmullclark"
    assert sc.method_of(9) == "bilinear" and sc.method_of(None) == "bilinear"
    assert sc.level_text(2, "catmullclark", 24501) == "Scalp grid: level 2, Smooth (Catmull-Clark), 24,501 points"
    assert sc.METHOD_NEW == "catmullclark" and sc.METHODS[0] == "bilinear"


def test_far_share():
    assert sc.far_share([0.1, 2.0, 3.0, 0.5], 1.0) == 0.5 and sc.far_share([], 1.0) == 0.0


def test_fit_data_moves_drawn_locks_and_scales_edits():
    gs = pytest.importorskip("apps.houdini.grooming_scalp")
    from tools.fx.grooming import model
    data = model.GroomData()
    data.groups = [model.Group(id=1, name="g")]
    curve = [[0.0, 0.0, 0.0], [0.0, 2.0, 0.0], [0.0, 4.0, 1.0], [0.0, 6.0, 2.0]]
    lk = data.add_drawn_lock("g", curve, 1.0, 0.5)
    R = _rot(30)
    t = np.array([1.0, 2.0, 3.0])
    new, got = gs.fit_data(data, 1.1, R, t)
    out = next(x for x in new.locks if x.id == lk.id)
    assert got["drawn"] == 1
    assert np.allclose(out.curve, sc.apply(1.1, R, t, np.asarray(curve)), atol=1e-9)
    assert np.allclose(out.drawn_curve, out.curve) and out.width_cm == pytest.approx(1.1)
    assert out.depth_cm == pytest.approx(0.55) and out.length == pytest.approx(lk.length * 1.1)
    assert np.allclose(data.locks[-1].curve, curve)      # the input is left as it was


def test_fit_data_turns_and_scales_a_bezier_locks_arms():
    gs = pytest.importorskip("apps.houdini.grooming_scalp")
    from tools.fx.grooming import lock_curve, model
    data = model.GroomData()
    data.groups = [model.Group(id=1, name="g")]
    curve = [[0.0, 0.0, 0.0], [0.0, 2.0, 0.0], [0.0, 4.0, 1.0], [0.0, 6.0, 2.0]]
    lk = data.add_drawn_lock("g", curve, 1.0, 0.5)
    lk.curve_kind = lock_curve.BEZIER
    lk.arms = lock_curve.through_arms(curve).reshape(len(curve), 6).tolist()
    lk.drawn_arms = [list(a) for a in lk.arms]
    R, t = _rot(30), np.array([1.0, 2.0, 3.0])
    new, _got = gs.fit_data(data, 1.1, R, t)
    out = next(x for x in new.locks if x.id == lk.id)
    before = lock_curve.points(curve, lock_curve.BEZIER, lk.arms)
    after = lock_curve.points(out.curve, lock_curve.BEZIER, out.arms)
    assert np.allclose(after, sc.apply(1.1, R, t, before), atol=1e-9)
    assert np.allclose(out.drawn_arms, out.arms)


def test_carried_places_takes_the_fit_unless_the_scalp_was_reshaped():
    P = _sphere(500)
    jitter = np.random.default_rng(5).normal(scale=0.05, size=P.shape)     # matches half a cell off (another level)
    Q = 1.1 * P + 0.5
    places, how = sc.carried_places(P, Q + jitter, cell=0.2)
    assert how == "fit" and np.allclose(places, Q, atol=0.02)
    bent = Q.copy()
    bent[:, 1] += 2.0 * np.sin(P[:, 0])                                     # reshaped by more than a cell
    places, how = sc.carried_places(P, bent, cell=0.2)
    assert how == "match" and np.allclose(places, bent)


def test_carried_places_ignores_a_few_seam_matches():
    P = _sphere(500)
    Q = P.copy()
    Q[:40] += 3.0                                                           # matched across a uv seam
    places, how = sc.carried_places(P, Q, cell=0.2)
    assert how == "fit" and np.allclose(places, P, atol=1e-9)
