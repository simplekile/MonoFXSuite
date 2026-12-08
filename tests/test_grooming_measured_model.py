"""v0.3.x Measured (from v0.4 W1a, docs/plans/grooming_v0_4.md, block "W1a model contract"): `Lock.measured`,
schema 11 and its migration, the pure helpers in `logic`. Motion and the rig record stay in v0.4."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from tools.fx.grooming import config, effects, logic, model


def _schema10() -> dict:
    return {"schema": 10, "asset": "char_Helen", "id_high": 2,
            "groups": [{"id": "hair_bang", "name": "hair_bang"}],
            "locks": [{"id": 1, "name": "hair_bang_01", "group": "hair_bang", "root": [1, 2, 3], "length": 10.0,
                       "overrides": {"width_mult": 1.2}},
                      {"id": 2, "name": "drawn_01", "group": "hair_bang", "source": "drawn",
                       "curve": [[0, 0, 0], [0, 1, 0]], "width_cm": 2.0, "depth_cm": 0.5}]}


def _record(k: int = 5, seed: int = 0) -> model.Measured:
    rng = np.random.default_rng(seed)
    u = np.linspace(0, 1, k)
    pts = np.stack([u * 3, u * 10, u * 0.5], 1).astype(np.float32)
    return model.Measured.make(
        date="2026-12-07", piece="Geo_HairBang01", samples=4000, unit_cm=1.0, u=u.astype(np.float32),
        points=pts, tangent=np.tile([0, 1, 0], (k, 1)), axis=np.tile([1, 0, 0], (k, 1)),
        width=rng.uniform(1, 2, k).astype(np.float32), depth=rng.uniform(0.1, 0.3, k).astype(np.float32),
        twist=np.zeros(k), outline=rng.uniform(0.5, 1.4, (k, config.MEASURED_ANGLES)),
        root_gap=(0.25, 0.0), root_gap_v=((0, -0.25, 0), (0, 0, 0)))


# ---- migration: old data opens unchanged ----

def test_schema10_opens_unmeasured():
    d = model.GroomData.from_json(json.dumps(_schema10()))
    assert d.schema == model.SCHEMA == 11
    assert all(lk.measured is None and not lk.is_measured for lk in d.locks)
    assert '"measured"' not in d.to_json()          # an unmeasured lock writes no key: older data stays as it was
    assert d.lock(1).overrides == {"width_mult": 1.2}
    assert d.lock(2).drawn and d.lock(2).width_cm == 2.0


def test_migrate_only_changes_the_number():
    raw = _schema10()
    out = model.migrate(json.loads(json.dumps(raw)))
    assert out["schema"] == 11
    assert {k: v for k, v in out.items() if k != "schema"} == {k: v for k, v in raw.items() if k != "schema"}


def test_newer_schema_refused():
    raw = _schema10()
    raw["schema"] = model.SCHEMA + 1
    with pytest.raises(ValueError):
        model.GroomData.from_json(json.dumps(raw))


def test_round_trip_keeps_everything():
    d = model.GroomData.from_json(json.dumps(_schema10()))
    d.lock(1).measured = _record()
    e = model.GroomData.from_json(d.to_json())
    assert e.lock(1).measured == d.lock(1).measured
    assert e.to_json() == d.to_json()


# ---- the measured record ----

def test_measured_values_are_float32_exact():
    m = _record()
    w32 = np.asarray(m.values("width"), dtype=np.float32)
    again = model.GroomData.from_json(json.dumps({"schema": 11, "locks": [
        {"id": 1, "name": "a", "group": "g", "measured": json.loads(json.dumps(m.__dict__))}]}))
    assert np.array_equal(np.asarray(again.lock(1).measured.values("width"), np.float32), w32)
    assert len(m.rows("points")) == m.k == 5 and len(m.rows("outline")[0]) == config.MEASURED_ANGLES
    assert m.rows("root_gap_v") == [(0.0, -0.25, 0.0), (0.0, 0.0, 0.0)]


@pytest.mark.parametrize("field,value", [("k", 4), ("width", "1 2 nan 3 4"), ("u", "0 0.5 0.25 0.75 1"),
                                         ("outline", "1 2"), ("unit_cm", -1), ("k", True), ("points", 3)])
def test_measured_garbage_reads_unmeasured(field, value):
    raw = dict(_record().__dict__)
    raw[field] = value
    assert model.clean_measured(raw) is None


def test_measured_unknown_field_refused():
    raw = dict(_record().__dict__, thickness_v2="1 2 3")
    with pytest.raises(model.NewerRecord):
        model.clean_measured(raw)
    with pytest.raises(model.NewerRecord):
        model.GroomData.from_json(json.dumps({"schema": 11, "locks": [{"id": 1, "name": "a", "group": "g",
                                                                       "measured": raw}]}))


def test_drawn_lock_has_no_measured():
    raw = {"schema": 11, "locks": [{"id": 1, "name": "d", "group": "g", "source": "drawn", "curve": [[0, 0, 0], [0, 1, 0]],
                                    "measured": dict(_record().__dict__)}]}
    lk = model.GroomData.from_json(json.dumps(raw)).lock(1)
    assert lk.measured is None and not lk.is_measured


def test_measured_outline_of_an_ellipse_card():
    rng = np.random.default_rng(1)
    K = 4
    th = rng.uniform(0, 2 * math.pi, 20000)
    rr = np.sqrt(rng.uniform(0, 1, 20000))
    st = rng.integers(0, K, 20000)
    W, D = np.full(K, 2.0), np.full(K, 0.5)
    a, b = rr * np.cos(th) * 1.0, rr * np.sin(th) * 0.25
    R = logic.measured_outline(a, b, st, W, D)
    assert R.shape == (K, config.MEASURED_ANGLES)
    assert np.allclose(R, 1.0, atol=0.03)          # a filled ellipse in its own box: the unit circle


def test_measured_outline_fills_gaps():
    K = 3
    a = np.array([1.0, -1.0, 0.0])
    b = np.array([0.0, 0.0, 0.1])
    st = np.array([0, 0, 0])
    R = logic.measured_outline(a, b, st, [2.0] * K, [0.2] * K)
    assert R[0, 0] == pytest.approx(1.0) and R[0, config.MEASURED_ANGLES // 2] == pytest.approx(1.0)
    assert np.all(R[1] == R[0]) and np.all(R[2] == R[0])          # no sample: the nearest station's
    assert np.all((R >= config.MEASURED_R_MIN) & (R <= config.MEASURED_R_MAX))
    none = logic.measured_outline([], [], [], [1.0, 1.0], [1.0, 1.0])
    th = 2 * math.pi * np.arange(config.MEASURED_ANGLES) / config.MEASURED_ANGLES
    assert np.allclose(none[0], 1.0 / np.maximum(np.abs(np.cos(th)), np.abs(np.sin(th))))


def test_outline_rays_is_the_tables_model():
    R32 = np.random.default_rng(2).uniform(0.5, 1.5, config.MEASURED_ANGLES)
    R128 = logic.outline_rays(R32)
    th = 2 * math.pi * np.arange(config.SECTION_RAYS) / config.SECTION_RAYS
    assert np.allclose(R128, effects.r_at(R32, th))
    assert np.allclose(R128[::4], R32)


def test_spine_offsets_straight_spine():
    P = np.stack([np.zeros(5), np.arange(5.0), np.zeros(5)], 1)
    T = np.tile([0.0, 1.0, 0.0], (5, 1))
    X = np.tile([1.0, 0.0, 0.0], (5, 1))
    st, a, b = logic.spine_offsets(P, T, X, [[0.5, 1.2, 0.0], [-0.3, 3.9, 0.2], [0.0, 9.0, 0.0]])
    assert list(st) == [1, 4, 4]
    assert np.allclose(a, [0.5, -0.3, 0.0])
    # tangent (0, 1, 0) x axis (1, 0, 0) = (0, 0, -1)
    assert np.allclose(b, [0.0, -0.2, 0.0])
