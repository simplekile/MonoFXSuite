"""MONO Grooming data model: settings resolution and the JSON format."""

from __future__ import annotations

import json

import pytest

from tools.fx.grooming import config

from tools.fx.grooming.model import (
    BUILTIN_DEFAULTS, SCHEMA, GroomData, Group, Lock, Orphan,
)


def _data() -> GroomData:
    return GroomData(
        asset="char_Helen",
        defaults={"density": 160.0},
        groups=[Group(id="mai", name="Mái", overrides={"depth_mult": 0.6})],
        locks=[
            Lock(id=1, name="fringe_01", group="mai", overrides={"width_mult": 1.2}),
            Lock(id=2, name="fringe_02", group="mai"),
            Lock(id=3, name="lost_group", group="gone"),
        ],
        orphans=[Orphan(id=9, name="back_04", group="gay", overrides={"density": 90.0})],
    )


def test_resolve_follows_builtin_defaults_group_lock():
    d = _data()
    s = d.resolve(1)
    assert s["density"] == 160.0          # data defaults
    assert s["depth_mult"] == 0.6              # group
    assert s["width_mult"] == 1.2         # lock
    assert s["twist_add"] == BUILTIN_DEFAULTS["twist_add"]


def test_resolve_missing_group_falls_back_to_defaults():
    assert _data().resolve(3)["width_mult"] == BUILTIN_DEFAULTS["width_mult"]


def test_source_of_names_the_level():
    d = _data()
    assert d.source_of(1, "width_mult") == "lock"
    assert d.source_of(2, "depth_mult") == "group"
    assert d.source_of(2, "density") == "defaults"
    assert d.source_of(2, "twist_add") == "builtin"


def test_next_lock_id_skips_orphans():
    assert _data().next_lock_id() == 10


def test_json_round_trip():
    d = _data()
    back = GroomData.from_json(d.to_json())
    assert back == d
    assert json.loads(d.to_json())["schema"] == SCHEMA


def test_empty_text_gives_empty_data():
    assert GroomData.from_json("") == GroomData()
    assert GroomData.from_json(None) == GroomData()


def test_newer_schema_is_refused():
    with pytest.raises(ValueError):
        GroomData.from_json(json.dumps({"schema": SCHEMA + 1}))


def test_resolve_unknown_lock_raises():
    with pytest.raises(KeyError):
        _data().resolve(42)


def test_deleted_orphan_id_is_never_given_again():
    d = GroomData(locks=[Lock(id=1, name="a", group="g")], orphans=[Orphan(id=7, name="b", group="g")])
    d.note_ids()
    d.orphans = []                      # the panel deleted the orphan
    assert d.next_lock_id() == 8        # 7 may still be named by frozen regions or old publishes
    assert GroomData.from_json(d.to_json()).next_lock_id() == 8


def test_shown_follows_lock_and_group_eyes():
    data = GroomData(groups=[Group(id="g", name="G"), Group(id="h", name="H", visible=False)],
                     locks=[Lock(id=1, name="a", group="g"), Lock(id=2, name="b", group="g", visible=False),
                            Lock(id=3, name="c", group="h"), Lock(id=4, name="d", group="none")])
    assert [data.shown(i) for i in (1, 2, 3, 4, 99)] == [True, False, False, True, False]


def test_tree_order_moves_locks_and_groups_and_survives_json() -> None:
    from tools.fx.grooming.model import GroomData, Group, Lock

    data = GroomData(groups=[Group("a", "A"), Group("b", "B")],
                     locks=[Lock(1, "a1", "a"), Lock(2, "a2", "a"), Lock(3, "b1", "b"), Lock(4, "b2", "b")])
    data.move_locks([4, 1], "a", before=2)  # keeps their own order: 1 before 4
    assert [(lk.id, lk.group) for lk in data.locks] == [(1, "a"), (4, "a"), (2, "a"), (3, "b")]
    data.move_locks([2], "b")  # no before: the end of the group
    assert [lk.id for lk in data.locks if lk.group == "b"] == [3, 2]
    data.move_group("b", before="a")
    assert [g.id for g in data.groups] == ["b", "a"]
    again = GroomData.from_json(data.to_json())
    assert [lk.id for lk in again.locks] == [lk.id for lk in data.locks]
    assert [g.id for g in again.groups] == ["b", "a"]


# ---- v0.2a density layers ----

def test_density_layers_and_their_masks_roundtrip_order_and_ids():
    d = GroomData()
    a = d.add_mask(kind="density", density=120.0)
    b = d.add_mask("Crown", kind="density", density=300.0, opacity=0.5, scope="group", group="bang")
    p = d.add_mask(parent=a.id)
    f = d.add_mask("Bound", kind="fill", parent=a.id, mode="multiply", value=0.25)
    e = d.add_mask("Two", kind="density", scope="locks", locks=[9, 3, 9])
    assert [m.id for m in d.masks] == [-1, 0, 2, 3, 1, 4]       # each density layer followed by its mask layers
    assert (a.name, p.name, e.locks, p.parent, f.parent) == ("Density 1", "Paint 1", [3, 9], 0, 0)
    assert (b.density, b.opacity, f.mode, f.value) == (300.0, 0.5, "multiply", 0.25)
    assert [m.id for m in d.density_layers()] == [0, 1, 4] and [m.id for m in d.mask_layers(0)] == [2, 3]
    d.move_mask(e.id, 0)                                        # a density layer among the density layers
    assert [m.id for m in d.masks] == [-1, 4, 0, 2, 3, 1]
    d.move_mask(f.id, 0)                                        # a mask layer inside its mask
    assert [m.id for m in d.mask_layers(0)] == [3, 2]
    d.move_mask(p.id, 0, parent=b.id)                           # ... or into another density layer's mask
    assert [m.id for m in d.mask_layers(1)] == [2] and d.mask(2).parent == 1
    back = GroomData.from_json(d.to_json())
    assert back.masks == d.masks and back.mask_id_high == 4
    assert back.add_mask(kind="density").id == 5
    assert back.mask(1).applies(7, "bang") and not back.mask(1).applies(7, "back")
    assert back.mask(4).applies(3, "back") and not back.mask(4).applies(4, "back")
    assert d.remove_mask(b.id) == [1, 2] and d.remove_mask(b.id) == []      # a density layer goes with its mask
    assert d.remove_mask(f.id) == [3] and [m.id for m in d.masks] == [-1, 4, 0]
    with pytest.raises(KeyError):
        d.move_mask(77, 0)


def test_the_base_layer_stays_first_and_cannot_be_deleted_or_moved():
    d = GroomData()
    a = d.add_mask(kind="density")
    with pytest.raises(ValueError):
        d.remove_mask(-1)
    with pytest.raises(ValueError):
        d.move_mask(-1, 3)
    d.move_mask(a.id, 0)
    assert [m.kind for m in d.masks] == ["base", "density"]
    with pytest.raises(ValueError):
        d.add_mask(kind="paint")                    # a mask layer belongs to a density layer
    with pytest.raises(ValueError):
        d.add_mask(kind="paint", parent=-1)         # the base holds none: its mask is full
    with pytest.raises(ValueError):
        d.add_mask(kind="folder")
    # a stored list without a base, or with it out of place, is put right on reading
    raw = json.loads(d.to_json())
    raw["masks"] = [m for m in raw["masks"] if m["kind"] != "base"]
    assert [m.kind for m in GroomData.from_json(json.dumps(raw)).masks] == ["base", "density"]


def test_reassigning_a_missing_lock_carries_its_settings_and_its_layers():
    from tools.fx.grooming.model import Group, Lock, Orphan
    d = GroomData(groups=[Group("back", "back")],
                  locks=[Lock(21, "hair_back_21", "back", match="new"), Lock(3, "hair_back_03", "back")],
                  orphans=[Orphan(14, "hair_back_14", "back", {"density": 80.0})])
    own = d.add_mask("Lock B bare", kind="density", density=0.0, scope="locks", locks=[14])
    assert d.reassign_orphan(99, 21) is None and d.reassign_orphan(14, 99) is None and own.locks == [14]
    assert d.reassign_orphan(14, 21) == ["Lock B bare"]
    assert own.locks == [21] and d.lock(21).overrides == {"density": 80.0} and d.lock(21).match == "ok"
    assert d.orphans == [] and own.applies(21, "back") and not own.applies(14, "back")
    assert GroomData.from_json(d.to_json()).mask(own.id).locks == [21]


def test_a_layer_owned_by_a_missing_lock_follows_it_to_the_lock_it_is_given_to():
    d = GroomData()
    mine = d.add_mask("Lock B", kind="density", scope="locks", locks=[14, 3])
    both = d.add_mask("Two", kind="density", scope="locks", locks=[14, 21])
    other = d.add_mask("Other", kind="density", scope="locks", locks=[5])
    everyone = d.add_mask("All", kind="density")
    assert d.reassign_mask_lock(14, 21) == ["Lock B", "Two"]
    assert mine.locks == [3, 21] and both.locks == [21] and other.locks == [5] and everyone.locks == []
    assert d.reassign_mask_lock(14, 21) == []
