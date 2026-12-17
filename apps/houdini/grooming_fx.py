"""
MONO Grooming v0.3, B2: the effects stack's Python SOPs inside the HDA (docs/plans/grooming_v0_3.md; S1, S3; the
B1 contract block). The pure packing is `tools/fx/grooming/effects_net.py`.

  fx_read   (after mask_read, before SCALP_REGIONS): each effect with a painted mask gets its layer per fine-scalp
            point, `fx_w_<effect id>` (logic.mask_stack over its effect_paint / effect_fill rows, from black; no
            opacity: that is in the effect's own record), and per lock a digest of it over the lock's region points
            (S3 rule 2-3; "" where it is 0 on every point: the effect does not reach that lock). A groom whose
            effects have no mask writes nothing: SCALP_REGIONS is the geometry it was.
  fx_stack  (between whorl_tag and lock_keys / groom_keys): per keyed spine the lock's resolved stack as arrays
            (effects_net.pack_lock) and `fx_key`, the effects' part of its cache key. With effects soloed (the
            hidden view parm `fx_solo`, never published) the display runs the soloed ones and the lock's own shape
            (`solo_view`) and the Groom output the whole stack (`gfx_*`, swapped in by cook_lock_keys(groom=True)).
"""

from __future__ import annotations

import hashlib
import json
import sys

try:
    import hou
except ImportError:          # pytest: the pure parts are tested without Houdini
    hou = None

from tools.fx.grooming import config, effects_net, logic, model

SOLO_PARM = "fx_solo"        # hidden: ids of the soloed effects, space separated (a view state: OnLoaded clears it)
LAYER_ATTR = "fx_w_%d"       # point attribute on SCALP_REGIONS: an effect's painted layer, 0..1
LAYERS_DETAIL = "fx_layers"  # detail string on SCALP_REGIONS: JSON {effect id: {lock id: digest}}
GROOM_PREFIX = "g"           # gfx_*: the Groom output's stack while effects are soloed


def legacy_of(node) -> dict:
    """The v0.2b node parms the base effects take when an older `groom_data` is migrated (B1): the scene's own."""
    out = {}
    for k in config.LEGACY_EFFECT_PARMS:
        try:
            p = node.parm(k)
        except Exception:       # a stand-in node (tests) that has only groom_data
            p = None
        if p is not None:
            out[k] = float(p.eval())
    try:            # schema 20's Strand root set nowhere was the node's Strand width
        out["strand_mm"] = float(node.parm("strand_width").eval()) * float(node.parm("unit_cm").eval()) * 10.0
    except Exception:
        pass
    return out


def read_data(node) -> model.GroomData:
    from apps.houdini import grooming_store
    return grooming_store.read(node, legacy=legacy_of(node))


def view_data(node) -> model.GroomData:
    """The groom as kept, for a cook that only reads it (`grooming_store.view`): never change it."""
    from apps.houdini import grooming_store
    return grooming_store.view(node, legacy=legacy_of(node))


def solo_ids(node) -> tuple[int, ...]:
    p = node.parm(SOLO_PARM)
    if p is None:
        return ()
    out = []
    for t in p.unexpandedString().replace(",", " ").split():
        if t.lstrip("-").isdigit():
            out.append(int(t))
    return tuple(sorted(set(out)))


def solo_view(ids) -> tuple[int, ...]:
    """The effects the display runs while `ids` are soloed: those and the lock's own shape (Section shape, Lock tilt).
    Solo hides every other effect, so a lock whose only effect is a soloed one keeps its key and regrows nothing (t109
    round 2). No solo: ()."""
    if not ids:
        return ()
    return tuple(sorted(set(int(i) for i in ids) | set(config.EFFECT_BASE_IDS.values())))


def set_solo(node, ids) -> None:
    """The soloed effects (a view state: no undo step, not in any lock's key but through what runs)."""
    p = node.parm(SOLO_PARM)
    if p is None:
        raise RuntimeError(f"{node.path()} was built before the effects stack: update MonoFX Suite's mono_grooming.hdalc")
    with hou.undos.disabler():
        p.set(" ".join(str(int(i)) for i in sorted(set(ids or ()))))


def layer_digest(values) -> str:
    """Of one effect's layer over a lock's region points (float32): "" when it is 0 on all of them."""
    import numpy as np
    vals = np.ascontiguousarray(values, dtype=np.float32)
    if not vals.size or not bool((vals != 0.0).any()):
        return ""
    return hashlib.blake2b(vals.tobytes(), digest_size=8).hexdigest()


# ---------------------------------------------------------------------------
# fx_read
# ---------------------------------------------------------------------------

def cook_fx_read(sop) -> None:
    import numpy as np
    from apps.houdini import grooming_masks as gm

    top = sop.parent()
    geo = sop.geometry()
    data = view_data(top)
    masked = sorted({m.parent for m in data.masks if m.kind in config.EFFECT_MASK_KINDS and m.parent is not None})
    masked = [eid for eid in masked if data.effect(eid) is not None]
    if not masked:
        return
    md = gm.read_masks(top, scalp=geo, layers=data.masks)
    tables = gm._region_tables(top, geo)
    out: dict[str, dict[str, str]] = {}
    for eid in masked:
        rows = [(m, md.value(m), md.coverage(m)) for m in data.effect_masks(eid)]
        layer = logic.mask_stack(rows, np.zeros(md.n, np.float64)).astype(np.float32)
        name = LAYER_ATTR % eid
        geo.addAttrib(hou.attribType.Point, name, 0.0)
        geo.setPointFloatAttribValuesFromString(name, layer.tobytes())
        per = {}
        for lid, idx in tables["points"].items():
            per[str(lid)] = layer_digest(layer[idx])
        out[str(eid)] = per
    geo.addAttrib(hou.attribType.Global, LAYERS_DETAIL, "")
    geo.setGlobalAttribValue(LAYERS_DETAIL, json.dumps(out, sort_keys=True))


# ---------------------------------------------------------------------------
# fx_stack
# ---------------------------------------------------------------------------

def _layers_of(regions) -> dict:
    if regions is None or regions.findGlobalAttrib(LAYERS_DETAIL) is None:
        return {}
    try:
        raw = json.loads(regions.attribValue(LAYERS_DETAIL) or "{}")
    except ValueError:
        return {}
    return {int(e): {int(lid): d for lid, d in per.items()} for e, per in raw.items()}


def lock_arrays(data: model.GroomData, lock_id: int, unit_cm: float, layers: dict, solo=(),
                outlines: dict | None = None) -> tuple[dict, str]:
    """(arrays, key part) of one lock: its stack (solo applied), what of it reaches the lock (masked effects by
    their layer over its region: `layers` {effect id: {lock id: digest}}), packed."""
    if lock_id < 0 or data.lock(lock_id) is None:
        return effects_net.pack_lock([], unit_cm), ""
    stack = [e for e in data.lock_stack(lock_id, solo) if effects_net.acts(e)]
    digests = {e.id: layers.get(e.id, {}).get(lock_id, "") for e in stack if e.masked}
    reach = effects_net.reaching_stack(stack, digests)
    lk = data.lock(lock_id)
    row = effects_net.pack_lock(reach, unit_cm, outlines, lk.measured if lk.is_measured else None, lk.root_flip)
    # the stack under the top effect (B2 round 8): with 2 effects or more its strands are kept (LockCache "under:"), so
    # an edit of the top effect loads them and runs that effect alone
    # W3: one effect has one too, the strands before any effect (config.FX_NO_EFFECT_KEY): adding the first effect on top
    # of it, or editing it, then loads them instead of growing the lock again
    row["fx_pkey"] = (effects_net.stack_key(reach[:-1], digests) or config.FX_NO_EFFECT_KEY) if reach else ""
    return row, effects_net.stack_key(stack, digests)


def _set_arrays(geo, prims, rows: list[dict], keys: list[str], prefix: str = "") -> None:
    floats = ("fx_p", "fx_r", "fx_sec_u", "fx_sec_a", "fx_sec_R", "fx_sec", "fx_sec_lean")
    for name in floats:
        geo.addArrayAttrib(hou.attribType.Prim, prefix + name, hou.attribData.Float)
    geo.addArrayAttrib(hou.attribType.Prim, prefix + "fx_kind", hou.attribData.Int)
    geo.addArrayAttrib(hou.attribType.Prim, prefix + "fx_sec_rays", hou.attribData.Int)
    geo.addArrayAttrib(hou.attribType.Prim, prefix + "fx_s", hou.attribData.String)
    geo.addAttrib(hou.attribType.Prim, prefix + "fx_n", 0)
    geo.addAttrib(hou.attribType.Prim, prefix + "fx_key", "")
    geo.addAttrib(hou.attribType.Prim, prefix + "fx_pkey", "")
    for pr, row in zip(prims, rows):
        for name in floats:
            pr.setAttribValue(prefix + name, row[name])
        pr.setAttribValue(prefix + "fx_kind", row["fx_kind"])
        pr.setAttribValue(prefix + "fx_sec_rays", row["fx_sec_rays"])
        pr.setAttribValue(prefix + "fx_s", row["fx_s"])
    geo.setPrimIntAttribValues(prefix + "fx_n", [r["fx_n"] for r in rows])
    geo.setPrimStringAttribValues(prefix + "fx_key", keys)
    geo.setPrimStringAttribValues(prefix + "fx_pkey", [r.get("fx_pkey", "") for r in rows])


# t169f: each lock's packed stack, kept by what `lock_arrays` reads of it (`_stack_key`): an edit packs only the locks
# it changed (fx_stack cost ~18 ms an edit on the dense Helen, every lock packed again). At most this many bytes
# (`_row_bytes`, the rows' numbers and strings) a node, oldest dropped first, never what the cook uses.
STACK_KEEP_BYTES = 64 * 2 ** 20
STACK_STATS = {"hit": 0, "miss": 0}     # the last cook_fx_stack (tests)


def _stack_store(node_id: int) -> dict:
    from collections import OrderedDict
    every = getattr(sys, "_monofx_grooming_fx_rows", None)
    if every is None:
        every = {}
        sys._monofx_grooming_fx_rows = every
    for nid in [n for n in every if n != node_id and hou.nodeBySessionId(n) is None]:
        del every[nid]
    return every.setdefault(node_id, {"rows": OrderedDict(), "bytes": {}})


def _row_bytes(row: dict, key: str) -> int:
    n = len(key)
    for v in row.values():
        if isinstance(v, (list, tuple)):
            n += sum(len(x) if isinstance(x, str) else 8 for x in v)
        else:
            n += len(v) if isinstance(v, str) else 8
    return n + 256


def _stack_key(parts: tuple, lid: int, unit: float, layers: dict, solo) -> str:
    """What `lock_arrays` reads for lock `lid`: the groom's shared fields and the lock's record (`grooming_store.
    part_keys`: everything stored but its skip list), the unit, the soloed ids, every effect layer's digest over the
    lock's region. Tests parse `lock_arrays` against this list."""
    shared, per = parts
    lay = sorted((e, per_lock.get(lid, "")) for e, per_lock in layers.items())
    return hashlib.sha1(repr((shared, per.get(lid), lid, repr(unit), tuple(solo), lay)).encode()).hexdigest()


def _packed_rows(top, data, parts, lids, unit, layers, solo, outlines) -> tuple[list, list]:
    st = _stack_store(top.sessionId())
    store, sizes = st["rows"], st["bytes"]
    rows, keys, used = [], [], set()
    for lid in lids:
        sk = _stack_key(parts, int(lid), unit, layers, solo)
        got = store.get(sk)
        if got is None:
            got = store[sk] = lock_arrays(data, int(lid), unit, layers, solo, outlines)
            sizes[sk] = _row_bytes(*got)
            STACK_STATS["miss"] += 1
        else:
            STACK_STATS["hit"] += 1
        store.move_to_end(sk)
        used.add(sk)
        rows.append(got[0])
        keys.append(got[1])
    total = sum(sizes.values())
    for sk in list(store):
        if total <= STACK_KEEP_BYTES:
            break
        if sk not in used:
            total -= sizes.pop(sk, 0)
            del store[sk]
    return rows, keys


def cook_fx_stack(sop) -> None:
    top = sop.parent()
    geo = sop.geometry()
    ins = sop.inputs()
    regions = ins[1].geometry() if len(ins) > 1 and ins[1] is not None else None
    from apps.houdini import grooming_store
    data, parts = grooming_store.view_parts(top, legacy=legacy_of(top))
    unit = float(top.evalParm("unit_cm")) if top.parm("unit_cm") is not None else 1.0
    layers = _layers_of(regions)
    solo = solo_view(solo_ids(top))
    outlines = data.section_outlines()
    prims = list(geo.prims())
    lids = geo.primIntAttribValues(config.ATTR_LOCK_ID) if geo.findPrimAttrib(config.ATTR_LOCK_ID) else [-1] * len(prims)
    STACK_STATS["hit"] = STACK_STATS["miss"] = 0
    rows, keys = _packed_rows(top, data, parts, lids, unit, layers, solo, outlines)
    _set_arrays(geo, prims, rows, keys)
    if solo:            # the Groom output and publish never see a view state
        grows, gkeys = _packed_rows(top, data, parts, lids, unit, layers, (), outlines)
        _set_arrays(geo, prims, grows, gkeys, GROOM_PREFIX)


def use_groom_stack(geo) -> None:
    """In groom_keys: the Groom output runs the whole stack (gfx_*), whatever is soloed for the view."""
    if geo.findPrimAttrib(GROOM_PREFIX + "fx_n") is None:
        return
    for name in ("fx_n", "fx_key", "fx_pkey"):
        a = geo.findPrimAttrib(GROOM_PREFIX + name)
        vals = geo.primIntAttribValues(a.name()) if name == "fx_n" else geo.primStringAttribValues(a.name())
        if name == "fx_n":
            geo.setPrimIntAttribValues(name, vals)
        else:
            geo.setPrimStringAttribValues(name, vals)
    names = effects_net.ARRAY_ATTRIBS
    for pr in geo.prims():
        for name in names:
            pr.setAttribValue(name, pr.attribValue(GROOM_PREFIX + name))


# what fx_stack adds to the spines: never digested as attributes (the key takes `fx_key` itself, after the lock's
# automatic roots' key, so an effect edit never lays out roots again)
KEY_SKIP_ATTRIBS = {pre + n for pre in ("", GROOM_PREFIX) for n in ("fx_n", "fx_key", "fx_pkey")
                    + effects_net.ARRAY_ATTRIBS} | {"fx_prefix_key", "fx_start", "fx_load"}

__all__ = ["SOLO_PARM", "LAYER_ATTR", "legacy_of", "read_data", "solo_ids", "solo_view", "set_solo", "layer_digest",
           "cook_fx_read", "cook_fx_stack", "lock_arrays", "use_groom_stack", "KEY_SKIP_ATTRIBS"]
