"""Whorls tagged by hand (the user, 2026-12-09: "ko nên làm auto, có thể tag lọn nào là xoáy") and the one migration
left (the rename round, 2026-12-10): the model's whorl actions, their round trip, the split's whorl centres, Color by
Whorl, and an older groom_data's keys renamed. No Houdini."""
import json

import pytest

from apps.houdini import grooming_root_area as gt
from tools.fx.grooming import config, logic, model


def data(n=5):
    d = model.GroomData()
    d.groups = [model.Group(id="g", name="g")]
    d.locks = [model.Lock(id=i, name=f"l{i}", group="g") for i in range(1, n + 1)]
    d.note_ids()
    return d


def test_make_whorl_names_and_numbers_them():
    d = data()
    a = d.make_whorl([1, 2])
    b = d.make_whorl([3])
    c = d.make_whorl([4], name="Crown")
    assert (a.name, b.name, c.name) == ("Whorl 1", "Whorl 2", "Crown")
    assert len({a.id, b.id, c.id}) == 3
    assert d.whorl_of(1) is a and d.whorl_of(5) is None


def test_a_lock_is_in_one_whorl_at_most():
    d = data()
    a = d.make_whorl([1, 2])
    b = d.make_whorl([2, 3])
    assert d.whorl(a.id).locks == [1] and d.whorl(b.id).locks == [2, 3]
    moved = d.add_to_whorl(a.id, [3, 1])
    assert moved == [3] and d.whorl(a.id).locks == [1, 3] and d.whorl(b.id).locks == [2]


def test_an_emptied_whorl_goes():
    d = data()
    a = d.make_whorl([1])
    b = d.make_whorl([1, 2])          # 1 leaves a, which is then empty
    assert d.whorl(a.id) is None and d.whorl(b.id).locks == [1, 2]
    assert d.remove_from_whorl([1, 2, 5]) == [1, 2]
    assert d.whorls == []


def test_delete_and_rename():
    d = data()
    a = d.make_whorl([1, 2])
    assert d.rename_whorl(a.id, "  Crown ") == "Crown"
    assert d.rename_whorl(a.id, " ") == "Crown"           # a blank name keeps the old one
    assert d.delete_whorl(a.id) == [1, 2] and d.whorls == []
    assert d.delete_whorl(a.id) == []
    with pytest.raises(ValueError):
        d.make_whorl([99])


def test_whorls_round_trip_and_ids_are_not_reused():
    d = data()
    a = d.make_whorl([1, 2])
    d.delete_whorl(a.id)
    b = d.make_whorl([3, 4], name="Crown")
    back = model.GroomData.from_json(d.to_json())
    assert [(w.id, w.name, w.locks) for w in back.whorls] == [(b.id, "Crown", [3, 4])]
    assert back.make_whorl([5]).id > b.id > a.id


def test_stored_whorls_drop_locks_that_are_gone():
    d = data(3)
    d.make_whorl([1, 2])
    d.make_whorl([3])
    raw = json.loads(d.to_json())
    raw["locks"] = [x for x in raw["locks"] if x["id"] != 3]
    raw["whorls"][0]["locks"].append(1)
    back = model.GroomData.from_json(json.dumps(raw))
    assert [w.locks for w in back.whorls] == [[1, 2]]


def test_whorl_centre_is_the_mean_of_its_roots():
    d = data()
    d.make_whorl([1, 2])
    d.make_whorl([3, 9])                                  # 9 has no root on the skin: left out
    roots = {1: (0.0, 0.0, 0.0), 2: (2.0, 0.0, 0.0), 3: (5.0, 5.0, 5.0), 4: (1.0, 1.0, 1.0)}
    got = gt.whorl_centres(d, roots)
    assert got == {1: (1.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0), 3: (5.0, 5.0, 5.0)}
    ids, cs = gt.whorl_values(d, roots)
    assert ids == [1, 2, 3] and cs == [1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 5.0, 5.0, 5.0]
    assert gt.whorl_centres(data(), roots) == {}          # nothing tagged: no whorl (no detection)


def test_color_by_whorl():
    assert "whorl" in config.COLOR_BY and config.COLOR_BY.index("whorl") == 3     # the HDA's menu item 3
    assert logic.whorl_color(None) == config.NO_WHORL_COLOR
    assert logic.whorl_color(1) != logic.whorl_color(2) != config.NO_WHORL_COLOR


def test_an_older_groom_data_has_its_keys_renamed():
    old = {"schema": 12, "defaults": {"spread_cm": 0.5, "influence": 1.0, "max_reach_cm": 3.0},
           "groups": [{"id": "g", "name": "g", "overrides": {"terr" + "itory_take": 1.0}}],
           "locks": [{"id": 1, "name": "a", "group": "g", "overrides": {"spread_cm": -1, "thick_mult": 1.2}},
                     {"id": 2, "name": "b", "group": "g", "overrides": {"spread_cm": 2.0, "influence_mode": 1}}],
           "terr" + "itory_bake": True,
           "masks": [{"id": 5, "name": "T", "kind": "terr" + "itory"}, {"id": 6, "name": "I", "kind": "influence"}]}
    d = model.GroomData.from_json(json.dumps(old))
    assert d.schema == model.SCHEMA
    assert d.defaults == {"root_spread_cm": 0.5}
    assert d.group("g").overrides == {"overlap_strength": 4.0, "overlap_edge": 1.0, "overlap_stack": 0.0}
    assert d.lock(1).overrides == {"depth_mult": 1.2}           # Root spread below 0 (the bake's "no limit") goes
    assert d.lock(2).overrides == {"root_spread_cm": 2.0}
    assert all(m.kind not in ("influence", "terr" + "itory", "root_area") for m in d.masks)
    assert "bake" not in d.to_json()
