"""Schema 20, the empty stack (the user, 2026-12-16): a new groom has no effect; an effect lies on All locks, a group or
locks; the one lower down replaces the one of its kind above it there, or runs on top of it; schema 19's base Clump,
Length and Frizz with their per-lock numbers become such effects and every lock keeps what ran on it."""

from __future__ import annotations

import copy
import json
import random

import pytest

from tools.fx.grooming import config, effects as fx, effects_net, model

ALL = ("all",)


def _data(**kw) -> model.GroomData:
    groups = [model.Group(id="bang", name="hair_bang"), model.Group(id="back", name="hair_back")]
    locks = [model.Lock(id=i, name=f"l{i}", group="bang" if i < 4 else "back", root=(0, 0, 0), length=0.2)
             for i in range(1, 7)]
    return model.GroomData(groups=groups, locks=locks, id_high=6, **kw)


def _runs(d, lock_id) -> list[int]:
    return [e.id for e in d.lock_stack(lock_id)]


def test_a_new_groom_has_no_effect():
    d = _data()
    assert d.added_effects() == [] and all(d.lock_stack(lk.id) == [] for lk in d.locks)
    assert not {"clump", "length_mult", "frizz"} & set(model.BUILTIN_DEFAULTS)
    assert [e.kind for e in d.effects] == ["section", "tilt"]


def test_the_lower_one_replaces_the_one_above_until_it_is_off_or_gone():
    d = _data()
    top, = d.put_effect("clump", ALL, params={"blend": 0.2})
    grp, = d.put_effect("clump", ("group", "bang"), params={"blend": 0.6})
    own, = d.put_effect("clump", ("locks", (1,)), params={"blend": 0.0})
    other, = d.put_effect("frizz", ("group", "bang"))
    assert _runs(d, 1) == [own.id, other.id] and _runs(d, 2) == [grp.id, other.id] and _runs(d, 5) == [top.id]
    assert d.replaced_on(1) == {top.id: own.id, grp.id: own.id} and d.replaced_on(5) == {}
    d.set_effect(own.id, on=False)
    assert _runs(d, 1) == [grp.id, other.id]           # off does not count
    d.remove_effect(own.id), d.remove_effect(grp.id)
    assert _runs(d, 1) == [top.id, other.id]           # the one above is back
    d.set_effect(top.id, on_top=True)
    assert _runs(d, 5) == [top.id]


def test_on_top_runs_both_and_replaces_nothing():
    d = _data()
    top, = d.put_effect("length", ALL)
    low, = d.put_effect("length", ("group", "bang"))
    assert _runs(d, 1) == [low.id]
    d.set_effect(low.id, on_top=True)
    assert _runs(d, 1) == [top.id, low.id] and d.replaced_on(1) == {}


def test_a_replacing_effect_starts_with_the_numbers_masks_and_place_of_the_one_it_replaces():
    d = _data()
    top, = d.put_effect("frizz", ALL, opacity=0.5, seed=9, params={"value": 0.3, "amplitude": 0.01})
    paint = d.add_effect_mask(top.id, "paint")
    d.put_effect("curl", ALL)
    before = d.lock_stack(1)
    new, = d.put_effect("frizz", ("group", "bang"))
    after = d.lock_stack(1)
    assert [e.digest() for e in after] == [e.digest() for e in before] and not new.on_top
    twin, = d.effect_masks(new.id)
    assert twin.src == paint.id and twin.id != paint.id
    back = model.GroomData.from_json(d.to_json())
    assert back.effect_masks(new.id)[0].src == paint.id and back.effects == d.effects


def test_two_above_or_one_on_the_row_put_the_new_one_on_top():
    d = _data()
    a, = d.put_effect("clump", ALL)
    assert d.plan_effect("clump", ("group", "bang"))[0]["above"] == a.id
    b, = d.put_effect("clump", ALL)                    # a second one on the same row
    assert b.on_top and _runs(d, 1) == [a.id, b.id]
    plan, = d.plan_effect("clump", ("group", "bang"))
    assert plan["on_top"] and plan["above"] is None
    d.set_effect(b.id, on=False)
    assert d.plan_effect("clump", ("group", "bang"))[0]["above"] == a.id


def test_several_picked_locks_are_decided_each_by_itself():
    d = _data()
    a, = d.put_effect("clump", ALL)
    g, = d.put_effect("clump", ("group", "back"))
    plans = d.plan_effect("clump", ("locks", (1, 2, 5)))
    assert [(p["owner"], p["above"]) for p in plans] == [(("locks", (1, 2)), a.id), (("locks", (5,)), g.id)]
    made = d.put_effect("clump", ("locks", (1, 2, 5)))
    assert [e.locks for e in made] == [[1, 2], [5]]


def test_move_and_copy_between_rows():
    d = _data()
    a, = d.put_effect("length", ALL, params={"value": 0.8})
    m = d.add_effect_mask(a.id, "fill")
    c, = d.copy_effect(a.id, ("group", "bang"))
    assert not c.on_top and c.params == a.params and d.effects.index(c) == d.effects.index(d.effect(a.id)) + 1
    assert _runs(d, 1) == [c.id] and _runs(d, 5) == [a.id]
    moved = d.rehome_effect(a.id, ("locks", (6,)))
    assert [e.id for e in moved] == [a.id] and _runs(d, 5) == [] and _runs(d, 6) == [a.id]
    assert d.effect_masks(a.id) == [m]
    d.rehome_effect(c.id, ALL)
    assert d.effect(c.id).scope == "all" and _runs(d, 6) == [a.id] and _runs(d, 5) == [c.id]


def test_stepping_inside_a_row_skips_the_effects_of_other_rows():
    d = _data()
    a, = d.put_effect("clump", ALL)
    g, = d.put_effect("bend", ("group", "bang"))
    b, = d.put_effect("frizz", ALL)
    assert [e.id for e in d.effects_of(ALL)] == [a.id, b.id]
    assert d.step_effect(a.id, ALL, 1) and [e.id for e in d.added_effects()] == [g.id, b.id, a.id]
    assert not d.step_effect(a.id, ALL, 5)
    assert d.step_effect(a.id, ALL, 0) and [e.id for e in d.added_effects()] == [g.id, a.id, b.id]
    assert d.effects[0].kind == "section"


def test_lock_tilt_turns_the_strands_after_a_clump():
    """The order t97 measured (tilt after Clump, before Length and Frizz), now that the artist does not see Lock tilt."""
    kinds = lambda d: [e.kind for e in d.effects]   # noqa: E731
    d = _data()
    d.put_effect("clump", ALL)
    d.put_effect("length", ALL)
    d.put_effect("frizz", ALL)
    assert kinds(d) == ["section", "clump", "tilt", "length", "frizz"]
    d = _data()                                           # the Clump last, over a Curl: it acts last, the turn after it
    d.put_effect("curl", ALL)
    clump, = d.put_effect("clump", ("locks", (1,)))
    assert kinds(d) == ["section", "curl", "clump", "tilt"]
    d.step_effect(clump.id, ("locks", (1,)), 0)
    assert kinds(d) == ["section", "curl", "clump", "tilt"]    # alone on its row: no place to step to
    # a tilted lock the Clump does not reach, with a Curl the turn would pass: its hair stays, so does the turn
    d = _data()
    d.lock(5).tilt = [0.0, 0.5, 0.0, 0.0]
    d.put_effect("curl", ALL)
    d.put_effect("clump", ("locks", (1,)))
    assert kinds(d) == ["section", "tilt", "curl", "clump"]


def test_a_row_that_goes_takes_its_effects_with_it():
    d = _data()
    g, = d.put_effect("clump", ("group", "bang"))
    d.add_effect_mask(g.id)
    d.delete_group("bang")
    assert d.effect(g.id) is None and not d.effect_masks(g.id)
    drawn = d.add_drawn_lock("back", [(0, 0, 0), (0, 1, 0)], 1.0, 0.5)
    own, = d.put_effect("clump", ("locks", (drawn.id,)))
    both, = d.put_effect("frizz", ("locks", (drawn.id, 5)))
    d.remove_drawn_lock(drawn.id)
    assert d.effect(own.id) is None and d.effect(both.id).locks == [5]
    d.put_effect("bend", ("locks", (5,)))
    d.locks = [lk for lk in d.locks if lk.id != 5]
    assert {e.kind for e in d.lost_effects()} == {"frizz", "bend"}


# ---- schema 19 -> 20 ------------------------------------------------------------------------------------------------

OLD = {"clump": ("clump", 0.2, "blend"), "length": ("length_mult", 1.0, "value"), "frizz": ("frizz", 0.0, "value")}


def _old_resolve(raw, lock, key, builtin):
    g = next((g for g in raw["groups"] if g["id"] == lock["group"]), {"overrides": {}})
    return lock["overrides"].get(key, g["overrides"].get(key, raw["defaults"].get(key, builtin)))


def _old_runs(raw, lock):
    """What schema 19 ran on a lock (written apart from the migration): (kind, params, rest, mask rows)."""
    out = []
    for e in raw["effects"]:
        scope = e.get("scope", "all")
        if e["kind"] in ("section", "tilt") or not e.get("on", True) or e.get("opacity", 1.0) <= 0:
            continue
        if scope == "group" and e["group"] != lock["group"] or scope == "locks" and lock["id"] not in e["locks"]:
            continue
        params = fx.clean_params(e["kind"], e.get("params"))
        if e.get("base"):
            key, builtin, name = OLD[e["kind"]]
            params[name] = _old_resolve(raw, lock, key, builtin)
        masks = [(m["kind"], m["value"], m["id"] if m["kind"] == "effect_paint" else None) for m in raw["masks"] if m.get("parent") == e["id"]]
        out.append((e["kind"], params, e.get("opacity", 1.0), e.get("seed", 0), bool(e.get("base")), masks))
    return out


def _new_runs(d, lock_id):
    out = []
    for e in d.lock_stack(lock_id):
        masks = [(m.kind, m.value, (m.src if m.src is not None else m.id) if m.kind == "effect_paint" else None) for m in d.effect_masks(e.id)]
        out.append((e.kind, e.params, e.opacity, e.seed, masks, e.classic))
    return out


def _random_19(rng) -> dict:
    def over():
        o = {"density": 100.0}
        for k, vals in (("clump", (0.0, 0.2, 0.7)), ("length_mult", (0.8, 1.0, 1.3)), ("frizz", (0.0, 0.4))):
            if rng.random() < 0.4:
                o[k] = rng.choice(vals)
        return o
    groups = [{"id": g, "name": g, "overrides": over()} for g in ("a", "b", "c")]
    locks = [{"id": i, "name": f"l{i}", "group": rng.choice("abc"), "overrides": over()} for i in range(1, 10)]
    effects = [{"id": config.EFFECT_BASE_IDS["section"], "kind": "section", "base": True},
               {"id": 0, "kind": "tilt", "base": True}]
    for kind, i in (("clump", 1), ("length", 2), ("frizz", 3)):
        e = {"id": i, "kind": kind, "base": True, "params": {OLD[kind][2]: "setting:" + OLD[kind][0]},
             "opacity": rng.choice((1.0, 0.5)), "seed": rng.randrange(5), "on": rng.random() < 0.9}
        e.update(rng.choice(({}, {}, {"scope": "group", "group": "a"}, {"scope": "locks", "locks": [2, 3, 7]})))
        effects.insert(rng.randrange(1, len(effects) + 1), e)
    masks = [{"id": -1, "kind": "base", "name": "Automatic"}]
    for n in range(rng.randrange(4)):
        kind = rng.choice(("clump", "length", "frizz", "curl"))
        e = {"id": 5 + n, "kind": kind, "base": False, "params": {"value": 0.6}, "scope": rng.choice(("all", "group")),
             "group": "b"}
        if kind in ("clump", "curl"):
            e["params"] = {}
        effects.insert(rng.randrange(1, len(effects) + 1), e)
    for n in range(rng.randrange(5)):
        masks.append({"id": n, "kind": rng.choice(("effect_paint", "effect_fill")), "name": f"m{n}", "value": 0.5,
                      "parent": rng.choice((1, 2, 3, 5))})
    masks = [m for m in masks if "parent" not in m or m["parent"] in {e["id"] for e in effects}]
    return {"schema": 19, "defaults": over(), "groups": groups, "locks": locks, "orphans": [], "effects": effects,
            "masks": masks, "effect_id_high": 8, "mask_id_high": 4}


def _acts(kind, params) -> bool:
    return effects_net.acts(fx.LockEffect(0, kind, params, 1, 1, 0.5, 0, None, None, False))


@pytest.mark.parametrize("seed", range(120))
def test_every_lock_keeps_what_ran_on_it(seed):
    raw = _random_19(random.Random(seed))
    kept = copy.deepcopy(raw)
    d = model.GroomData.from_json(json.dumps(raw))
    assert raw == kept
    for lock in raw["locks"]:
        old = [r for r in _old_runs(raw, lock) if _acts(r[0], r[1])]
        new = [r for r in _new_runs(d, lock["id"]) if _acts(r[0], r[1])]
        assert [(r[0], r[1], r[2], r[3], r[5]) for r in old] == [(r[0], r[1], r[2], r[3], r[4]) for r in new]
        assert [r[4] for r in old if r[0] == "length"] == [r[5] for r in new if r[0] == "length"]
    for level in [d.defaults] + [g.overrides for g in d.groups] + [lk.overrides for lk in d.locks]:
        assert not {"clump", "length_mult", "frizz"} & set(level)
    ids = [e.id for e in d.effects]
    assert len(ids) == len(set(ids)) and d.effect_id_high >= max(ids)
    assert len({m.id for m in d.masks}) == len(d.masks) and d.mask_id_high >= max(m.id for m in d.masks)
    again = model.GroomData.from_json(d.to_json())
    assert again.effects == d.effects and again.masks == d.masks


def test_helen_shape_one_effect_a_number_and_nothing_for_what_does_nothing():
    raw = {"schema": 19, "defaults": {}, "groups": [{"id": "g", "name": "g"}], "effects": [], "masks": [],
           "locks": [{"id": i, "name": str(i), "group": "g", "overrides": {"clump": 1.0} if i in (3, 4) else {}}
                     for i in range(1, 6)],
           "orphans": [{"id": 9, "name": "gone", "group": "g", "overrides": {"clump": 1.0}}]}
    d = model.GroomData.from_json(json.dumps(raw))
    assert [(e.kind, e.owner(), e.params["blend"], e.on_top) for e in d.added_effects()] == [
        ("clump", ("all",), 0.2, False), ("clump", ("locks", (3, 4, 9)), 1.0, False)]
    assert [e.kind for e in d.effects] == ["section", "clump", "clump", "tilt"]


def test_an_effect_added_over_a_base_one_still_runs_with_it():
    raw = {"schema": 18, "defaults": {}, "groups": [], "locks": [{"id": 1, "name": "a", "group": ""}], "masks": [],
           "effects": [{"id": 1, "kind": "clump", "base": True}, {"id": 7, "kind": "clump", "params": {"blend": 1.0}}]}
    d = model.GroomData.from_json(json.dumps(raw))
    assert [e.params["blend"] for e in d.lock_stack(1)] == [0.2, 1.0] and d.effect(7).on_top


def test_a_newer_field_is_still_refused():
    raw = {"schema": 20, "effects": [{"id": 7, "kind": "clump", "wind": 1}]}
    with pytest.raises(fx.NewerEffect):
        model.GroomData.from_json(json.dumps(raw))


def test_a_duplicated_lock_takes_the_effects_lying_on_it():
    d = _data()
    a, = d.put_effect("clump", ("locks", (1, 2)))
    paint = d.add_effect_mask(a.id, "paint")
    new = d.add_drawn_lock("bang", [(0, 0, 0), (0, 1, 0)], 1.0, 0.5)
    copy_, = d.copy_lock_effects(1, new.id)
    assert copy_.locks == [new.id] and copy_.params == a.params and d.effect_masks(copy_.id)[0].src == paint.id
    other = _data()
    d.add_effect_mask(a.id, "fill", value=0.4)
    came, = other.copy_lock_effects(2, 3, d)
    assert came.locks == [3] and [(m.kind, m.value) for m in other.effect_masks(came.id)] == [("effect_fill", 0.4)]


def test_a_copied_paint_layer_holds_its_sources_paint_until_it_has_its_own():
    np = pytest.importorskip("numpy")
    from apps.houdini import grooming_masks as gm
    d = _data()
    a, = d.put_effect("clump", ALL)
    paint = d.add_effect_mask(a.id, "paint")
    b, = d.copy_effect(a.id, ("group", "bang"))
    c, = d.copy_effect(b.id, ("locks", (1,)))
    first, second = d.effect_masks(b.id)[0], d.effect_masks(c.id)[0]
    md = gm.MaskData(np.zeros((4, 3)))
    md.a[paint.id] = np.array([0, 1, 1, 0], np.float32)
    md.v[paint.id] = np.full(4, 0.5, np.float32)
    gm.fill_copies(md, d.masks)
    assert md.a[second.id].tolist() == [0, 1, 1, 0] and md.v[first.id].tolist() == [0.5] * 4
    md.a[first.id][:] = 0
    assert md.a[paint.id].tolist() == [0, 1, 1, 0] and md.a[second.id].tolist() == [0, 1, 1, 0]
    gm.fill_copies(md, d.masks)
    assert md.a[first.id].tolist() == [0, 0, 0, 0]       # cleared: not filled again


def test_a_new_clump_starts_light_and_one_that_replaces_takes_the_numbers_above():
    """The user's pick, 2026-12-16: 0.2, the Clump every groom had."""
    d = _data()
    top, = d.put_effect("clump", ALL)
    assert top.params["blend"] == 0.2
    top.params["blend"] = 0.7
    grp, = d.put_effect("clump", ("group", "bang"))
    assert grp.params["blend"] == 0.7 and not grp.on_top
    again, = d.put_effect("clump", ALL)                          # a second on the row, on top: a new one
    assert again.on_top and again.params["blend"] == 0.2
    moved, = d.copy_effect(top.id, ("group", "back"))
    assert moved.params["blend"] == 0.7


def test_a_stored_clump_without_a_blend_still_reads_one():
    d = _data()
    e, = d.put_effect("clump", ALL)
    raw = json.loads(d.to_json())
    del next(x for x in raw["effects"] if x["id"] == e.id)["params"]["blend"]
    assert model.GroomData.from_json(json.dumps(raw)).effect(e.id).params["blend"] == 1.0
