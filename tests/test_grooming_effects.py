"""MONO Grooming v0.3, B1: the effects stack in `groom_data` (schema 8), migration 7 -> 8, effect mask layers, drawn
section outlines and the pure rules of tools/fx/grooming/effects.py (docs/plans/grooming_v0_3.md, B1 block)."""

from __future__ import annotations

import json
import math
import random

import numpy as np
import pytest

from tools.fx.grooming import config
from tools.fx.grooming import effects as fx
from tools.fx.grooming.model import SCHEMA, GroomData, migrate

BASE_ORDER = ["section", "clump", "tilt", "length", "frizz"]

# a v0.2b (schema 7) groom: per-lock and per-group clump / length / frizz, a tilted lock, a drawn lock, a density layer
SEVEN = {
    "schema": 7, "asset": "char_Helen", "defaults": {"density": 140.0, "clump": 0.25}, "id_high": 4,
    "groups": [{"id": "bang", "name": "Bang", "overrides": {"clump": 0.3, "frizz": 0.2}},
               {"id": "back", "name": "Back", "overrides": {"length_mult": 1.2}}],
    "locks": [{"id": 1, "name": "bang_01", "group": "bang", "overrides": {"frizz": 0.1}},
              {"id": 2, "name": "back_01", "group": "back", "overrides": {"length_mult": 0.8, "clump": 0.0},
               "tilt": [0.0, 0.5, 0.0, 0.0]},
              {"id": 3, "name": "back_02", "group": "back"},
              {"id": 4, "name": "drawn_01", "group": "bang", "source": "drawn",
               "curve": [[0.0, 1.5, 0.1], [0.0, 1.45, 0.14], [0.0, 1.4, 0.16]], "width_cm": 2.0, "thick_cm": 0.6}],
    "masks": [{"id": -1, "kind": "base", "name": "Automatic"},
              {"id": 0, "kind": "density", "name": "Thin", "density": 40.0, "scope": "group", "group": "bang"},
              {"id": 1, "kind": "paint", "name": "Mask", "parent": 0}],
    "mask_id_high": 1,
}
STAR = [[math.cos(0.5 * math.pi + k * math.pi / 5) * (1.0 if k % 2 == 0 else 0.45),
         math.sin(0.5 * math.pi + k * math.pi / 5) * (1.0 if k % 2 == 0 else 0.45)] for k in range(10)]
C_SHAPE = [[1.0, 0.9], [-0.9, 0.9], [-0.9, -0.9], [1.0, -0.9], [1.0, -0.5], [-0.5, -0.5], [-0.5, 0.5], [1.0, 0.5]]


def kinds(d):
    return [e.kind for e in d.effects]


# ---------------------------------------------------------------------------------------------------------------------
# schema 8 and migration
# ---------------------------------------------------------------------------------------------------------------------

def test_a_new_groom_holds_the_base_stack_with_section_shape_at_the_bottom():
    d = GroomData()
    assert SCHEMA == 11 and kinds(d) == BASE_ORDER
    assert all(e.base for e in d.effects) and [e.id for e in d.effects] == [4, 1, 0, 2, 3]
    assert {e.kind: e.params for e in d.effects} == {
        "section": {"value": "setting:section"}, "tilt": {},
        "clump": {"levels": [{"size": 0.006, "tightness": 0.5, "profile": None}], "blend": "setting:clump",
                  "stray_amount": 0.0, "stray_rate": 0.0, "preserve_length": True, "crossover": 0.0},
        "length": {"mode": "multiply", "method": "cut", "value": "setting:length_mult", "random_min": 1.0,
                   "random_max": 1.0, "cull_below_cm": 0.0},
        "frizz": {"amplitude": 0.004, "frequency": 8.0, "random_frequency": 0.0, "tip_bias": 1.0,
                  "value": "setting:frizz"}}
    assert d.effect_id_high == 4 and d.sections == [] and d.section_id_high == -1


def test_migration_7_to_8_makes_the_base_effects_and_each_lock_resolves_the_values_it_had():
    old = GroomData.from_json(json.dumps(dict(SEVEN, schema=7)))
    raw = json.loads(json.dumps(SEVEN))
    new = migrate(raw, {"clump_size": 0.004, "frizz_amp": 0.002, "frizz_freq": 11.0})
    assert "effects" not in raw and raw["schema"] == 7                      # the input is not changed
    assert new["schema"] == 11 and [e["kind"] for e in new["effects"]] == BASE_ORDER
    d = GroomData.from_json(json.dumps(SEVEN), legacy={"clump_size": 0.004, "frizz_amp": 0.002, "frizz_freq": 11.0})
    assert d.schema == 11 and kinds(d) == BASE_ORDER
    # today's order: Clump, Lock tilt, then Length and Frizz
    assert kinds(d)[1:] == ["clump", "tilt", "length", "frizz"]
    for lk in d.locks:
        before = {
            "clump": 0.25, "length_mult": 1.0, "frizz": 0.0}
        before.update({k: v for k, v in (d.group(lk.group).overrides.items()) if k in before})
        before.update({k: v for k, v in lk.overrides.items() if k in before})
        stack = {e.kind: e.params for e in d.lock_stack(lk.id)}
        assert stack["clump"]["blend"] == before["clump"] == d.resolve(lk.id)["clump"]
        assert stack["length"]["value"] == before["length_mult"]
        assert stack["frizz"]["value"] == before["frizz"]
        assert stack["clump"]["levels"][0]["size"] == 0.004
        assert (stack["frizz"]["amplitude"], stack["frizz"]["frequency"]) == (0.002, 11.0)
        assert ("tilt" in stack) == (lk.id == 2)         # Lock tilt acts on the tilted lock only
        assert "section" not in stack                    # today's section: no strand moves
        assert d.resolve(lk.id) == old.resolve(lk.id)    # every number setting as before
    # the node's defaults when the scene's parms are not given; garbage parms are ignored
    d0 = GroomData.from_json(json.dumps(SEVEN), legacy={"clump_size": float("nan"), "frizz_amp": True, "x": 1})
    assert d0.base_effect("clump").params["levels"][0]["size"] == 0.006
    assert d0.base_effect("frizz").params["amplitude"] == 0.004


def test_a_v01_scene_goes_through_every_step_to_the_base_stack():
    old = {"schema": 1, "asset": "char_Helen", "groups": [{"id": "g", "name": "g"}],
           "locks": [{"id": 1, "name": "g_01", "group": "g", "overrides": {"clump": 0.4}}], "id_high": 1}
    d = GroomData.from_json(json.dumps(old))
    assert d.schema == 11 and kinds(d) == BASE_ORDER and d.lock_stack(1)[0].params["blend"] == 0.4


def test_schema_8_round_trips_through_json():
    d = GroomData.from_json(json.dumps(SEVEN))
    curl = d.add_effect("curl", params={"radius_cm": 0.7}, scope="group", group="bang", opacity=0.5,
                        ramp={"unit": "share", "keys": [[0.0, 0.0], [0.3, 1.0]]})
    d.add_effect_mask(curl.id, "paint")
    d.add_effect_mask(curl.id, "fill", value=0.4)
    s = d.add_section(STAR, "Spiky")
    d.lock(1).overrides["section"] = fx.clean_section({"keys": [{"u": 0, "shape": "ellipse"},
                                                                {"u": 1, "shape": f"section:{s.id}", "aspect": 0.3}]})
    text = d.to_json()
    again = GroomData.from_json(text)
    assert again == d and again.to_json() == text
    assert json.loads(text)["schema"] == 11


def test_a_newer_builds_kind_or_field_is_refused_never_dropped():
    for bad in ([{"id": 7, "kind": "braid"}], [{"id": 7, "kind": "curl", "wind": 1}],
                [{"id": 7, "kind": "curl", "params": {"radius_cm": 1, "spin": 2}}]):
        with pytest.raises(fx.NewerEffect, match="update MonoFX Suite"):
            GroomData.from_json(json.dumps({"schema": 8, "effects": bad}))
        with pytest.raises(ValueError):            # NewerEffect is a ValueError, as a newer schema's refusal
            migrate({"schema": 8, "effects": bad})
    # a view state (solo) and the plan's first sketch's `mask` are known and not stored
    d = GroomData.from_json(json.dumps({"schema": 8, "effects": [{"id": 7, "kind": "kink", "solo": True, "mask": [3]}]}))
    assert d.effect(7) is not None and "solo" not in json.loads(d.to_json())["effects"][-1]
    with pytest.raises(ValueError, match="newer than this tool"):
        GroomData.from_json(json.dumps({"schema": SCHEMA + 1}))


# ---------------------------------------------------------------------------------------------------------------------
# garbage reads back without raising
# ---------------------------------------------------------------------------------------------------------------------

GARBAGE = [None, True, False, 0, -1, 1.5, float("nan"), float("inf"), "", "x", "setting:clump", "section:9", [],
           [1, 2], [[0, 0]], {}, {"a": 1}, {"unit": "cm", "keys": [[0, 0], [1, 1]]}, 10 ** 40, -1e300]


def _garbage_effect(rng):
    kind = rng.choice(list(config.EFFECT_KINDS) + [None, 3, ["curl"]])
    e = {"kind": kind}
    for f in fx.EFFECT_FIELDS:
        if f not in ("kind", "params") and rng.random() < 0.7:
            e[f] = rng.choice(GARBAGE + [7, 1, 0.5])
    if isinstance(kind, str) and rng.random() < 0.8:
        e["params"] = {k: rng.choice(GARBAGE) for k in fx.PARAM_KEYS[kind] if rng.random() < 0.7}
    return e


def test_garbage_effects_sections_and_settings_read_back_without_raising():
    rng = random.Random(8)
    for _ in range(400):
        raw = {"schema": 8,
               "effects": rng.choice([None, 5, "x", {}, [rng.choice(GARBAGE)]] +
                                     [[_garbage_effect(rng) for _ in range(rng.randint(0, 9))]] * 4),
               "effect_id_high": rng.choice(GARBAGE), "section_id_high": rng.choice(GARBAGE),
               "sections": rng.choice([None, "x", [rng.choice(GARBAGE)],
                                       [{"id": rng.choice(GARBAGE), "points": rng.choice([STAR, C_SHAPE, GARBAGE[9]])}]]),
               "defaults": {"section": rng.choice(GARBAGE + [{"keys": [rng.choice(GARBAGE)]}]),
                            "clump": rng.choice(GARBAGE)},
               "locks": [{"id": 1, "name": "a", "group": "", "overrides": {"section": rng.choice(GARBAGE)}}],
               "masks": [{"id": 5, "kind": "effect_paint", "parent": rng.choice(GARBAGE)}]}
        d = GroomData.from_json(json.dumps(raw, allow_nan=True))
        # always a usable stack: one of each base kind, Section shape at the bottom, ids unique
        assert kinds(d)[0] == "section" and sorted(e.kind for e in d.effects if e.base) == sorted(BASE_ORDER)
        assert len({e.id for e in d.effects}) == len(d.effects)
        assert all(m.parent in {e.id for e in d.effects} for m in d.masks if m.kind in config.EFFECT_MASK_KINDS)
        for e in d.effects:
            for x in (e.opacity, e.amount, e.variation):
                assert 0.0 <= x <= 1.0
        d.lock_stack(1)
        d.resolve_section(1)
        again = GroomData.from_json(d.to_json())       # what was cleaned is stable
        assert again == d


def test_section_settings_are_a_typed_exception_of_the_overrides():
    d = GroomData.from_json(json.dumps({"schema": 8, "locks": [
        {"id": 1, "name": "a", "group": "", "overrides": {"section": "star", "clump": 0.1}},
        {"id": 2, "name": "b", "group": "", "overrides": {"section": 3, "frizz": "x", "density": float("inf")}}]},
        allow_nan=True))
    assert d.lock(1).overrides == {"clump": 0.1, "section": {"keys": [
        {"u": 0.0, "shape": "star", "points": 5, "inner": 0.45}], "override_mesh": False}}
    assert d.lock(2).overrides == {}
    assert "section" not in d.resolve(1) and d.resolve(1)["clump"] == 0.1   # resolve gives the numbers only
    assert d.source_of(1, "section") == "lock" and d.source_of(2, "section") == "builtin"


# ---------------------------------------------------------------------------------------------------------------------
# editing the stack
# ---------------------------------------------------------------------------------------------------------------------

def test_add_remove_move_and_set_keep_the_rules_of_the_stack():
    d = GroomData()
    a = d.add_effect("curl")
    b = d.add_effect("kink", index=0)                 # never under Section shape
    assert kinds(d) == ["section", "kink"] + BASE_ORDER[1:] + ["curl"] and (a.id, b.id) == (5, 6)
    assert a.name == "Curl" and d.add_effect("curl").name == "Curl 2"
    d.remove_effect(a.id)
    c = d.add_effect("bend")
    assert c.id == 8                                   # ids are never reused
    with pytest.raises(ValueError):
        d.add_effect("section")
    with pytest.raises(ValueError):
        d.add_effect("tilt")
    with pytest.raises(ValueError):
        d.remove_effect(d.base_effect("clump").id)
    with pytest.raises(ValueError):
        d.move_effect(d.base_effect("section").id, 3)
    with pytest.raises(KeyError):
        d.remove_effect(99)
    d.move_effect(c.id, 0)
    assert kinds(d)[:2] == ["section", "bend"]
    d.move_effect(d.base_effect("tilt").id, 99)        # effects move past the Lock tilt row
    assert kinds(d)[-1] == "tilt"
    # Lock tilt stays on and carries no influence; a base effect keeps its links
    t = d.set_effect(d.base_effect("tilt").id, on=False, opacity=0.2, scope="locks", locks=[1])
    assert (t.on, t.opacity, t.scope, t.locks) == (True, 1.0, "all", [])
    cl = d.set_effect(d.base_effect("clump").id, params={"blend": 0.9, "stray_amount": 0.3}, on=False)
    assert cl.params["blend"] == "setting:clump" and cl.params["stray_amount"] == 0.3 and not cl.on
    k = d.set_effect(b.id, params={"amplitude_cm": -2, "frequency_x": 1.5}, amount=3, seed=-4, scope="group",
                     group="bang")
    assert (k.params["amplitude_cm"], k.params["frequency_x"], k.amount, k.seed, k.group) == (0.0, 1.5, 1.0, 0, "bang")
    with pytest.raises(ValueError):
        d.set_effect(b.id, kind="curl")
    with pytest.raises(ValueError):
        d.add_effect("curl", wind=1)


def test_effect_masks_reuse_the_mask_layer_model_and_stay_out_of_density():
    d = GroomData()
    dens = d.add_mask(kind="density", density=60.0)
    dmask = d.add_mask(kind="paint", parent=dens.id)
    e = d.add_effect("kink")
    p = d.add_effect_mask(e.id, "paint", mode="multiply", opacity=0.5)
    f = d.add_effect_mask(e.id, "fill", value=0.3)
    assert (p.kind, f.kind, p.parent, p.mode, p.opacity, f.value) == ("effect_paint", "effect_fill", e.id,
                                                                      "multiply", 0.5, 0.3)
    assert p.id > dmask.id and f.id == p.id + 1 and d.mask_id_high == f.id     # one id space with density's
    assert d.mask_layers(dens.id) == [dmask] and d.density_layers() == [dens]  # the density code never sees them
    assert d.effect_masks(e.id) == [p, f] and d.has_layers()
    d.move_effect_mask(f.id, 0)
    assert d.effect_masks(e.id) == [f, p]
    other = d.add_effect("curl")
    d.move_effect_mask(p.id, 0, effect_id=other.id)
    assert d.effect_masks(other.id) == [p] and d.effect_masks(e.id) == [f]
    with pytest.raises(ValueError):
        d.add_effect_mask(d.base_effect("tilt").id)
    with pytest.raises(ValueError):
        d.move_effect_mask(dmask.id, 0)
    assert d.remove_effect(e.id) == [f.id] and d.mask(f.id) is None
    sec = d.add_effect_mask(d.base_effect("section").id)           # a painted layer narrows the Section effect too
    again = GroomData.from_json(d.to_json())
    assert again == d and again.effect_masks(d.base_effect("section").id)[0].id == sec.id
    # a mask layer whose effect is gone is dropped on reading
    raw = json.loads(d.to_json())
    raw["effects"] = [x for x in raw["effects"] if x["id"] != other.id]
    assert GroomData.from_json(json.dumps(raw)).mask(p.id) is None


def test_a_missing_lock_hands_its_effects_on_and_a_deleted_drawn_lock_leaves_them():
    d = GroomData.from_json(json.dumps(SEVEN))
    e = d.add_effect("bend", scope="locks", locks=[3, 4])
    from tools.fx.grooming.model import Orphan
    d.orphans.append(Orphan.from_lock(d.lock(3)))
    d.locks = [lk for lk in d.locks if lk.id != 3]
    new = d.lock(1)
    assert d.reassign_orphan(3, new.id) is not None and d.effect(e.id).locks == [1, 4]
    assert d.remove_drawn_lock(4) and d.effect(e.id).locks == [1]


# ---------------------------------------------------------------------------------------------------------------------
# a lock's stack and its key
# ---------------------------------------------------------------------------------------------------------------------

def test_lock_stack_follows_on_opacity_amount_scope_solo_tilt_and_section():
    d = GroomData.from_json(json.dumps(SEVEN))
    k = d.add_effect("kink", scope="group", group="back")
    ids = lambda lid, solo=(): [e.id for e in d.lock_stack(lid, solo)]   # noqa: E731
    base = [d.base_effect(x).id for x in ("clump", "length", "frizz")]
    assert ids(1) == base and ids(3) == base + [k.id] and ids(2) == [1, 0, 2, 3, k.id]
    for change in ({"on": False}, {"opacity": 0.0}, {"amount": 0.0}, {"scope": "locks", "locks": [2]}):
        d.set_effect(k.id, **change)
        assert k.id not in ids(3)
        d.set_effect(k.id, on=True, opacity=1.0, amount=1.0, scope="group", group="back", locks=[])
    assert ids(3, solo={k.id}) == [k.id] and ids(2, solo={k.id}) == [0, k.id]     # tilt is the lock's edit
    sec = d.base_effect("section").id
    d.defaults["section"] = fx.clean_section("star")
    assert sec in ids(4) and sec not in ids(3)        # a drawn lock takes the shape; a mesh lock keeps its card
    d.groups[1].overrides["section"] = fx.clean_section({"keys": ["box"], "override_mesh": True})
    assert sec in ids(3) and d.lock_stack(3)[0].params["value"]["keys"][0]["shape"] == "box"
    d.lock(3).overrides["section"] = fx.section_auto()
    assert sec not in ids(3) and d.source_of(3, "section") == "lock"
    assert d.effects_on(1) == [4, 1, 0, 2, 3] and k.id in d.effects_on(3)


def test_the_key_part_changes_with_what_shapes_the_hair_only():
    d = GroomData.from_json(json.dumps(SEVEN))
    k = d.add_effect("kink", scope="group", group="back")
    m = d.add_effect_mask(k.id)

    def key(lid, layer="abc"):
        return fx.lock_key(fx.reaching(d.lock_stack(lid), {m.id: layer, k.id: layer}))

    k3, k1 = key(3), key(1)
    d.set_effect(k.id, name="Renamed")
    assert key(3) == k3                                # the name is not in the key
    d.set_effect(k.id, params={"frequency_x": 0.7})
    assert key(3) != k3 and key(1) == k1               # lock 1 is out of its scope
    k3 = key(3)
    assert key(3, layer="") != k3                      # a layer 0 over the lock's region: the kink does not reach it
    assert fx.lock_key(fx.reaching([e for e in d.lock_stack(3) if e.id == k.id], {k.id: ""})) == ""
    assert key(3, layer="other") != k3                 # a stroke under the lock recooks it
    with pytest.raises(KeyError):
        fx.reaching(d.lock_stack(3), {})               # a masked effect's layer must be looked at
    # moving an effect past others that do not reach the lock does not change its key (S3 rule 4)
    b = d.add_effect("bend", scope="locks", locks=[1], index=1)
    assert key(3) == k3
    d.move_effect(b.id, 99)
    assert key(3) == k3
    # the lock's own setting reaches its key through the base effect's link
    d.lock(3).overrides["frizz"] = 0.4
    assert key(3) != k3
    # a stack reaching nothing keeps today's key: no part
    assert fx.lock_key([]) == ""


# ---------------------------------------------------------------------------------------------------------------------
# ramps and influence
# ---------------------------------------------------------------------------------------------------------------------

def test_ramps_are_cleaned_and_read_as_s3s_vex():
    r = fx.clean_ramp({"keys": [[1.0, 1.0], [0.0, 0.0], [0.25, 1.0]]})
    assert r == {"unit": "share", "keys": [[0.0, 0.0], [0.25, 1.0], [1.0, 1.0]]}
    assert [fx.ramp_at(r, u) for u in (-1, 0, 0.125, 0.25, 0.6, 2)] == [0.0, 0.0, 0.5, 1.0, 1.0, 1.0]
    cm = fx.clean_ramp({"unit": "cm", "keys": [[0, 0], [1.5, 1]]})
    assert fx.ramp_at(cm, 0.1, 30.0) == 1.0 and fx.ramp_at(cm, 0.025, 30.0) == pytest.approx(0.5)
    for bad in (None, [], {"keys": [[0, 1]]}, {"keys": [[0, 1], [1, "x"]]}, {"unit": "m", "keys": [[0, 0], [1, 1]]},
                {"keys": [[0, 0]] * 33}, {"keys": [[0, float("nan")], [1, 1]]}):
        assert fx.clean_ramp(bad) is None
    assert fx.ramp_at(None, 0.3) == 1.0
    assert fx.influence(0.5, True, 0.5, 0.5) == 0.125 and fx.influence(1, False) == 0.0
    assert fx.influence(1, True, picked=False) == 0.0 and fx.influence(2.0, True, 2.0) == 1.0


# ---------------------------------------------------------------------------------------------------------------------
# Curl, Kink and Clump levels (S2, Q16 B)
# ---------------------------------------------------------------------------------------------------------------------

def test_curl_takes_16_points_a_turn_where_a_strand_has_fewer_and_reports_the_cap():
    assert fx.curl_segments(24.0, 0.25, 32) == (96, False)          # ceil(24 x 0.25 x 16)
    assert fx.curl_segments(24.0, 0.05, 32) == (32, False)          # it has enough: kept
    assert fx.curl_segments(90.0, 0.5, 120) == (399, True)          # 720 asked: at most 400 points, said
    assert fx.curl_segments(90.0, 0.5, 500) == (500, True)          # its own 500: kept, still under the rule
    assert fx.curl_segments(30.0, 0.5, 500) == (500, False)         # more than the rule asks: kept
    assert fx.curl_segments(10.0, 0.0, 32) == (32, False) and fx.curl_segments(float("inf"), 1.0, 32) == (32, False)
    # the cost bar: points after / before over strands, and the turn density the targets are stated at (Q16 B)
    lengths, segs = [24.0, 40.0, 12.0], [32, 54, 32]
    r = fx.curl_points_ratio(lengths, segs, 0.25)
    assert r == pytest.approx((97 + 161 + 49) / (33 + 55 + 33))
    assert fx.curl_points_ratio([], [], 0.25) == 1.0
    assert not fx.curl_over_target(0.16) and fx.curl_over_target(0.161)
    curl = fx.default_params("curl")
    assert fx.curl_turns_max(curl) == 0.16
    curl["turns_ramp"] = fx.clean_ramp({"keys": [[0, 0.2], [1, 0.5]]})
    assert fx.curl_turns_max(curl) == pytest.approx(0.08)


def test_kink_frequency_is_limited_to_the_strands_points_and_judged_from_4_points_a_period():
    assert fx.kink_frequency(0.9, 0.74) == pytest.approx(0.5, abs=0.01)     # the plan's "~0.5 per cm"
    assert fx.kink_frequency(0.3, 0.74) == 0.3 and fx.kink_frequency(0.9, 0.74, limit=False) == 0.9
    assert fx.kink_frequency(0.9, 0.0) == 0.9 and fx.kink_frequency(-1, 0.74) == 0.0
    assert fx.kink_frequency_judged(0.3, 0.74) and not fx.kink_frequency_judged(0.6, 0.74)
    assert fx.kink_noise_scale(0.25) == pytest.approx(0.545)


def test_a_clump_level_under_4_strand_spacings_warns():
    assert fx.clump_level_warns(0.15, 150.0) and not fx.clump_level_warns(0.6, 150.0)
    assert not fx.clump_level_warns(0.15, 0.0)


# ---------------------------------------------------------------------------------------------------------------------
# section shapes (S4, Q11, Q13 D)
# ---------------------------------------------------------------------------------------------------------------------

def test_shape_keys_and_specs_are_cleaned():
    assert fx.clean_key({"u": 2, "shape": "star", "points": 40, "inner": 0.0, "aspect": 100}) == {
        "u": 1.0, "shape": "star", "points": 12, "inner": 0.05, "aspect": 10.0}
    assert fx.clean_key({"shape": "box"}) == {"u": 0.0, "shape": "box", "roundness": 0.2}
    assert fx.clean_key({"shape": "section:007"})["shape"] == "section:7"
    for bad in ({"shape": "blob"}, {"shape": "section:x"}, {"shape": "section:-1"}, 3, None):
        assert fx.clean_key(bad) is None
    spec = fx.clean_section({"keys": [{"u": 1, "shape": "box"}, {"u": 0, "shape": "ellipse"}], "override_mesh": 1})
    assert [k["shape"] for k in spec["keys"]] == ["ellipse", "box"] and spec["override_mesh"] is False
    assert fx.clean_section({"keys": []}) is None and fx.clean_section({"keys": ["star"] * 17}) is None
    assert fx.section_is_auto(fx.section_auto()) and not fx.section_is_auto(spec)


def test_drawn_outlines_must_be_star_shaped_inside_the_unit_box():
    assert fx.outline_problem(STAR) == ""
    assert "star-shaped" in fx.outline_problem(C_SHAPE)                   # Q11: the editor refuses it
    assert "8 to 64" in fx.outline_problem(STAR[:6])
    assert "unit box" in fx.outline_problem([[2 * x, 2 * y] for x, y in STAR])
    assert "through its centre" in fx.outline_problem([[0.0, 0.0]] + STAR[1:])
    assert fx.outline_problem("x") and fx.outline_problem([[1, float("nan")]] * 9)
    d = GroomData()
    with pytest.raises(ValueError, match="star-shaped"):
        d.add_section(C_SHAPE)
    s = d.add_section(STAR)
    assert (s.id, s.name) == (0, "Shape 1")
    d.defaults["section"] = fx.clean_section(f"section:{s.id}")
    with pytest.raises(ValueError, match="All locks"):
        d.remove_section(s.id)
    del d.defaults["section"]
    d.remove_section(s.id)
    assert d.add_section(STAR).id == 1                                   # outline ids are never reused


def test_a_key_naming_a_lost_outline_reads_as_todays_section():
    d = GroomData.from_json(json.dumps(SEVEN))
    d.lock(4).overrides["section"] = fx.clean_section("section:3")
    assert d.resolve_section(4) == fx.section_auto()
    raw = json.loads(d.to_json())
    raw["sections"] = [{"id": 3, "name": "S", "points": STAR}]
    assert GroomData.from_json(json.dumps(raw)).resolve_section(4)["keys"][0]["shape"] == "section:3"
    raw["sections"] = [{"id": 3, "name": "S", "points": C_SHAPE}]           # garbage outline: dropped
    assert GroomData.from_json(json.dumps(raw)).resolve_section(4) == fx.section_auto()


def test_polar_tables_of_the_presets():
    circle = fx.key_table({"shape": "ellipse"})
    assert len(circle) == config.SECTION_RAYS and np.allclose(circle, 1.0, atol=1e-3)
    box = fx.key_table({"shape": "box", "roundness": 0.0})
    assert np.allclose(box, fx.box_table(), atol=1e-9) and fx.key_table({"shape": "auto"}).tolist() == box.tolist()
    star = fx.key_table({"shape": "star", "points": 5, "inner": 0.45})
    assert star.max() == pytest.approx(1.0, abs=1e-3) and star.min() == pytest.approx(0.45, abs=0.02)
    assert fx.area(circle) == pytest.approx(math.pi, rel=1e-3) and fx.area(box) == pytest.approx(4.0, rel=1e-2)
    with pytest.raises(ValueError, match="star-shaped"):
        fx.table(np.array(C_SHAPE))
    with pytest.raises(KeyError):
        fx.key_table({"shape": "section:3"}, {})
    keys = fx.section_tables({"keys": [{"u": 0.0, "shape": "ellipse"}, {"u": 1.0, "shape": "box", "aspect": 0.3}]})
    R, asp = fx.table_at(keys, 0.5)
    rounded = fx.key_table({"shape": "box", "roundness": 0.2})
    assert np.allclose(R, 0.5 * circle + 0.5 * rounded) and asp == 0.3          # one side None takes the other
    assert fx.table_at(keys, -1)[1] is None and fx.table_at(keys, 2)[1] == 0.3


def test_the_area_map_keeps_the_hair_even_in_every_shape():
    rng = np.random.default_rng(4)
    n = 40000
    s, t = rng.uniform(-1, 1, n), rng.uniform(-1, 1, n)
    rho, th = fx.polar_rank(s, t)
    assert np.all(rho <= 1.0) and np.histogram(rho ** 2, 10, (0, 1))[0].std() / (n / 10) < 0.02   # even in the disc
    for spec in ({"shape": "star"}, {"shape": "diamond"}, {"shape": "box"}, {"shape": "ellipse"}):
        R = fx.key_table(fx.clean_key(spec))
        x, y = fx.area_map(rho, th, R)
        r, a = np.hypot(x, y), np.arctan2(y, x)
        assert np.all(r <= fx.r_at(R, a) + 1e-9)                      # inside the shape
        # each of 16 wedges holds its share of the shape's area (S4: within 1.7 % on a grid)
        edges = np.linspace(-math.pi, math.pi, 17)
        counts = np.histogram(a, edges)[0] / n
        fine = np.linspace(-math.pi, math.pi, 16 * 400 + 1)
        r2 = fx.r_at(R, fine[:-1] + 0.5 * (fine[1] - fine[0])) ** 2
        shares = r2.reshape(16, 400).sum(1) / r2.sum()
        assert np.abs(counts - shares).max() < 0.004, spec
        # and the radius by the square root of the area share: half the points inside 1 / sqrt(2) of the edge
        rel = r / fx.r_at(R, a)
        assert np.mean(rel < 1 / math.sqrt(2)) == pytest.approx(0.5, abs=0.01)


def test_the_outer_envelope_contains_both_and_is_todays_box_for_every_preset():
    box = fx.box_table()
    for spec in ({"shape": "ellipse"}, {"shape": "diamond"}, {"shape": "star"}, {"shape": "box"}):
        R = fx.key_table(fx.clean_key(spec))
        env = fx.outer_envelope(R)
        assert np.all(env >= R) and np.all(env >= box) and np.allclose(env, box)   # S4: every preset lies inside
    tall = fx.outer_envelope(fx.key_table({"shape": "ellipse"}), sy=2.0)            # an aspect over the lock's
    assert tall.max() == pytest.approx(2.0, abs=1e-2) and np.all(tall >= box)
    assert fx.area(tall) > fx.area(box)
    with pytest.raises(ValueError):
        fx.outer_envelope(box, fx.box_table(64))
