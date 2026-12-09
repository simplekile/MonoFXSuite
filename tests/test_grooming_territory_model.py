"""Territory W1 (docs/plans/grooming_territory.md): settings Spread / Take, Territory layers with a Strength, schema 10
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
    assert model.BUILTIN_DEFAULTS["spread_cm"] == config.TERRITORY_SPREAD_CM == 0.0
    assert model.BUILTIN_DEFAULTS["territory_take"] == 0.0
    assert {"spread_cm", "territory_take"} <= set(model.SETTING_KEYS)


def test_spread_reads_negative_as_unlimited():
    assert logic.territory_spread_cm(0.0) == 0.0
    assert logic.territory_spread_cm(2.5) == 2.5
    assert logic.territory_spread_cm(-1.0) is None


def test_take_reads_from_half():
    assert not logic.territory_takes(0.0) and not logic.territory_takes(0.49)
    assert logic.territory_takes(0.5) and logic.territory_takes(1.0)


def test_territory_layer_holds_a_strength_and_a_mask():
    d = data_with_locks()
    t = d.add_mask(kind="territory", scope="locks", locks=[2], strength=2.5)
    p = d.add_mask(kind="paint", parent=t.id)
    assert t.name == "Territory 1" and t.strength == 2.5
    assert d.territory_layers() == [t]
    assert t in d.parent_layers() and d.mask_layers(t.id) == [p]
    back = model.GroomData.from_json(d.to_json())
    assert back.mask(t.id).strength == 2.5 and back.mask(t.id).kind == "territory"
    assert back.mask_layers(t.id)[0].id == p.id


def test_strength_is_kept_inside_its_range():
    d = data_with_locks()
    assert d.add_mask(kind="territory", strength=-3).strength == 0.0
    assert d.add_mask(kind="territory", strength=1e9).strength == config.TERRITORY_STRENGTH_MAX


def test_lock_strength_multiplies_the_layers_on_it():
    d = data_with_locks()
    d.add_mask(kind="territory", scope="all", strength=2.0)
    d.add_mask(kind="territory", scope="locks", locks=[1], strength=3.0)
    off = d.add_mask(kind="territory", scope="group", group="g", strength=5.0)
    off.on = False
    assert d.territory_strength(1) == 6.0
    assert d.territory_strength(2) == 2.0


def test_territory_layers_of_a_lock():
    d = data_with_locks()
    a = d.add_mask(kind="territory", scope="all")
    b = d.add_mask(kind="territory", scope="locks", locks=[3])
    assert d.territory_layers(lock_id=1) == [a]
    assert d.territory_layers(lock_id=3) == [a, b]


def schema9(locks=True, masks=()):
    raw = json.loads(data_with_locks().to_json()) if locks else json.loads(model.GroomData().to_json())
    raw["schema"] = 9
    raw["masks"] = [{"id": -1, "name": "Automatic", "kind": "base"}, *masks]
    raw.pop("territory_bake", None)
    return json.dumps(raw)


def test_schema_9_scene_with_locks_asks_for_a_bake():
    assert model.SCHEMA == 12          # 10 Territory, 11 Measured, 12 rails
    d = model.GroomData.from_json(schema9())
    assert d.territory_bake is True and d.schema == 12


def test_schema_9_scene_without_locks_needs_no_bake():
    assert model.GroomData.from_json(schema9(locks=False)).territory_bake is False


def test_new_data_needs_no_bake():
    assert model.GroomData().territory_bake is False
    assert model.GroomData.from_json(data_with_locks().to_json()).territory_bake is False


def test_influence_layers_become_territory_layers_turned_off():
    inf = {"id": 4, "name": "Influence 1", "kind": "influence", "scope": "locks", "locks": [2], "opacity": 0.5}
    paint = {"id": 5, "name": "Paint 1", "kind": "paint", "parent": 4}
    d = model.GroomData.from_json(schema9(masks=[inf, paint]))
    t = d.mask(4)
    assert t.kind == "territory" and t.on is False and t.locks == [2] and t.strength == 1.0
    assert [m.id for m in d.mask_layers(4)] == [5]
    assert d.influence_layers() == []


def test_bake_makes_one_territory_layer_per_lock_with_unlimited_spread():
    d = model.GroomData.from_json(schema9())
    made = d.bake_territory()
    assert sorted(made) == [1, 2, 3]
    for lid, paint_id in made.items():
        paint = d.mask(paint_id)
        layer = d.mask(paint.parent)
        assert paint.kind == "paint" and layer.kind == "territory" and layer.on
        assert layer.scope == "locks" and layer.locks == [lid] and layer.strength == 1.0
        assert d.resolve(lid)["spread_cm"] < 0
        assert logic.territory_spread_cm(d.resolve(lid)["spread_cm"]) is None
    assert d.territory_bake is False


def test_a_second_bake_reuses_the_layers_of_the_first():
    """t168 (107's find): the pending flag back on over baked data (set again, or a copy read before the bake and
    written after it) bakes into the same layers, never a second Territory layer for a lock."""
    d = model.GroomData.from_json(schema9())
    first = d.bake_territory()
    n = len(d.masks)
    d.territory_bake = True
    again = d.bake_territory()
    assert again == first and len(d.masks) == n and d.territory_bake is False


def test_bake_leaves_a_lock_the_old_split_does_not_hold_to_the_rule():
    """The first edit after opening an older scene is a drawn lock: the bake runs in that edit's write, after the
    lock was added. Baked, it got an empty layer and Spread no limit and grew no hair (Goat, 083's GUI check)."""
    d = model.GroomData.from_json(schema9())
    new = d.add_drawn_lock("", [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]], 1.0, 0.5, 0.5, "drawn_01")
    made = d.bake_territory({1, 2, 3})
    assert sorted(made) == [1, 2, 3]
    assert "spread_cm" not in new.overrides
    assert not any(new.id in m.locks for m in d.masks if m.kind == "territory")
    assert d.territory_bake is False


def test_bake_leaves_a_lock_own_other_settings():
    d = model.GroomData.from_json(schema9())
    d.lock(2).overrides = {"density": 80.0}
    d.bake_territory()
    assert d.lock(2).overrides == {"density": 80.0, "spread_cm": -1.0}


def test_bake_masks_match_the_paint_layers():
    """`logic.territory_bake` gives the values the adapter writes into each paint layer bake_territory made"""
    d = model.GroomData.from_json(schema9())
    made = d.bake_territory()
    masks = logic.territory_bake([[1], [1, 2], [], [3]], sorted(made))
    assert list(masks[1]) == [1.0, 1.0, 0.0, 0.0] and list(masks[2]) == [0.0, 1.0, 0.0, 0.0]


def test_a_migrated_influence_layer_is_kept_but_never_a_row(app, prefs):
    """Schema 10 turns an Influence layer into a Territory layer, turned off; the user dropped Territory layers
    (2026-12-08), so it stays in the data (a scene saved again keeps it) and shows nowhere in the panel."""
    from test_grooming_layers import LayerAdapter
    from tools.fx.grooming import controller as ctl
    from tools.fx.grooming.layers import SEL_LAYER
    from tools.fx.grooming.ui import GroomingUI

    adapter = LayerAdapter()
    data = adapter.read_data(None)
    t = data.add_mask("Was influence", kind="territory", scope="group", group="fringe", strength=2.0)
    t.on = False
    p = data.add_mask("Edge", kind="paint", parent=t.id)
    adapter.text = data.to_json()
    ui = GroomingUI()
    c = ctl.GroomController(adapter, ui)
    ctl.bind(ui, c)
    c.set_node(adapter.node)
    ui.resize(1100, 800)
    ui.show()
    app.processEvents()
    assert (SEL_LAYER, t.id) not in ui._rows and (SEL_LAYER, p.id) not in ui._rows
    kept = adapter.read_data(None)
    assert kept.mask(t.id).kind == "territory" and kept.mask(p.id).parent == t.id
    ui.close()
