"""Schema 19 -> 20 (the empty stack, the user 2026-12-16): the base Clump, Length and Frizz of an older file become plain
effects on the rows that had the numbers. Pure, on the raw JSON, before anything is cleaned.

Until 19 each groom had one base effect of these kinds and every lock's number lay in Settings (`clump`, `length_mult`,
`frizz`: tool default < All locks < group < lock). From 20 the number is the effect's own and an effect lies on All
locks, a group or locks; the one lower down replaces the one above (`effects.running`). So each base effect is split:
one on All locks, one per group with another number, one per number the locks have of their own (the locks that share it
share the effect), side by side where the base one was, each with its opacity, amount, ramp, masks and the rest. Only
one of them runs on a lock, with the lock's number, so the hair stays. A Length keeps v0.2b's arithmetic (`classic`).
Effects of these kinds the artist had added ran on top of the base one: they stay so (`on_top`)."""

from __future__ import annotations

import copy
import math

from tools.fx.grooming import config, limits

# kind -> (the setting, its tool default, the param that takes the number)
OLD_SETTINGS: dict[str, tuple[str, float, str]] = {
    "clump": ("clump", 0.2, "blend"), "length": ("length_mult", 1.0, "value"), "frizz": ("frizz", 0.0, "value")}
OLD_IDS = {"tilt": 0, "clump": 1, "length": 2, "frizz": 3, "section": 4}
OLD_ORDER = ("section", "clump", "tilt", "length", "frizz")


def _rows(raw) -> list:
    return list(raw) if isinstance(raw, (list, tuple)) else []


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _old_stack(raw) -> list[dict]:
    """The stored stack in schema 19's one form: one base effect of each kind, the missing ones at their place."""
    out: list[dict] = []
    have: set[str] = set()
    ids: set[int] = set()
    for e in _rows(raw):
        if not isinstance(e, dict) or e.get("kind") not in config.EFFECT_KINDS or not _is_int(e.get("id")):
            continue
        kind = e["kind"]
        e = copy.deepcopy(e)
        e["base"] = kind in OLD_IDS and (e.get("base") is True or kind in ("section", "tilt"))
        if e["base"]:
            e["id"] = OLD_IDS[kind]
            if kind in have:
                continue
        elif e["id"] in OLD_IDS.values():
            continue
        if e["id"] < 0 or e["id"] in ids:
            continue
        ids.add(e["id"])
        if e["base"]:
            have.add(kind)
        out.append(e)
    for i, kind in enumerate(OLD_ORDER):
        if kind not in have:
            at = 0
            for j, e in enumerate(out):
                if e["base"] and e["kind"] in OLD_ORDER[:i]:
                    at = j + 1
            out.insert(at, {"id": OLD_IDS[kind], "kind": kind, "base": True})
            have.add(kind)
    return out


def _idle(kind: str, value: float, params: dict) -> bool:
    """The number moves nothing, whatever the rest (`effects_net.acts`); a Clump of 0 still numbers its clumps."""
    if kind == "frizz":
        return value == 0.0
    if kind == "length":
        return (value == 1.0 and params.get("mode", "multiply") == "multiply"
                and params.get("random_min", 1.0) == 1.0 and params.get("random_max", 1.0) == 1.0
                and not params.get("cull_below_cm"))
    return False


def split_base_effects(raw: dict) -> dict:
    """`raw` (schema 19, its names already today's) with the three settings gone and their base effects split."""
    raw = dict(raw)
    stack = _old_stack(raw.get("effects"))
    used = [e["id"] for e in stack] + [v for v in (raw.get("effect_id_high"),) if _is_int(v)] + list(OLD_IDS.values())
    next_effect = max(used) + 1
    masks = [copy.deepcopy(m) if isinstance(m, dict) else m for m in _rows(raw.get("masks"))]
    mask_ids = [m["id"] for m in masks if isinstance(m, dict) and _is_int(m.get("id"))]
    next_mask = max(mask_ids + [v for v in (raw.get("mask_id_high"),) if _is_int(v)] + [-1]) + 1
    groups = [g for g in _rows(raw.get("groups")) if isinstance(g, dict) and "id" in g]
    locks = [r for key in ("locks", "orphans") for r in _rows(raw.get(key)) if isinstance(r, dict) and _is_int(r.get("id"))]
    # a missing lock's id is a lock's no more, unless a file holds both: the lock wins
    of_id = {r["id"]: r for r in reversed(locks)}

    out: list[dict] = []
    for e in stack:
        kind = e["kind"]
        if kind not in OLD_SETTINGS:
            out.append(e)
            continue
        if not e["base"]:
            e["on_top"] = True
            out.append(e)
            continue
        key, builtin, param = OLD_SETTINGS[kind]
        params = e.get("params") if isinstance(e.get("params"), dict) else {}
        mode = params.get("mode", "multiply")
        limit = limits.effect_limit(kind, param, mode)

        def own(row) -> float | None:
            d = row.get("overrides") if isinstance(row, dict) else None
            v = d.get(key) if isinstance(d, dict) else None
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                return limit.clamp(v)
            return None

        everywhere = own({"overrides": raw.get("defaults")})
        everywhere = limit.clamp(builtin) if everywhere is None else everywhere
        of_group = {str(g["id"]): v for g in groups if (v := own(g)) is not None}

        def resolved(row) -> float:
            v = own(row)
            return v if v is not None else of_group.get(str(row.get("group", "")), everywhere)

        made: list[dict] = []
        rows_on: set = set()             # rows ("all" / group id) that got an effect

        def make(value: float, **owner) -> None:
            new = copy.deepcopy(e)
            new.update(scope="all", group="", locks=[], base=False)
            new.update(owner)
            new["params"] = dict(params, **{param: value})
            if kind == "length":
                new["classic"] = True
            made.append(new)

        def above(group_id: str) -> bool:
            return "all" in rows_on or group_id in rows_on

        scope = e.get("scope") if e.get("scope") in ("group", "locks") else "all"
        if scope == "all":
            if not _idle(kind, everywhere, params):
                make(everywhere)
                rows_on.add("all")
            for g in groups:
                v = of_group.get(str(g["id"]))
                if v is not None and v != everywhere and not (_idle(kind, v, params) and "all" not in rows_on):
                    make(v, scope="group", group=str(g["id"]))
                    rows_on.add(str(g["id"]))
            reach = list(of_id.values())
        elif scope == "group":
            gid = str(e.get("group", ""))
            v = of_group.get(gid, everywhere)
            if not _idle(kind, v, params):
                make(v, scope="group", group=gid)
                rows_on.add(gid)
            reach = [r for r in of_id.values() if str(r.get("group", "")) == gid]
        else:
            reach = [of_id.get(i, {"id": i}) for i in _rows(e.get("locks")) if _is_int(i)]
        by_value: dict[float, list[int]] = {}
        for r in sorted(reach, key=lambda r: r["id"]):
            v, gid = resolved(r), str(r.get("group", ""))
            if scope != "locks" and v == of_group.get(gid, everywhere):
                continue                 # its group's effect, or the one on All locks, has its number
            if _idle(kind, v, params) and not above(gid):
                continue
            by_value.setdefault(v, []).append(r["id"])
        for v, ids in by_value.items():
            make(v, scope="locks", locks=sorted(set(ids)))

        children = [m for m in masks if isinstance(m, dict) and m.get("kind") in config.EFFECT_MASK_KINDS
                    and m.get("parent") == e["id"]]
        for n, new in enumerate(made):
            if n:                        # the first keeps the base effect's id and masks
                new["id"], next_effect = next_effect, next_effect + 1
                for m in children:       # what is painted is kept on the node by layer id: the copy names its source
                    twin = copy.deepcopy(m)
                    twin.update(id=next_mask, parent=new["id"])
                    if m.get("kind") in ("effect_paint",):
                        twin["src"] = m["id"]
                    next_mask += 1
                    masks.append(twin)
        if not made:
            masks = [m for m in masks if not any(m is c for c in children)]
        out.extend(made)

    raw["effects"] = out
    raw["masks"] = masks
    raw["effect_id_high"] = next_effect - 1
    raw["mask_id_high"] = next_mask - 1

    def without(d):
        return {k: v for k, v in d.items() if k not in _KEYS} if isinstance(d, dict) else d

    if "defaults" in raw:
        raw["defaults"] = without(raw["defaults"])
    for name in ("groups", "locks", "orphans"):
        if name in raw:
            raw[name] = [dict(r, overrides=without(r["overrides"])) if isinstance(r, dict) and "overrides" in r else r
                         for r in _rows(raw[name])]
    return raw


_KEYS = tuple(s[0] for s in OLD_SETTINGS.values())


__all__ = ["OLD_SETTINGS", "split_base_effects"]
