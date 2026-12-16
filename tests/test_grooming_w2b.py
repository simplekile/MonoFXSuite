"""MONO Grooming v0.3 W2B part 1 (plan `docs/plans/grooming_v0_3.md` "W2 phase B part 1"): Thickness -> Depth in the
stored data (schema 9, migration 8 -> 9), a drawn lock's Width / Depth ramp root to tip, a copied lock record with
the old key names, and grooming-check's hair inside / filling its mesh (the pure parts)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from apps.houdini import grooming_adapter as ga
from tools.fx.grooming import config, logic, model
from tools.fx.grooming.model import SCHEMA, GroomData, migrate

SCRIPT = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "grooming-check" / "scripts" / "qc_metrics.py"
CURVE = [(0.0, 1.5, 0.1), (0.0, 1.45, 0.14), (0.0, 1.4, 0.16)]


def _eight():
    """A schema 8 file as the lead wrote it: the old names everywhere they lived."""
    return {"schema": 8, "asset": "t",
            "defaults": {"thick_mult": 1.2, "thick_min": 0.25, "density": 140.0},
            "groups": [{"id": "bang", "name": "bang", "overrides": {"thick_mult": 0.9}}],
            "locks": [{"id": 1, "name": "bang_01", "group": "bang", "overrides": {"thick_min": 0.4},
                       "widths": [1.0, 1.3, 1.0], "thicks": [1.0, 0.7, 1.0]},
                      {"id": 2, "name": "drawn_01", "group": "bang", "source": "drawn", "curve": [list(p) for p in CURVE],
                       "width_cm": 2.0, "thick_cm": 0.6, "taper": 0.3}],
            "orphans": [{"id": 3, "name": "gone", "group": "bang", "overrides": {"thick_mult": 1.1},
                         "thicks": [1.0, 1.5]}]}


def test_schema_9_migrates_every_thickness_name_to_depth():
    assert SCHEMA == 20
    raw = _eight()
    new = migrate(json.loads(json.dumps(raw)))
    assert new["schema"] == 20
    text = json.dumps(new)
    assert "thick_mult" not in text and "thick_min" not in text and "thick_cm" not in text and '"thicks"' not in text
    assert new["defaults"]["depth_mult"] == 1.2 and new["defaults"]["depth_min"] == 0.25
    assert new["groups"][0]["overrides"] == {"depth_mult": 0.9}
    assert new["locks"][0]["overrides"] == {"depth_min": 0.4} and new["locks"][0]["depths"] == [1.0, 0.7, 1.0]
    assert new["locks"][1]["depth_cm"] == 0.6
    assert new["orphans"][0]["overrides"] == {"depth_mult": 1.1} and new["orphans"][0]["depths"] == [1.0, 1.5]
    assert raw["schema"] == 8 and "thick_mult" in raw["defaults"]        # the input is not changed


def test_a_schema_8_file_loads_with_the_same_values_under_the_new_names():
    d = GroomData.from_json(json.dumps(_eight()))
    assert d.schema == 20
    assert d.resolve(1)["depth_min"] == 0.4 and d.resolve(1)["depth_mult"] == 0.9
    assert d.lock(1).depths == [1.0, 0.7, 1.0] and d.lock(1).sectioned
    g = d.lock(2)
    assert g.drawn and g.depth_cm == 0.6 and g.width_ramp == [] and g.depth_ramp == []
    assert d.orphans[0].depths == [1.0, 1.5]
    assert "thick" not in d.to_json()


def test_clean_ramp_takes_keys_and_refuses_garbage():
    assert logic.clean_ramp(None) == [] and logic.clean_ramp([]) == []
    assert logic.clean_ramp([[1, 0.2], [0, 1]]) == [[0.0, 1.0], [1.0, 0.2]]            # sorted by u
    for bad in ([[0, 1]], [[0, 1], [1, float("nan")]], [[0, 1], [1.5, 1]], [[0, 1], [1, 3.0]], [[0, True], [1, 1]],
                "ramp", {"a": 1}, [[0, 1, 2], [1, 1]], [[0, 1]] * (config.RAMP_KEYS_MAX + 1)):
        with pytest.raises(ValueError):
            logic.clean_ramp(bad)


def test_drawn_profile_without_a_ramp_is_the_tip_taper_and_a_ramp_replaces_it():
    u = np.linspace(0, 1, 49)
    w0, d0 = logic.drawn_profile(u, 2.0, 0.6, 0.3)
    w1, d1 = logic.drawn_profile(u, 2.0, 0.6, 0.3, None, [])
    assert np.array_equal(w0, w1) and np.array_equal(d0, d1)            # no ramp: byte-equal to before W2B
    prof = 1 - 0.7 * u ** 2
    assert np.allclose(w0, 2.0 * prof) and np.allclose(d0, 0.6 * prof)
    ramp = [[0.0, 1.0], [0.5, 1.5], [1.0, 0.1]]
    w, d = logic.drawn_profile(u, 2.0, 0.6, 0.3, width_ramp=ramp)
    assert np.allclose(d, d0)                                          # the depth keeps its taper
    assert np.isclose(w[0], 2.0) and np.isclose(w[24], 3.0) and np.isclose(w[-1], 0.2)
    # the taper as keys gives the taper back within the keys' linear steps
    tk = logic.taper_keys(0.3)
    assert len(tk) == config.RAMP_TAPER_KEYS and tk[0] == [0.0, 1.0] and np.isclose(tk[-1][1], 0.3)
    wt, _ = logic.drawn_profile(u, 2.0, 0.6, 0.3, width_ramp=tk)
    assert np.abs(wt - w0).max() < 0.02


def test_ramps_round_trip_and_a_bad_stored_ramp_reads_as_none():
    d = GroomData()
    g = d.add_drawn_lock("g", CURVE, 2.0, 0.6, 0.3)
    g.width_ramp = [[0.0, 1.0], [1.0, 0.5]]
    again = GroomData.from_json(d.to_json())
    assert again.lock(g.id).width_ramp == [[0.0, 1.0], [1.0, 0.5]] and again.lock(g.id).depth_ramp == []
    raw = json.loads(d.to_json())
    raw["locks"][0]["depth_ramp"] = [[0, 9.0], [1, 1]]
    assert GroomData.from_json(json.dumps(raw)).lock(g.id).depth_ramp == []


def test_drawn_spine_arrays_follow_the_ramps():
    a = ga.drawn_spine_arrays(CURVE, 49, 100.0, 2.0, 0.6, 0.3)
    b = ga.drawn_spine_arrays(CURVE, 49, 100.0, 2.0, 0.6, 0.3, width_ramp=[[0, 1], [1, 1]],
                              depth_ramp=[[0, 0.5], [1, 0.5]])
    assert np.allclose(b["width"], 0.02) and np.allclose(b["thick"], 0.003)
    assert np.isclose(a["width"][-1], 0.02 * 0.3)


def test_a_copied_record_reads_the_old_names():
    assert ga._rec_get({"depth_cm": 0.5, "thick_cm": 0.9}, "depth_cm", "thick_cm") == 0.5
    assert ga._rec_get({"thick_cm": 0.9}, "depth_cm", "thick_cm") == 0.9
    assert ga._rec_get({}, "depth_cm", "thick_cm", 0.1) == 0.1


@pytest.fixture(scope="module")
def qc():
    spec = importlib.util.spec_from_file_location("qc_metrics_w2b", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _square(n=4000, half=1.0, seed=1):
    rng = np.random.default_rng(seed)
    return rng.uniform(-half, half, n), rng.uniform(-0.25 * half, 0.25 * half, n)


def test_hull_and_in_hull(qc):
    H = qc.hull2d([[0, 0], [1, 0], [1, 1], [0, 1], [0.5, 0.5]])
    assert len(H) == 4
    assert list(qc.in_hull(H, [0.5, 1.5, 1.01], [0.5, 0.5, 0.5])) == [True, False, False]
    assert list(qc.in_hull(H, [1.01], [0.5], grow=0.02)) == [True]


def test_ring_fill_reads_one_for_an_even_fill_and_catches_hair_too_narrow_or_outside(qc):
    mx, my = _square()
    hx, hy = _square(seed=2)
    r = qc.ring_fill(hx, hy, mx, my, 0.0)
    assert abs(r["fill_w"] - 1) < 0.05 and abs(r["fill_d"] - 1) < 0.05 and r["inside"] > 0.99
    r = qc.ring_fill(hx * 0.5, hy, mx, my, 0.0)                     # bunched to half the width
    assert abs(r["fill_w"] - 0.5) < 0.05 and r["inside"] > 0.99
    r = qc.ring_fill(hx + 1.0, hy, mx, my, 0.0)                     # half of it beside the mesh
    assert abs(r["inside"] - 0.5) < 0.05


def test_lock_fill_on_a_straight_ribbon(qc):
    # spine along z, 48 points, 10 cm; the mesh a 2 x 0.5 cm ribbon around it; 400 strands spread evenly in it
    unit = 100.0
    z = np.linspace(0, 0.1, 48)
    P = np.stack([np.zeros(48), np.zeros(48), z], 1)
    A = np.tile([1.0, 0.0, 0.0], (48, 1))
    W, TH = np.full(48, 0.02), np.full(48, 0.005)
    rng = np.random.default_rng(4)
    mesh = np.stack([rng.uniform(-0.01, 0.01, 60000), rng.uniform(-0.0025, 0.0025, 60000), rng.uniform(0, 0.1, 60000)], 1)
    xs, ys = rng.uniform(-0.01, 0.01, 400), rng.uniform(-0.0025, 0.0025, 400)
    hp = np.concatenate([np.stack([np.full(33, x), np.full(33, y), np.linspace(0, 0.1, 33)], 1) for x, y in zip(xs, ys)])
    counts = np.full(400, 33)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    r = qc.lock_fill(hp, starts, counts, P, A, W, TH, mesh, unit)
    assert r is not None and r["rings"] >= 20
    assert r["inside"] > 0.98 and abs(r["fill_w"] - 1) < 0.08 and abs(r["fill_d"] - 1) < 0.08
    assert r["reach_w"] > 0.95                   # t202: the outer strands reach the ribbon's edges
    r2 = qc.lock_fill(hp * np.array([0.5, 1, 1]), starts, counts, P, A, W, TH, mesh, unit)
    assert abs(r2["fill_w"] - 0.5) < 0.06
    assert abs(r2["reach_w"] - 0.5) < 0.04


def test_edge_reach_sees_what_fill_does_not(qc):
    # t202: hair spread evenly but stopping 15 % short of each edge, densest in the middle as clumped hair is: fill_w
    # (p5-p95 over an even fill) still reads ~0.8-0.9, the edge reach reads the gap
    unit = 100.0
    z = np.linspace(0, 0.1, 48)
    P = np.stack([np.zeros(48), np.zeros(48), z], 1)
    A = np.tile([1.0, 0.0, 0.0], (48, 1))
    W, TH = np.full(48, 0.02), np.full(48, 0.005)
    rng = np.random.default_rng(5)
    mesh = np.stack([rng.uniform(-0.01, 0.01, 60000), rng.uniform(-0.0025, 0.0025, 60000), rng.uniform(0, 0.1, 60000)], 1)
    xs, ys = rng.uniform(-0.0085, 0.0085, 400), rng.uniform(-0.0025, 0.0025, 400)
    hp = np.concatenate([np.stack([np.full(33, x), np.full(33, y), np.linspace(0, 0.1, 33)], 1) for x, y in zip(xs, ys)])
    counts = np.full(400, 33)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    r = qc.lock_fill(hp, starts, counts, P, A, W, TH, mesh, unit)
    assert r["fill_w"] > qc.LIMITS["lock_fill_w_low"]["min"]
    assert r["reach_w"] < qc.LIMITS["lock_edge_reach_low"]["min"]


def test_the_fill_limits_are_in_the_table(qc):
    for k in ("lock_inside_worst", "lock_fill_w_low", "lock_fill_d_low", "lock_edge_reach_low"):
        assert qc.LIMITS[k]["min"] is not None and qc.LIMITS[k]["why"]
    for k in ("lock_fill_w_high", "lock_fill_d_high"):
        assert qc.LIMITS[k]["max"] is not None and qc.LIMITS[k]["why"]
