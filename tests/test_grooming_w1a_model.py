"""v0.4 W1a: the model contract (docs/plans/grooming_v0_4.md, block "W1a model contract"): `Lock.motion`, the rig
record, schema 18 (on main's 17) and its migration, the pure helpers in `logic`. `Lock.measured` is main's own
(v0.3.x port, tests/test_grooming_measured_model.py)."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from tools.fx.grooming import config, effects, logic, model


def _schema17() -> dict:
    """A schema 17 file as main wrote it before the v0.4 port: no `motion`, no `rig`, no `rig_pending`."""
    raw = json.loads(model.GroomData().to_json())
    raw.update({"schema": 17, "asset": "char_Helen", "id_high": 2,
                "groups": [{"id": "hair_bang", "name": "hair_bang"}],
                "locks": [{"id": 1, "name": "hair_bang_01", "group": "hair_bang", "root": [1, 2, 3], "length": 10.0,
                           "overrides": {"width_mult": 1.2}},
                          {"id": 2, "name": "drawn_01", "group": "hair_bang", "source": "drawn",
                           "curve": [[0, 0, 0], [0, 1, 0]], "width_cm": 2.0, "depth_cm": 0.5}]})
    for key in ("rig", "rig_pending"):
        raw.pop(key, None)
    return raw


# ---- migration 17 -> 18: only the number moves ----

def test_schema17_opens_with_the_empty_defaults():
    d = model.GroomData.from_json(json.dumps(_schema17()))
    assert d.schema == model.SCHEMA == 21
    assert all(lk.motion == config.MOTION_RIG_MESH for lk in d.locks)
    assert d.rig is None and d.rig_pending == []
    assert d.lock(1).overrides == {"width_mult": 1.2}
    assert d.lock(2).drawn and d.lock(2).width_cm == 2.0


def test_migrate_17_only_changes_the_number():
    raw = _schema17()
    out = model.migrate(json.loads(json.dumps(raw)))
    assert out["schema"] == 21
    moved = ("schema", "effects")           # schema 20: the base Clump becomes an effect (test_grooming_empty_stack)
    assert {k: v for k, v in out.items() if k not in moved} == {k: v for k, v in raw.items() if k not in moved}


def test_unset_v04_fields_are_not_written():
    """A groom with no motion set, no rig record and no pending rename writes what schema 17 wrote, but the number."""
    raw = _schema17()
    d = model.GroomData.from_json(json.dumps(raw))
    out = json.loads(d.to_json())
    assert "rig" not in out and "rig_pending" not in out
    assert all("motion" not in lk for lk in out["locks"])
    again = json.loads(model.GroomData.from_json(json.dumps(dict(raw, schema=18))).to_json())
    assert out == again


def test_newer_schema_refused():
    raw = _schema17()
    raw["schema"] = model.SCHEMA + 1
    with pytest.raises(ValueError):
        model.GroomData.from_json(json.dumps(raw))


def test_round_trip_keeps_everything():
    d = model.GroomData.from_json(json.dumps(_schema17()))
    d.lock(1).motion = config.MOTION_HOUDINI_SIM
    d.rig = model.RigRecord(version="v003", slot_high=1, locks=[
        model.RigLock(lock_id=1, slot=0, side="l", name="hair_bang_01", group="hair_bang", joints=4,
                      first_version="v001", renames=[["hair_bang_01", "hair_bang_01", "v001"]])])
    d.rig_pending = [model.RigPending(1, "hair_fringe_01", "l")]
    e = model.GroomData.from_json(d.to_json())
    assert e.lock(1).motion == config.MOTION_HOUDINI_SIM
    assert e.rig == d.rig and e.rig_pending == d.rig_pending
    assert e.to_json() == d.to_json()


def test_motion_unknown_refused():
    with pytest.raises(model.NewerRecord):
        model.GroomData.from_json(json.dumps(dict(_schema17(), locks=[{"id": 1, "name": "a", "group": "g",
                                                                       "motion": "cloth"}])))


def test_rig_numbers_are_checked():
    good = {"version": "v001", "slot_high": 0, "unit_cm": 1.0,
            "locks": [{"lock_id": 1, "slot": 0, "side": "x", "name": "hair_a", "group": "hair_g", "joints": 5}]}
    with pytest.raises(ValueError):
        model.clean_rig(dict(good, unit_cm="1"))
    with pytest.raises(ValueError):
        model.clean_rig(dict(good, root=[0, float("nan"), 0]))
    with pytest.raises(ValueError):
        model.clean_rig(dict(good, locks=[dict(good["locks"][0], first_bone_cm="x")]))


# ---- the rig record ----

def test_rig_record_refuses_unknown_and_bad():
    good = {"version": "v001", "slot_high": 0, "locks": [{"lock_id": 1, "slot": 0, "side": "x", "name": "hair_a",
                                                           "group": "hair_g", "joints": 5}]}
    r = model.clean_rig(good)
    assert r.locks[0].rings == config.RIG_RINGS and r.locks[0].sides == config.RIG_SIDES and not r.locks[0].gone
    with pytest.raises(model.NewerRecord):
        model.clean_rig(dict(good, ik=True))
    with pytest.raises(model.NewerRecord):
        model.clean_rig(dict(good, locks=[dict(good["locks"][0], stretch=1)]))
    with pytest.raises(ValueError):
        model.clean_rig(dict(good, locks=[dict(good["locks"][0], side="left")]))
    with pytest.raises(ValueError):
        model.clean_rig(dict(good, locks=[dict(good["locks"][0], joints=5.5)]))
    with pytest.raises(ValueError):
        model.clean_rig(dict(good, locks=[{k: v for k, v in good["locks"][0].items() if k != "name"}]))


def test_slots_never_reused():
    r = model.RigRecord(slot_high=4, locks=[model.RigLock(lock_id=1, slot=2, side="l", name="hair_a", group="hair_g",
                                                          joints=4)])
    assert r.take_slot() == 5 and r.take_slot() == 6
    r.locks.clear()
    assert r.next_slot() == 7


def test_rig_lock_bones():
    b = model.RigLock(lock_id=5, slot=0, side="l", name="hair_bang_05", group="hair_bang", joints=3).bones()
    assert b["deform"] == ["hair_bang_05_01.l", "hair_bang_05_02.l", "hair_bang_05_03.l"]
    assert b["control"][0] == "c_hair_bang_05_01.l" and b["end"] == "hair_bang_05_end.l"


# ---- pure helpers ----

def test_names():
    assert logic.bone_base("hair_bang_05") == "hair_bang_05"
    assert logic.bone_base("bang 05.L") == "hair_bang_05_L"
    assert logic.bone_base("") == "hair_lock"
    assert logic.group_bone("hair_bang") == "c_hair_bang_grp.x"
    assert logic.group_bone("back") == "c_hair_back_grp.x"
    with pytest.raises(ValueError):
        logic.bone_names("hair_a", 4, "left")


def test_joint_count_and_side():
    assert logic.joint_count(0) == config.RIG_JOINTS_MIN
    assert logic.joint_count(40) == 6
    assert logic.joint_count(200) == config.RIG_JOINTS_MAX
    assert logic.lock_side(2.9, 0.0) == "x" and logic.lock_side(-3.0, 0.0) == "x"     # P8: a 6 cm band
    assert logic.lock_side(3.1, 0.0) == "l" and logic.lock_side(-3.1, 0.0) == "r"
    assert logic.lock_side(0.031, 0.0, unit_cm=100.0) == "l"      # a metre scene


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
