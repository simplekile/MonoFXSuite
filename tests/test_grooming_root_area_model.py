"""Root area W1 (docs/plans/grooming_territory.md): settings Spread / Take, Root area layers with a Strength, schema 10
(old scenes keep their split by a bake of each lock's owners), no Houdini."""
import json

import pytest

from test_grooming_controller import app, prefs  # noqa: F401  (pytest fixtures)

from tools.fx.grooming import config, logic, model


def data_with_locks(n=3):
    d = model.GroomData()
    d.groups = [model.Group(id="g", name="g")]
    d.locks = [model.Lock(id=i, name=f"l{i}", group="g") for i in range(1, n + 1)]
    d.note_ids()
    return d


def test_spread_default_is_one_value_in_config():
    assert model.BUILTIN_DEFAULTS["root_spread_cm"] == config.ROOT_AREA_SPREAD_CM == 0.0
    d = model.BUILTIN_DEFAULTS
    assert (d["overlap_strength"], d["overlap_edge"], d["overlap_stack"]) == config.OVERLAP_PRESETS["add"]
    assert {"root_spread_cm", "overlap_strength", "overlap_edge", "overlap_stack"} <= set(model.SETTING_KEYS)


def test_overlap_values_clamp_to_their_ranges():
    assert logic.overlap_values({}) == (1.0, 0.0, 1.0)
    assert logic.overlap_values({"overlap_strength": 9.0, "overlap_edge": -1.0, "overlap_stack": 2.0}) == (
        config.OVERLAP_STRENGTH_MAX, 0.0, 1.0)


def schema9(locks=True, masks=()):
    raw = json.loads(data_with_locks().to_json()) if locks else json.loads(model.GroomData().to_json())
    raw["schema"] = 9
    raw["masks"] = [{"id": -1, "name": "Automatic", "kind": "base"}, *masks]
    raw.pop("root_area_bake", None)
    return json.dumps(raw)

