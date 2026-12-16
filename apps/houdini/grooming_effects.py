"""
The effects stack of MONO Grooming v0.3 (docs/plans/grooming_v0_3.md; the B1 contract block there): the adapter
functions the panel (B3) calls. `grooming_adapter` re-exports them.

Each write is ONE undo step (config.UNDO_EFFECT names it): read `groom_data`, change it through `model.GroomData`
(`add_effect`, `set_effect`, `move_effect`, `add_effect_mask`, ...), store it back. Deleting an effect also drops
what its paint masks hold on `mask_layers`, in the same step (`grooming_masks._write`). The painted values of an
effect's paint mask go through the density layers' functions (`mask_set`, `mask_fill`, `mask_stroke`, `paint_enter`:
they take `model.PAINT_KINDS`).

View state, never in `groom_data` and never undone (plan section 3: "Solo ... not saved, never published"; Show
influence "in no cache key"):
  - solo: B2's `apps/houdini/grooming_fx.set_solo` / `solo_ids` (hidden parm `fx_solo`, space-separated ids, undo
    off, cleared by OnLoaded; the network's `fx_stack` reads it, output 1 and publish ignore it);
  - Color by influence: the effect whose weight colours the display, the hidden parm EFFECT_VIEW_PARM (-1: none). Not
    built in the network yet (a B2 follow-up for the lead): a stub.
On an HDA (or a build) without them the value is kept in this module for the session (`_VIEW`) so the panel stays
consistent, and the setter returns False: the panel then says the node does not show it yet.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Iterable

try:
    import hou
except ImportError:
    hou = None  # type: ignore[assignment]

from tools.fx.grooming import config, effects as fx, limits, model

EFFECT_VIEW_PARM = "effect_view"    # int, the effect Color by influence shows, -1 none (stub: not in the network yet)
_VIEW: dict[str, dict[str, Any]] = {}    # node path -> {"solo": [...], "view": id}: an HDA without the parms


def _grooming_fx():
    """B2's module (solo); None in a build without it."""
    try:
        from apps.houdini import grooming_fx
    except ImportError:
        return None
    return grooming_fx


def _solo_parm(node) -> bool:
    fxm = _grooming_fx()
    return fxm is not None and node.parm(fxm.SOLO_PARM) is not None


def _masks():
    from apps.houdini import grooming_masks
    return grooming_masks


def _read(node) -> model.GroomData:
    from apps.houdini import grooming_store
    return grooming_store.read(node)


def _label(key: str) -> str:
    """config.UNDO_EFFECT without the prefix grooming_masks._write adds."""
    text = config.UNDO_EFFECT[key]
    prefix = _masks().UNDO_PREFIX
    return text[len(prefix):] if text.startswith(prefix) else text


def _write(node, key: str, data: model.GroomData, what: str = "", md=None) -> None:
    label = _label(key) + (f": {what}" if what else "")
    _masks()._write(node, label, data=data, md=md)


# ---------------------------------------------------------------------------
# The stack
# ---------------------------------------------------------------------------

def effects_add(node, kind: str, index: int | None = None, name: str = "", **fields) -> int:
    """A new effect of an addable kind (config.EFFECT_ADDABLE) at place `index` of the stack (None: the top, as
    Painter adds a layer; never under Section shape). `fields`: any effect field (params merged over the kind's).
    Returns its id (`effects.NewId`: an int whose `cleaned` lists the given values stored as something else)."""
    data = _read(node)
    e = data.add_effect(kind, index, name, **fields)
    _write(node, "add", data, e.name)
    return fx.NewId(e.id, fx.cleaned_fields(fields, asdict(e)))


def _starting(node, kind: str, fields: dict) -> dict:
    """The fields with their numbers held to the hard ranges (the node's unit for the ones stored in scene units)."""
    if not isinstance(fields.get("params"), dict):
        return fields
    unit = max(float(node.evalParm("unit_cm")), 1e-9) if node.parm("unit_cm") is not None else None
    return dict(fields, params=limits.clamp_params(kind, fields["params"], unit, fields["params"].get("mode")))


def effects_put(node, kind: str, owner: tuple, **fields) -> list[int]:
    """A new effect of `kind` on the row(s) `owner` (`Effect.owner`: ("all",), ("group", gid), ("locks", ids)), by the
    replace rule (`GroomData.plan_effect` / `put_effect`). One undo step. Returns the new ids (several when the picked
    locks fare differently)."""
    data = _read(node)
    made = data.put_effect(kind, owner, **_starting(node, kind, fields))
    _write(node, "add", data, made[0].name)
    return [e.id for e in made]


def effects_copy(node, effect_id: int, owner: tuple) -> list[int]:
    """A copy of an effect, its masks with it, on the row(s) `owner`. One undo step. Returns the new ids."""
    data = _read(node)
    made = data.copy_effect(effect_id, owner)
    _write(node, "copy", data, made[0].name)
    return [e.id for e in made]


def effects_rehome(node, effect_id: int, owner: tuple) -> list[int]:
    """Move an effect, its masks with it, to the row(s) `owner`. One undo step. Returns its id, first, and the ids of
    the copies several picked locks needed; [] when it lies there already."""
    data = _read(node)
    e = data.effect(effect_id)
    if e is None:
        raise KeyError(effect_id)
    if e.owner() == owner:
        return []
    made = data.rehome_effect(effect_id, owner)
    _write(node, "move", data, made[0].name)
    return [x.id for x in made]


def effects_step(node, effect_id: int, owner: tuple, index: int) -> bool:
    """Put an effect at place `index` among the effects of its row `owner` (0 = bottom). False when it is there."""
    data = _read(node)
    if not data.step_effect(effect_id, owner, index):
        return False
    _write(node, "move", data, data.effect(effect_id).name)
    return True


def effects_remove(node, effect_id: int) -> list[int]:
    """Delete an effect with its mask layers and what they hold painted, in one step. Returns the mask ids
    that went. Section shape, Lock tilt: ValueError; an unknown id: KeyError."""
    data = _read(node)
    e = data.effect(effect_id)
    if e is None:
        raise KeyError(effect_id)
    gone = data.remove_effect(effect_id)
    md = None
    if gone:
        gm = _masks()
        md = gm.read_masks(node)
        for i in gone:
            md.drop(i)
    _write(node, "remove", data, e.name, md=md)
    return gone


def effects_move(node, effect_id: int, index: int) -> bool:
    """Put the effect at place `index` of the stack (0 = bottom, Section shape's; it never goes under it). False
    when it is already there."""
    data = _read(node)
    before = [e.id for e in data.effects]
    data.move_effect(effect_id, index)
    if [e.id for e in data.effects] == before:
        return False
    _write(node, "move", data, data.effect(effect_id).name)
    return True


def effects_set(node, effect_id: int, **fields) -> bool:
    """Change an effect's fields (name, on, opacity, amount, variation, seed, scope / group / locks, ramp, params
    merged into its own). One step named by what changed (on / off, rename, else settings). Returns an
    `effects.SetResult`: falsy when nothing changed after cleaning, its `cleaned` the given values stored as something
    else (a negative radius as 0, NaN or text as the default, out of range clamped: never silent, t113 nit 1)."""
    data = _read(node)
    old = data.effect(effect_id)
    if old is None:
        raise KeyError(effect_id)
    before = json.dumps(asdict(old), sort_keys=True)
    asked = fields
    if isinstance(fields.get("params"), dict):     # the two stored in scene units need the node's unit (limits)
        unit = max(float(node.evalParm("unit_cm")), 1e-9) if node.parm("unit_cm") is not None else None   # None: left
        stored = fields["params"]
        fields = dict(fields, params=limits.clamp_params(old.kind, stored, unit, old.params.get("mode")))
    new = data.set_effect(effect_id, **fields)
    cleaned = fx.cleaned_fields(asked, asdict(new))
    if new.kind == "length" and new.params["mode"] != old.params["mode"]:
        # back to Multiply, centimetres past 5 come down. Said.
        was, now = old.params["value"], new.params["value"]
        if was != now and "value" not in (asked.get("params") or {}):
            cleaned.append(f"params/value {was:g} -> {now:g}")
    if json.dumps(asdict(new), sort_keys=True) == before:
        return fx.SetResult(False, cleaned)
    key = "toggle" if set(fields) == {"on"} else "rename" if set(fields) == {"name"} else "set"
    _write(node, key, data, new.name)
    return fx.SetResult(True, cleaned)


def effects_mask_add(node, effect_id: int, kind: str = "paint", name: str = "", mode: str = "normal",
                     opacity: float = 1.0, value: float = 1.0) -> int:
    """A paint or fill layer on top of an effect's mask (kind "paint" / "fill"; stored as effect_paint /
    effect_fill). A paint layer holds nothing until painted (transparent); a fill is `value` everywhere. Returns its
    id (from the density layers' counter: its paint lives on mask_layers under it), an `effects.NewId` whose `cleaned`
    lists mode / opacity / value stored as something else."""
    data = _read(node)
    layer = data.add_effect_mask(effect_id, kind, name, mode, opacity, value)
    _write(node, "mask", data, layer.name)
    return fx.NewId(layer.id, fx.cleaned_fields({"mode": mode, "opacity": opacity, "value": value},
                                                {"mode": layer.mode, "opacity": layer.opacity, "value": layer.value}))


def effects_mask_move(node, layer_id: int, index: int, effect_id: int | None = None) -> None:
    """Put an effect's mask layer at place `index` of its effect's mask (0 = bottom), or into another effect's."""
    data = _read(node)
    data.move_effect_mask(layer_id, index, effect_id)
    _write(node, "mask", data, data.mask(layer_id).name)


# ---------------------------------------------------------------------------
# Section shape: the per-lock `section` setting (Q10) and the drawn outlines
# ---------------------------------------------------------------------------

def _levels(data: model.GroomData, target: str, ids: Iterable) -> list[dict]:
    ids = list(ids)
    if target == "defaults":
        return [data.defaults]
    if target == "group":
        gid = str(ids[0])
        g = data.group(gid)
        if g is None:
            g = model.Group(id=gid, name=gid)
            data.groups.append(g)
        return [g.overrides]
    if target == "locks":
        out = []
        for i in ids:
            lk = data.lock(int(i))
            if lk is None:
                raise KeyError(i)
            out.append(lk.overrides)
        return out
    raise ValueError(f"section target {target!r}")


NEW_OUTLINE = "section:new"   # in a spec given with `outline`: the outline made in the same step


def effects_section(node, target: str, ids: Iterable = (), spec: dict | None = None, outline=None) -> bool:
    """Set the `section` setting of All locks (target "defaults"), a group ("group", [gid]) or locks ("locks", ids):
    `spec` {"keys": [...], "override_mesh": bool} (cleaned by `effects.clean_section`; ValueError when it is not one),
    None takes the override off (the level below decides again). `outline`: points of a new drawn outline made in the
    same undo step, named in `spec` as NEW_OUTLINE (the panel's Drawn on a preset key). False when nothing changed."""
    data = _read(node)
    clean = None
    if outline is not None and spec is not None:
        s = data.add_section(outline)
        spec = json.loads(json.dumps(spec))
        for k in spec.get("keys", []):
            if isinstance(k, dict) and k.get("shape") == NEW_OUTLINE:
                k["shape"] = f"{config.SECTION_REF}{s.id}"
    if spec is not None:
        clean = fx.clean_section(spec)
        if clean is None:
            raise ValueError(f"not a section setting: {spec!r}")
        missing = fx.section_refs(clean) - {s.id for s in data.sections}
        if missing:
            raise KeyError(f"drawn outline {sorted(missing)}")
    changed = False
    for level in _levels(data, target, ids):
        if clean is None:
            changed = level.pop(model.SECTION_SETTING, None) is not None or changed
        elif level.get(model.SECTION_SETTING) != clean:
            level[model.SECTION_SETTING] = json.loads(json.dumps(clean))
            changed = True
    if not changed:
        return False
    _write(node, "section", data)
    return True


def effects_outline_add(node, points, name: str = "") -> int:
    """A drawn section outline (8-64 points in the unit box, star-shaped from the centre: ValueError says why not).
    Returns its id."""
    data = _read(node)
    s = data.add_section(points, name)
    _write(node, "outline", data, s.name)
    return s.id


def effects_outline_set(node, section_id: int, points=None, name: str | None = None) -> bool:
    """Change a drawn outline's points (refused as `effects_outline_add` refuses) or name. False when unchanged."""
    data = _read(node)
    s = data.section(section_id)
    if s is None:
        raise KeyError(section_id)
    before = (json.dumps(s.points), s.name)
    if points is not None:
        data.set_section_points(section_id, points)
    if name is not None and str(name).strip():
        s.name = str(name).strip()
    if (json.dumps(s.points), s.name) == before:
        return False
    _write(node, "outline", data, s.name)
    return True


def effects_outline_remove(node, section_id: int) -> None:
    """Delete a drawn outline nobody names (ValueError names who does)."""
    data = _read(node)
    s = data.section(section_id)
    if s is None:
        raise KeyError(section_id)
    data.remove_section(section_id)
    _write(node, "outline", data, s.name)


# ---------------------------------------------------------------------------
# View state: solo, Color by influence (never saved in groom_data, never undone)
# ---------------------------------------------------------------------------

def _view(node) -> dict[str, Any]:
    return _VIEW.setdefault(node.path(), {"solo": [], "view": -1})


def _set_parm(node, name: str, value) -> bool:
    parm = node.parm(name)
    if parm is None:
        return False
    if hou is not None:
        with hou.undos.disabler():
            parm.set(value)
    else:
        parm.set(value)
    return True


def effects_solo(node, ids: Iterable[int]) -> bool:
    """The soloed effects (view state): while any is soloed the other effects stop; the lock's own shape
    (Section shape, Lock tilt) still runs (`grooming_fx.solo_view`, B2 round 2). Through B2's
    `grooming_fx.set_solo` (parm `fx_solo`, undo off). True when the node runs it, False when the value is only kept
    for the panel (a node or build without `fx_solo`)."""
    ids = sorted({int(i) for i in ids})
    _view(node)["solo"] = ids
    if not _solo_parm(node):
        return False
    _grooming_fx().set_solo(node, ids)
    return True


def effects_solo_ids(node) -> list[int]:
    if _solo_parm(node):
        return sorted(int(i) for i in _grooming_fx().solo_ids(node))
    return list(_view(node)["solo"])


def effects_view(node, effect_id: int | None) -> bool:
    """Color by influence: the display coloured by this effect's weight w (None: off). View state. True when the
    node shows it, False when only kept for the panel (an HDA without EFFECT_VIEW_PARM)."""
    value = -1 if effect_id is None else int(effect_id)
    _view(node)["view"] = value
    return _set_parm(node, EFFECT_VIEW_PARM, value)


def effects_view_id(node) -> int | None:
    parm = node.parm(EFFECT_VIEW_PARM)
    value = parm.eval() if parm is not None else _view(node)["view"]
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return None if value < 0 else value


def effects_network(node) -> dict[str, bool]:
    """What this node's HDA shows of the stack's view state: {"solo": bool (B2's fx_solo), "view": bool}. "view" (Show
    influence, `effect_view`) is a stub: no HDA draws it, and the panel hides it until v0.3.1 (config.SHOW_INFLUENCE)."""
    return {"solo": _solo_parm(node), "view": node.parm(EFFECT_VIEW_PARM) is not None}


__all__ = [
    "effects_add", "effects_put", "effects_copy", "effects_rehome", "effects_step", "effects_remove", "effects_move",
    "effects_set", "effects_mask_add", "effects_mask_move",
    "effects_section", "effects_outline_add", "effects_outline_set", "effects_outline_remove",
    "effects_solo", "effects_solo_ids", "effects_view", "effects_view_id", "effects_network",
    "EFFECT_VIEW_PARM", "NEW_OUTLINE",
]
