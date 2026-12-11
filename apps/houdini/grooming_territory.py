"""MONO Grooming v0.4 root areas on the node (W2, docs/plans/grooming_territory.md; "Territory" inside the code): the
split rule, its local update, the bake of an older scene's split and the Color by Root area view.

The rule is `logic.territory_*` (W1): a lock's territory is its root oval plus its Spread (`spread_cm`, walked along the
skin; Root spread in the panel, default `config.TERRITORY_SPREAD_CM` 0), overlapping territories Share unless a lock
Takes (`territory_take`, the panel's Exclusive). A mesh gives no territory (the user's call, 2026-12-08). Share adds: each
owner keeps its full density (`owner_div` 1), an older scene's baked owners still divide among themselves; Take has an
overlap alone, inside root ovals too; a Spread 0 lock's roots stay inside its root oval (`territory_oval`, root_pick)
(the user's calls after W4, 2026-12-08).

What the frozen split holds for the next edit (no memory of an earlier split, the W0 prototype t153): per point the locks
reaching it (`territory_reach`), per lock the inputs it was split with (detail `territory_inputs`). An edit re-decides only
the prims a changed lock reached before or reaches now (`logic.territory_update`); a lock is changed when it is named or
when its inputs differ from the record.

A bake (`territory_bake` on the data, schema 10) keeps an older scene's split: the stored owners stay as they are (outputs
0 / 1 the same to the byte), each lock gets its frozen skin, stored as a hidden Territory layer with one paint layer
(no row in the panel, no edit: the adapter refuses them, the user's call 2026-12-08 that dropped Territory layers), and
the split's own per-prim owners (`territory_baked`, their weights `territory_baked_w`) stand in for that paint layer while
its values are the ones the bake wrote (a paint layer lives on the scalp's points, the split on its prims: no point values
give the prims back). A baked lock has Root spread "no limit": it keeps that skin, plus its root area, through any edit
of its shape; a Root spread set on it trims the skin to that far past its root area (0: the root area alone).
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Sequence

try:
    import hou  # type: ignore
except ImportError:  # pragma: no cover - pure parts are tested without Houdini
    hou = None

from apps.houdini import grooming_store
from tools.fx.grooming import config, logic, model

ATTR_REACH = "territory_reach"            # point int array: the locks reaching this prim (sorted ids)
ATTR_INPUTS = "territory_inputs"          # detail JSON {lock id: key of its split inputs}
ATTR_BAKED = "territory_baked"            # point int array: the owners a bake kept here
ATTR_BAKED_W = "territory_baked_w"        # point float array: their weights over the largest (1 each when even)
ATTR_BAKED_LAYERS = "territory_baked_layers"   # detail JSON {paint layer id: {"lock": id, "digest": values' digest}}
ATTR_BAKED_TOKEN = "territory_baked_token"     # detail string: which bake (the per-prim tables are kept by it)
ATTR_OVAL = "territory_oval"              # detail int array: the locks of Spread 0, whose roots stay inside their root oval
ATTR_OVAL_FRAMES = "territory_oval_frames"   # detail float array: per lock of ATTR_OVAL its root, a, b, sa, sb (11)
ATTR_TAKE_FRAMES = "territory_take_frames"   # detail float array: per lock of ATTR_OVAL_TAKE its root oval (11, as
                                             # ATTR_OVAL_FRAMES): t168, every root of a lock that is not Exclusive
                                             # stays out of these (whorl_tag's take_ex, the loop's take_keep)
ATTR_OVAL_TAKE = "territory_take_locks"     # detail int array: the Exclusive locks (Take), written with ATTR_OVAL: an
                                            # oval lock's roots stay off the skin of its oval an Exclusive lock holds
BAKED_NAME = "Baked split"
BAKE_TEXT = "Regions of an older build kept as each lock's skin ({n} locks)"

_BAKED_CACHE: dict = {}   # (node session id, bake token, prims) -> {lock id: weight per prim}


def _ga():
    from apps.houdini import grooming_adapter as ga
    return ga


def _np():
    import numpy as np
    return np


# ---------------------------------------------------------------------------
# pure parts
# ---------------------------------------------------------------------------

def _oval_tuple(oval) -> tuple:
    if isinstance(oval, tuple):
        a, b, sa, sb = oval
        return (tuple(float(x) for x in a), tuple(float(x) for x in b), float(sa), float(sb))
    return (float(oval),)


def lock_key(root, oval, group: str, spread, take: bool, strength: float, mask_digest: str) -> str:
    """One lock's split inputs as text (what `territory_inputs` records): a lock whose key differs is split again.
    Python literals only, so `oval_changes` reads the oval back."""
    return repr((tuple(float(x) for x in root), repr(_oval_tuple(oval)), group,
                 None if spread is None else float(spread), bool(take), float(strength), mask_digest))


def oval_changes(changed, old_keys: dict, new_keys: dict) -> dict:
    """{lock: its oval before} for the changed locks whose key differs at most in the oval and that Share
    (`logic.territory_update`'s `oval_only`: Width, Depth, tilt, a handle that leaves the root). A key that does not
    read back is left out (split as any change)."""
    import ast
    out = {}
    for lid in changed:
        a, b = old_keys.get(lid), new_keys.get(lid)
        if a is None or b is None:
            continue
        try:
            ka, kb = ast.literal_eval(a), ast.literal_eval(b)
            ov = ast.literal_eval(ka[1])
        except (ValueError, SyntaxError, TypeError, IndexError):
            continue
        if ka[:1] + ka[2:] != kb[:1] + kb[2:] or ka[4]:
            continue
        out[int(lid)] = logic.Oval(*ov) if len(ov) == 4 else float(ov[0])
    return out


def inputs_before(changed, old_keys: dict, new_keys: dict, skip=()) -> dict:
    """{lock: (root, oval, take, strength) before} for the changed locks whose group and mask are what they were
    (`logic.territory_update`'s `before`: a root moved, Take / Share, Strength, Spread): only the skin where such a lock
    grew before or grows now is decided again. A key that does not read back, a lock that came or went, another group
    or another mask: left out (split as any change)."""
    import ast
    out = {}
    for lid in changed:
        if lid in skip:
            continue
        a, b = old_keys.get(lid), new_keys.get(lid)
        if a is None or b is None or a == b:
            continue
        try:
            ka, kb = ast.literal_eval(a), ast.literal_eval(b)
            ov = ast.literal_eval(ka[1])
        except (ValueError, SyntaxError, TypeError, IndexError):
            continue
        if ka[2] != kb[2] or ka[6] != kb[6]:
            continue
        out[int(lid)] = (tuple(float(x) for x in ka[0]), logic.Oval(*ov) if len(ov) == 4 else float(ov[0]),
                         bool(ka[4]), float(ka[5]))
    return out


def oval_locks(spread: dict) -> list[int]:
    """The locks whose territory is their root oval alone (Spread 0, `parts`' spread): the network keeps every root of
    theirs inside the oval (root_pick), so the hair stands where the territory is (the user's call, 2026-12-08)."""
    return sorted(int(k) for k, v in spread.items() if v is not None and float(v) == 0.0)


def oval_frames(lock_ids, roots: dict, radii: dict) -> list[float]:
    """Per lock of `lock_ids` the root oval the rule split it by: its root on the skin, width axis a, depth axis b,
    half Width sa, half Depth sb (11 floats; a radius r: a circle, a / b any pair across). The network keeps the
    lock's roots inside THIS oval: its own footprint (region_frame's fp_*) is laid from the root's nearest point of the
    lock's region and the spine's axis, up to 3 mm and 10 degrees from it (t154 W4, Helen hair_base_22)."""
    out: list[float] = []
    for lid in lock_ids:
        fp = radii[lid]
        if isinstance(fp, logic.Oval):
            a, b, sa, sb = fp.a, fp.b, fp.sa, fp.sb
        else:
            a, b, sa, sb = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), float(fp), float(fp)
        out.extend([*map(float, roots[lid]), *map(float, a), *map(float, b), float(sa), float(sb)])
    return out


def changed_locks(named, old_keys: dict, new_keys: dict) -> set[int]:
    """The locks to split again: the named ones, those that came or went, and those whose key differs."""
    out = {int(i) for i in named}
    for k in set(old_keys) | set(new_keys):
        if old_keys.get(k) != new_keys.get(k):
            out.add(int(k))
    return out


def baked_point_values(np, prim_value, vprim, vpoint, n_points: int):
    """A baked paint layer's value per scalp point: the mean of the baked value of the prims round it (what the brush
    and the view show; the split reads the prims themselves while the layer is as baked)."""
    cnt = np.bincount(vpoint, minlength=n_points).astype(np.float64)
    s = np.bincount(vpoint, weights=np.asarray(prim_value, np.float64)[vprim], minlength=n_points)
    return (s / np.maximum(cnt, 1.0)).astype(np.float32)


def baked_tables(owners: Sequence[Sequence[int]], weights=None) -> tuple[list[list[int]], list[list[float]], bool]:
    """(ids, weights over the largest, uneven) per prim of a stored split: what a bake keeps (`territory_baked*`)."""
    ids, ws, uneven = [], [], False
    for i, own in enumerate(owners):
        own = [int(x) for x in own]
        w = list(weights[i]) if weights is not None and i < len(weights) else []
        if len(w) == len(own) and own and max(w) > 0:
            top = max(w)
            w = [float(x) / top for x in w]
            uneven = uneven or any(x != 1.0 for x in w)
        else:
            w = [1.0] * len(own)
        ids.append(own)
        ws.append(w)
    return ids, ws, uneven


def digest(*arrays) -> str:
    h = hashlib.blake2b(digest_size=12)
    for a in arrays:
        h.update(_np().ascontiguousarray(a, dtype=_np().float32).tobytes())
    return h.hexdigest()


_DIGESTS: dict = {}     # t169: memo key -> (the arrays last digested, their digest)


def _digest_kept(key, *arrays) -> str:
    """`digest(*arrays)`, kept per `key` while the arrays hold the same values: every edit digested each lock's mask
    and each baked layer's paint again (124 digests of 24,320 values, ~0.03 s an edit on a baked Helen)."""
    np = _np()
    hit = _DIGESTS.get(key)
    if hit is not None and len(hit[0]) == len(arrays) and all(
            b.shape == np.shape(a) and np.array_equal(a, b) for a, b in zip(arrays, hit[0])):
        return hit[1]
    d = digest(*arrays)
    _DIGESTS[key] = (tuple(np.array(a, copy=True) for a in arrays), d)
    return d


def overlay_colours(owners: Sequence[Sequence[int]], colours: dict[int, tuple]) -> list[tuple[float, float, float]]:
    """Color by Territory, per prim: grey where no lock grows, the lock's colour where one does, white where several
    share (the W0 pictures' key)."""
    out = []
    for own in owners:
        if not own:
            out.append(config.TERRITORY_BARE_CD)
        elif len(own) == 1:
            out.append(tuple(colours.get(int(own[0]), config.TERRITORY_BARE_CD)))
        else:
            out.append(config.TERRITORY_SHARED_CD)
    return out


def oval_ring(root, oval, normal, n: int = 48, lift: float = 0.0) -> list[tuple[float, float, float]]:
    """The outline of a root oval (closed: the first point again last), lifted `lift` along the skin normal."""
    import math
    pts = []
    if isinstance(oval, logic.Oval):
        a, b, sa, sb = oval.a, oval.b, oval.sa, oval.sb
    else:
        r = float(oval)
        a, b, sa, sb = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), r, r
    for k in range(n + 1):
        t = 2 * math.pi * k / n
        c, s = math.cos(t) * sa, math.sin(t) * sb
        pts.append(tuple(root[j] + c * a[j] + s * b[j] + lift * normal[j] for j in range(3)))
    return pts


# ---------------------------------------------------------------------------
# what the rule reads
# ---------------------------------------------------------------------------

def parts(node, data: model.GroomData, frozen=None, md=None) -> dict:
    """What the Territory rule reads, from the spines as cooked (locks not in `data`, excluded locks left out): prim
    centres and groups, roots on the skin, root ovals, groups, Spread (scene units, None = no limit), Take, Strength,
    each lock's mask per prim, and a key per lock (`lock_key`)."""
    ga = _ga()
    t0 = time.perf_counter()
    spines = ga._cooked(node, ga.NODE_SPINES)
    scalp = ga._cooked(node, ga.NODE_SCALP_FINE)
    excluded = {lk.id for lk in data.locks if lk.excluded}
    roots, frames = {}, {}
    for prim in spines.iterPrims():
        lid = prim.intAttribValue(config.ATTR_LOCK_ID)
        if lid < 0 or lid in excluded or data.lock(lid) is None:
            continue
        roots[lid] = tuple(prim.attribValue("root"))
        frames[lid] = ga._root_frame(spines, prim)
    has_group = scalp.findPointAttrib(config.ATTR_GROUP) is not None
    sinfo = ga._scalp_info(node, scalp, has_group)
    centroids, prim_groups = sinfo["centroids"], sinfo["groups"]
    roots, normals = ga._roots_on_skin(roots, centroids, scalp, with_normals=True)
    radii = {lid: logic.root_oval(axis, tan, normals[lid], 0.0, w, d) for lid, (w, d, axis, tan) in frames.items()
             if lid in roots}
    groups_of = {lk.id: lk.group for lk in data.locks} if has_group else {lid: "" for lid in roots}
    uc = max(float(node.evalParm("unit_cm")), 1e-6)
    spread, take, strength = {}, set(), {}
    for lid in roots:
        s = data.resolve(lid)
        cm = logic.territory_spread_cm(float(s.get("spread_cm", config.TERRITORY_SPREAD_CM)))
        spread[lid] = None if cm is None else cm / uc
        if logic.territory_takes(float(s.get("territory_take", 0.0))):
            take.add(lid)
        st = data.territory_strength(lid)
        if st != 1.0:
            strength[lid] = st
    t1 = time.perf_counter()
    info: dict = {}
    mask = masks_by_prim(node, data, scalp, sinfo["vt"], len(centroids), frozen, md, info)
    keys = {}
    for lid in roots:
        m = mask.get(lid)
        keys[lid] = lock_key(roots[lid], radii[lid], groups_of.get(lid, ""), spread[lid], lid in take,
                             strength.get(lid, 1.0),
                             _digest_kept(("mask", node.sessionId(), lid), m) if m is not None else "")
    need_adj = any(v is None or v > 0 for v in spread.values())
    adjacency = ga._scalp_adjacency(scalp, centroids, sinfo["vt"]) if need_adj else None
    return {"centroids": centroids, "prim_groups": prim_groups, "roots": roots, "radii": radii, "normals": normals,
            "groups_of": groups_of, "spread": spread, "take": frozenset(take), "strength": strength, "mask": mask,
            "keys": keys, "adjacency": adjacency, "scalp": scalp, "vt": sinfo["vt"], "divide": info.get("divide", {}),
            "times": {"inputs": round(t1 - t0, 4), "masks": round(time.perf_counter() - t1, 4)}}


def masks_by_prim(node, data: model.GroomData, scalp, vt, n_prims: int, frozen=None, md=None, info=None) -> dict:
    """Per lock under a Territory layer that is on, its mask per prim (the product of those layers' results; a prim
    reads the mean of its corners, a baked layer as baked its prims' own values). {} with no such layer. `info` gets
    "baked" (the layers read as baked) and "divide" (`baked_layer_values`)."""
    from apps.houdini import grooming_masks
    layers = [m for m in data.territory_layers() if m.on]
    if not layers:
        return {}
    if md is None:
        md = grooming_masks.read_masks(node, scalp=scalp)
    divide: dict = {}
    baked = baked_layer_values(node, data, md, frozen, n_prims, divide)
    if info is not None:
        info.update(baked=set(baked), divide=divide)
    vprim, vpoint = vt
    return grooming_masks.territory_by_prim(data, md, vprim, vpoint, n_prims, {lk.id: lk.group for lk in data.locks},
                                            baked)


def baked_layer_values(node, data, md, frozen, n_prims: int, divide=None) -> dict:
    """{Territory layer id: its result per prim} for the layers a bake made that still hold their one paint layer
    (normal, full opacity, on) with the values the bake wrote: the split's own per-prim owners (`territory_baked`).
    Nothing paints them (no panel row, the adapter refuses an edit), so a layer whose values differ (a build before
    2026-12-08 let a brush reach it) reads as any mask. `divide` per baked lock the prims where it holds its baked skin
    (baked value above 0): there its density is divided among the baked owners as the older scene did
    (`logic.territory_owners`' `divide`)."""
    if frozen is None or frozen.findGlobalAttrib(ATTR_BAKED_LAYERS) is None:
        return {}
    if frozen.intrinsicValue("pointcount") != n_prims:
        return {}
    rec = json.loads(frozen.attribValue(ATTR_BAKED_LAYERS) or "{}")
    if not rec:
        return {}
    out = {}
    tables = None
    for layer in data.territory_layers():
        kids = data.mask_layers(layer.id)
        if len(kids) != 1 or kids[0].kind != "paint" or not kids[0].on or kids[0].opacity != 1.0                 or kids[0].mode != "normal":
            continue
        pid = kids[0].id
        r = rec.get(str(pid))
        if r is None or pid not in md.v or pid not in md.a:
            continue
        if tables is None:
            tables = _baked_tables(node, frozen)
        w = tables.get(int(r["lock"]))
        if w is None:
            continue
        if _digest_kept(("baked", node.sessionId(), pid), md.v[pid], md.a[pid]) != r.get("digest"):
            continue
        out[layer.id] = 1.0 - layer.opacity * (1.0 - w)
        if divide is not None:
            divide[int(r["lock"])] = w > 0
    return out


def _baked_tables(node, frozen) -> dict:
    np = _np()
    token = frozen.attribValue(ATTR_BAKED_TOKEN) if frozen.findGlobalAttrib(ATTR_BAKED_TOKEN) else ""
    n = frozen.intrinsicValue("pointcount")
    key = (node.sessionId(), token, n)
    got = _BAKED_CACHE.get("key") == key and _BAKED_CACHE.get("tables")
    if got:
        return got
    ids = frozen.pointIntListAttribValues(ATTR_BAKED)
    ws = frozen.pointFloatListAttribValues(ATTR_BAKED_W) if frozen.findPointAttrib(ATTR_BAKED_W) else None
    out: dict[int, object] = {}
    for i, own in enumerate(ids):
        w = ws[i] if ws is not None else ()
        for k, lid in enumerate(own):
            a = out.get(lid)
            if a is None:
                a = out[lid] = np.zeros(n, np.float64)
            a[i] = w[k] if k < len(w) else 1.0
    _BAKED_CACHE.clear()
    _BAKED_CACHE.update(key=key, tables=out)
    return out


# ---------------------------------------------------------------------------
# the split on the node
# ---------------------------------------------------------------------------

_DIST_BEHIND: dict = {}     # node session id -> locks named by an edit the guard let pass: owner_dist not measured since


def keys_hold(node, data: model.GroomData, named: set, frozen) -> bool:
    """t169 round 2: every named lock's split key (`lock_key`, from the spines as cooked) is the one the split recorded,
    so the rule would change no owner. Reads only the named locks' roots and ovals (the masks in full, as `parts`);
    False whenever unsure (a lock gone, excluded, unrecorded, another scalp): the edit then splits as before."""
    ga = _ga()
    if frozen.findGlobalAttrib(ATTR_INPUTS) is None or frozen.findPointAttrib(ATTR_REACH) is None:
        return False
    old = json.loads(frozen.attribValue(ATTR_INPUTS) or "{}")
    if not named or any(str(lid) not in old for lid in named):
        return False
    for lid in named:
        lk = data.lock(lid)
        if lk is None or lk.excluded:
            return False
    spines = ga._cooked(node, ga.NODE_SPINES)
    scalp = ga._cooked(node, ga.NODE_SCALP_FINE)
    has_group = scalp.findPointAttrib(config.ATTR_GROUP) is not None
    sinfo = ga._scalp_info(node, scalp, has_group)
    centroids = sinfo["centroids"]
    if frozen.intrinsicValue("pointcount") != len(centroids) or not ga._same_scalp(frozen, centroids):
        return False
    roots, frames = {}, {}
    ids = spines.primIntAttribValues(config.ATTR_LOCK_ID)
    for i, lid in enumerate(ids):
        if lid in named:
            prim = spines.prim(i)
            roots[lid] = tuple(prim.attribValue("root"))
            frames[lid] = ga._root_frame(spines, prim)
    if set(roots) != set(named):
        return False
    roots, normals = ga._roots_on_skin(roots, centroids, scalp, with_normals=True)
    uc = max(float(node.evalParm("unit_cm")), 1e-6)
    parts_of = {}
    for lid in named:      # everything but the mask first: a Width or a root move ends here, before the masks are read
        w, d, axis, tan = frames[lid]
        oval = logic.root_oval(axis, tan, normals[lid], 0.0, w, d)
        s = data.resolve(lid)
        cm = logic.territory_spread_cm(float(s.get("spread_cm", config.TERRITORY_SPREAD_CM)))
        parts_of[lid] = (roots[lid], oval, data.lock(lid).group if has_group else "", None if cm is None else cm / uc,
                         logic.territory_takes(float(s.get("territory_take", 0.0))), data.territory_strength(lid))
        head = lock_key(*parts_of[lid], "")
        if not old[str(lid)].startswith(head[:-len("'')")]):
            return False
    mask = masks_by_prim(node, data, scalp, sinfo["vt"], len(centroids), frozen)
    for lid in named:
        m = mask.get(lid)
        key = lock_key(*parts_of[lid], _digest_kept(("mask", node.sessionId(), lid), m) if m is not None else "")
        if key != old[str(lid)]:
            return False
    return True


def update(node, data: model.GroomData, changed, full: bool = False) -> dict:
    """The Territory split after an edit (note 30's local update by the new rule). `changed`: the locks named by the
    edit, or model.ALL_LOCKS. A full split when asked, when the split has no reach lists yet or lies on another scalp;
    else only the prims a changed lock reaches now or reached before. Nothing when there is no split, or it was made by
    a rule before the one a bake keeps (Update regions is the way). A pending bake (`data.territory_bake`) runs first.
    Call inside the edit's undo group; writes regions and data. Returns {"mode", "points", "s", ...}."""
    ga = _ga()
    t0 = time.perf_counter()
    parm = node.parm(ga.PARM_REGIONS)
    frozen = parm.evalAsGeometry() if parm is not None else None
    has = frozen is not None and bool(frozen.intrinsicValue("pointcount"))
    out: dict = {}
    if data.territory_bake:
        if has:
            out["bake"] = bake(node, data, frozen)
            frozen = parm.evalAsGeometry()
        else:
            data.territory_bake = False
    if not has and not full:
        return {"mode": "none", "points": 0, "s": 0.0, **out}
    if not has:
        # the first split (Update regions, Detect's first, a scalp-only groom's first drawn lock, t151): a full split
        # from nothing. Returning "none" here left a fresh node with no split at all (accept_v03
        # scalp_only_first_draw_splits: 0 skin prims, every strand grown by one lock)
        frozen = None
    rule = ga.region_rule(frozen) if frozen is not None else config.REGION_RULE
    if rule < config.REGION_RULE and not full:
        return {"mode": "none", "points": 0, "s": round(time.perf_counter() - t0, 3), **out}
    sid = node.sessionId() if hasattr(node, "sessionId") else id(node)
    if (not full and changed != model.ALL_LOCKS and changed and frozen is not None and "bake" not in out
            and keys_hold(node, data, set(changed), frozen)):
        # t169 round 2: no named lock's key changed (a twist off the root, a handle along the lock, a section past the
        # root): the rule changes no owner, so nothing is split; their owner_dist is measured with the next split that
        # names them (`_DIST_BEHIND`)
        _DIST_BEHIND.setdefault(sid, set()).update(int(x) for x in changed)
        return {"mode": "same", "points": 0, "s": round(time.perf_counter() - t0, 3), "locks": [],
                "named": sorted(changed), "guard": True, **out}
    if changed != model.ALL_LOCKS and changed is not None and _DIST_BEHIND.get(sid):
        changed = set(changed) | {lid for lid in _DIST_BEHIND[sid] if data.lock(lid) is not None}
    _DIST_BEHIND.pop(sid, None)
    p = parts(node, data, frozen)
    n = len(p["centroids"])
    old_keys = (json.loads(frozen.attribValue(ATTR_INPUTS) or "{}")
                if frozen is not None and frozen.findGlobalAttrib(ATTR_INPUTS) else None)
    local = (not full and changed != model.ALL_LOCKS and old_keys is not None and frozen.findPointAttrib(ATTR_REACH)
             and frozen.intrinsicValue("pointcount") == n and ga._same_scalp(frozen, p["centroids"]))
    t1 = time.perf_counter()
    if local:
        old_keys = {int(k): v for k, v in old_keys.items()}
        ch = changed_locks(changed, old_keys, p["keys"])
        # the rule reads a lock only through its key: a named lock whose key is the same (a handle along the lock)
        # changes no owner; it is still named for its owner_dist
        rule_ch = {lid for lid in ch if old_keys.get(lid) != p["keys"].get(lid)}
        if rule_ch:
            old_lists = frozen.pointIntListAttribValues(ATTR_REACH)
            oval_only = oval_changes(rule_ch, old_keys, p["keys"])
            idx, own, lists, w, dv = logic.territory_update(
                p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"], p["spread"],
                p["adjacency"], old_lists, rule_ch, p["take"], p["strength"], p["mask"], with_weights=True,
                oval_only=oval_only, divide=p["divide"], with_divs=True,
                before=inputs_before(rule_ch, old_keys, p["keys"], skip=oval_only))
        else:
            idx, own, lists, w, dv = [], [], [], [], []
        t2 = time.perf_counter()
        # t169: no key changed (a twist, a section width, a handle along a lock whose mesh stays): when the named locks'
        # owner_dist comes out as stored too, the split is left as it is (a write and every node reading it, ~0.1 s)
        wrote = _write_local(node, data, p, frozen, idx, own, lists, w, ch, dv,
                             skip_same=not rule_ch and "bake" not in out)
        out.update(mode="local" if wrote else "same", points=len(idx), locks=sorted(rule_ch),
                   named=sorted(ch - rule_ch))
    else:
        reach = logic.territory_reach(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                      p["spread"], p["adjacency"])
        lists = logic.territory_reach_lists(reach, n)
        own, w, dv = logic.territory_owners(p["centroids"], p["prim_groups"], p["roots"], p["radii"],
                                            p["groups_of"], reach, p["take"], p["strength"], p["mask"],
                                            divide=p["divide"], with_divs=True)
        t2 = time.perf_counter()
        _write_full(node, data, p, frozen, own, lists, w, dv)
        out.update(mode="full", points=n)
    out["s"] = round(time.perf_counter() - t0, 3)
    out["phases"] = {**p["times"], "parts": round(t1 - t0, 4), "rule": round(t2 - t1, 4),
                     "write": round(time.perf_counter() - t2, 4)}
    refresh_view(node)
    return out


def _owner_dists(node, owners_at: dict[int, list[int]], old: dict[int, dict], measure: set[int]) -> dict:
    """owner_dist (how high each owner's hair mesh lies over the prim, the panel's "thin under floating mesh") for the
    points in `owners_at`: an owner's old value where it had one and is not in `measure`, else measured now
    (`region_mesh` cooked for those locks only)."""
    ga = _ga()
    need = {lid for i, own in owners_at.items() for lid in own if lid in measure or lid not in old.get(i, {})}
    got = {}
    if need:
        mn = _measure(node, need)
        if mn is not None:
            pts = sorted(owners_at)
            sub = mn.take(pts)
            vals = ga.owner_dists([[lid for lid in owners_at[i]] for i in pts], sub)
            got = {i: dict(zip(owners_at[i], v)) for i, v in zip(pts, vals)}
    out = {}
    for i, own in owners_at.items():
        o, g = old.get(i, {}), got.get(i, {})
        out[i] = [float(g[lid]) if (lid in measure or lid not in o) and lid in g else float(o.get(lid, -1.0))
                  for lid in own]
    return out


def _measure(node, lock_ids: set[int]):
    """`region_mesh` for these locks only, as one logic.MeshNear (None on an HDA without it)."""
    ga = _ga()
    inner = ga._inner(node, ga.NODE_REGION_MESH)
    parm = node.parm(ga.PARM_REGION_MESH_IDS)
    if inner is None:
        return None
    if parm is None:
        inner.cook()
        return ga._mesh_near(inner.geometry())
    with hou.undos.disabler():
        parm.set(" ".join(str(i) for i in sorted(lock_ids)))
    try:
        inner.cook()
        return ga._mesh_near(inner.geometry())
    finally:
        with hou.undos.disabler():
            parm.set("")


def _common(node, data, p, frozen) -> None:
    ga = _ga()
    uc = max(float(node.evalParm("unit_cm")), 1e-6)
    whorl = logic.whorls(p["roots"], config.WHORL_RADIUS_CM / uc, config.WHORL_MIN_LOCKS)
    frozen.setGlobalAttribValue(ga.ATTR_REGION_RULE, config.REGION_RULE)
    frozen.setGlobalAttribValue(ga.ATTR_WHORL_LOCKS, sorted(whorl))
    frozen.setGlobalAttribValue(ga.ATTR_WHORL_CENTRES, [v for lid in sorted(whorl) for v in whorl[lid]])
    for name, val in ((ga.ATTR_REGION_TOKEN, uuid.uuid4().hex),
                      (ATTR_INPUTS, json.dumps({str(k): v for k, v in sorted(p["keys"].items())}))):
        if frozen.findGlobalAttrib(name) is None:
            frozen.addAttrib(hou.attribType.Global, name, "")
        frozen.setGlobalAttribValue(name, val)
    oval = oval_locks(p["spread"])
    if oval or frozen.findGlobalAttrib(ATTR_OVAL) is not None:
        if frozen.findGlobalAttrib(ATTR_OVAL) is None:
            frozen.addArrayAttrib(hou.attribType.Global, ATTR_OVAL, hou.attribData.Int)
            frozen.addArrayAttrib(hou.attribType.Global, ATTR_OVAL_FRAMES, hou.attribData.Float)
        if frozen.findGlobalAttrib(ATTR_OVAL_TAKE) is None:
            frozen.addArrayAttrib(hou.attribType.Global, ATTR_OVAL_TAKE, hou.attribData.Int)
        frozen.setGlobalAttribValue(ATTR_OVAL, oval)
        frozen.setGlobalAttribValue(ATTR_OVAL_TAKE, sorted(int(i) for i in p["take"]))
        frozen.setGlobalAttribValue(ATTR_OVAL_FRAMES, oval_frames(oval, p["roots"], p["radii"]))
    take = sorted(int(i) for i in p["take"] if i in p["roots"])
    if take or frozen.findGlobalAttrib(ATTR_TAKE_FRAMES) is not None:
        # t168 (the lead, for the user, 2026-12-09): the Exclusive locks' root ovals, whatever their Root spread, so
        # the loop keeps every root of the other locks of their group out of them (not only skin prims by centre)
        for name, kind in ((ATTR_OVAL_TAKE, hou.attribData.Int), (ATTR_TAKE_FRAMES, hou.attribData.Float)):
            if frozen.findGlobalAttrib(name) is None:
                frozen.addArrayAttrib(hou.attribType.Global, name, kind)
        frozen.setGlobalAttribValue(ATTR_OVAL_TAKE, take)
        frozen.setGlobalAttribValue(ATTR_TAKE_FRAMES, oval_frames(take, p["roots"], p["radii"]))
    data.clear_stale()
    data.pending_split(take=True)
    node.parm(ga.PARM_REGIONS).set(frozen)
    grooming_store.store(node, data)     # t169: the same text is not set again (it recooked the spines)


def _set_divs(frozen, rows, divs, arrays: dict) -> None:
    """`owner_div` per point of `rows`: what each owner's density is divided by there ([] = the weights / owner count
    say it, as before). Added only once some prim has one: a split of baked locks alone stays without it. The values
    go into `arrays` ({name: per row a list}) for the caller's one `set_point_arrays`."""
    ga = _ga()
    has = frozen.findPointAttrib(ga.ATTR_OWNER_DIV) is not None
    if not has and not any(divs):
        return
    if not has:
        frozen.addArrayAttrib(hou.attribType.Point, ga.ATTR_OWNER_DIV, hou.attribData.Float)
    arrays[ga.ATTR_OWNER_DIV] = [[float(x) for x in dv] for dv in divs]


def _write_local(node, data, p, frozen, idx, owners, lists, weights, changed, divs=(), skip_same: bool = False) -> bool:
    """The local split's write. `skip_same` (no owner changes): nothing is written when every owner_dist measured
    again is the stored value and the stored inputs are these; returns whether it wrote."""
    ga = _ga()
    all_own = frozen.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS)       # read in bulk, not a point at a time
    has_d = frozen.findPointAttrib(ga.ATTR_OWNER_DIST) is not None
    all_d = frozen.pointFloatListAttribValues(ga.ATTR_OWNER_DIST) if has_d else ()
    old_d = {}
    if has_d:
        for i in idx:
            old_d[i] = dict(zip(all_own[i], all_d[i]))
    # owner_dist: kept for owners that stay, measured for new owners and for the changed locks (their mesh may move)
    # wherever they own skin now; a changed lock's other points (outside idx) too
    at = {i: own for i, own in zip(idx, owners)}
    more = []
    if has_d and changed:
        inside = set(idx)
        more = [i for i, own in enumerate(all_own) if i not in inside and not changed.isdisjoint(own)]
        for i in more:
            at[i] = list(all_own[i])
            old_d[i] = dict(zip(at[i], all_d[i]))
    dists = _owner_dists(node, at, old_d, set(changed)) if has_d else {}
    if (skip_same and not idx and all(dists.get(i) == list(all_d[i]) for i in more)
            and frozen.findGlobalAttrib(ATTR_INPUTS) is not None
            and frozen.attribValue(ATTR_INPUTS) == json.dumps({str(k): v for k, v in sorted(p["keys"].items())})):
        return False
    frozen = hou.Geometry(frozen)
    has_w = frozen.findPointAttrib(ga.ATTR_OWNER_WEIGHT) is not None
    if not has_w and any(weights):
        frozen.addArrayAttrib(hou.attribType.Point, ga.ATTR_OWNER_WEIGHT, hou.attribData.Float)
        has_w = True
    if idx:
        # the single owner in bulk, the arrays in one go (`set_point_arrays`): a call a point cost seconds when an
        # edit reached the whole scalp (a baked lock's Spread has no limit)
        single = list(frozen.pointIntAttribValues(config.ATTR_LOCK_OWNER))
        for i, own in zip(idx, owners):
            single[i] = own[0] if own else config.NO_OWNER
        frozen.setPointIntAttribValues(config.ATTR_LOCK_OWNER, single)
    rows = list(idx)
    arrays = {ga.ATTR_LOCK_OWNERS: [list(own) for own in owners], ATTR_REACH: [list(ls) for ls in lists]}
    if has_w:
        arrays[ga.ATTR_OWNER_WEIGHT] = [[float(x) for x in w] for w in weights]
    _set_divs(frozen, rows, list(divs) or [[] for _ in idx], arrays)
    ga.set_point_arrays(frozen, arrays, rows)
    drows = [i for i in rows + more if i in dists]
    if drows:
        ga.set_point_arrays(frozen, {ga.ATTR_OWNER_DIST: [dists[i] for i in drows]}, drows)
    _common(node, data, p, frozen)
    return True


def _write_full(node, data, p, old, owners, lists, weights, divs=()) -> None:
    """A new frozen split: owners, reach lists, weights where some prim has them, owner_dist measured for every lock
    (`region_mesh` in full), whorls, the scalp record; a bake's tables carried while the scalp is the same."""
    ga = _ga()
    from apps.houdini import grooming_scalp
    centroids = p["centroids"]
    mn = _measure(node, set())       # every lock: owner_dist of a whole new split
    frozen = ga._new_frozen(centroids, owners, mn if mn is not None else logic.MeshNear.from_lists([[]] * len(owners)))
    frozen.addArrayAttrib(hou.attribType.Point, ATTR_REACH, hou.attribData.Int)
    arrays = {ATTR_REACH: [list(ls) for ls in lists]}
    if any(weights):
        frozen.addArrayAttrib(hou.attribType.Point, ga.ATTR_OWNER_WEIGHT, hou.attribData.Float)
        arrays[ga.ATTR_OWNER_WEIGHT] = [[float(x) for x in w] if w else [] for w in weights]
    _set_divs(frozen, range(len(owners)), list(divs) or [[] for _ in owners], arrays)
    ga.set_point_arrays(frozen, arrays)       # one go: a call a point was 0.4 s of Helen's Update regions
    if old is not None and old.intrinsicValue("pointcount") == len(owners) and ga._same_scalp(old, centroids):
        _carry_bake(old, frozen)
    grooming_scalp.record(node, frozen)
    _common(node, data, p, frozen)


def _carry_bake(src, dst) -> None:
    if src.findPointAttrib(ATTR_BAKED) is None:
        return
    dst.addArrayAttrib(hou.attribType.Point, ATTR_BAKED, hou.attribData.Int)
    ids = src.pointIntListAttribValues(ATTR_BAKED)
    ws = src.pointFloatListAttribValues(ATTR_BAKED_W) if src.findPointAttrib(ATTR_BAKED_W) else None
    arrays = {ATTR_BAKED: [list(x) for x in ids]}
    if ws is not None:
        dst.addArrayAttrib(hou.attribType.Point, ATTR_BAKED_W, hou.attribData.Float)
        arrays[ATTR_BAKED_W] = [list(w) if own else [] for own, w in zip(ids, ws)]
    _ga().set_point_arrays(dst, arrays)
    for name in (ATTR_BAKED_LAYERS, ATTR_BAKED_TOKEN):
        if src.findGlobalAttrib(name) is not None:
            if dst.findGlobalAttrib(name) is None:
                dst.addAttrib(hou.attribType.Global, name, "")
            dst.setGlobalAttribValue(name, src.attribValue(name))


# ---------------------------------------------------------------------------
# bake of an older scene's split
# ---------------------------------------------------------------------------

def bake(node, data: model.GroomData, frozen) -> dict:
    """Keep the stored split (schema 10, the user's pick 2026-12-08): per lock a Territory layer with one paint layer
    (`GroomData.bake_territory`, Spread no limit), its values the lock's share of the prims round each scalp point
    (`logic.territory_bake` on the stored owners), the split's per-prim owners kept for the rule (`territory_baked`).
    The stored owners are not touched: outputs 0 and 1 stay the same. Adds the reach lists and the inputs record, so
    the next edit updates locally; a split of the rule before the bake's (`config.REGION_RULE_BAKED`) keeps its older
    rule (still out of date). Call inside the caller's undo group. Returns {"locks", "differ", "s"}: `differ`, prims
    whose owners (as sets) differ from what the rule now gives (oval cells an older split did not give its lock)."""
    np = _np()
    ga = _ga()
    from apps.houdini import grooming_masks
    t0 = time.perf_counter()
    scalp = ga._cooked(node, ga.NODE_SCALP_FINE)
    has_group = scalp.findPointAttrib(config.ATTR_GROUP) is not None
    sinfo = ga._scalp_info(node, scalp, has_group)
    n = len(sinfo["centroids"])
    same = frozen.intrinsicValue("pointcount") == n and ga._same_scalp(frozen, sinfo["centroids"])
    if same:
        owners = [list(o) for o in frozen.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS)]
        weights = (frozen.pointFloatListAttribValues(ga.ATTR_OWNER_WEIGHT)
                   if frozen.findPointAttrib(ga.ATTR_OWNER_WEIGHT) is not None else None)
        new = hou.Geometry(frozen)
    else:   # a split carried to this scalp by the cook (W2C): bake what the network grows, as a split on this scalp
        regions = ga._cooked(node, ga.NODE_SCALP_REGIONS)
        owners = [list(o) for o in regions.primIntListAttribValues(ga.ATTR_LOCK_OWNERS)]
        weights = regions.primFloatListAttribValues("owner_w") if regions.findPrimAttrib("owner_w") else None
        dists = (regions.primFloatListAttribValues(ga.ATTR_OWNER_DIST)
                 if regions.findPrimAttrib(ga.ATTR_OWNER_DIST) else None)
        new = ga._new_frozen(sinfo["centroids"], owners, logic.MeshNear.from_lists([[]] * n))
        for k in (ga.ATTR_REGION_RULE,):
            new.setGlobalAttribValue(k, ga.region_rule(frozen))
        arrays = {}
        if dists is not None:
            arrays[ga.ATTR_OWNER_DIST] = [list(d) for d in dists]
        if weights is not None and any(len(w) for w in weights):
            new.addArrayAttrib(hou.attribType.Point, ga.ATTR_OWNER_WEIGHT, hou.attribData.Float)
            arrays[ga.ATTR_OWNER_WEIGHT] = [list(w) for w in weights]
        ga.set_point_arrays(new, arrays)
        from apps.houdini import grooming_scalp
        grooming_scalp.record(node, new)
    ids, ws, uneven = baked_tables(owners, weights)
    alive = {lk.id for lk in data.locks}
    # {lock id: paint layer id}, Spread no limit, for the locks the old split holds: a lock the edit running this
    # bake has just made (a drawn lock, the first edit after opening the scene) is not in it and keeps the rule
    made = data.bake_territory({lid for own in owners for lid in own})   # excluded locks own nothing: left out too
    # per lock its baked value per prim, then per scalp point (what the brush and the view show)
    per_lock = {lid: np.zeros(n, np.float64) for lid in made}
    for i, (own, w) in enumerate(zip(ids, ws)):
        for lid, x in zip(own, w):
            if lid in per_lock:
                per_lock[lid][i] = x
    vprim, vpoint = sinfo["vt"]
    md = grooming_masks.read_masks(node, scalp=scalp)
    npts = md.n
    record = {}
    for lid, pid in made.items():
        v = baked_point_values(np, per_lock[lid], vprim, vpoint, npts)
        md.v[pid] = v
        md.a[pid] = np.ones(npts, np.float32)
        record[str(pid)] = {"lock": int(lid), "digest": digest(md.v[pid], md.a[pid])}
    new.addArrayAttrib(hou.attribType.Point, ATTR_BAKED, hou.attribData.Int)
    arrays = {ATTR_BAKED: [list(own) for own in ids]}
    if uneven:
        new.addArrayAttrib(hou.attribType.Point, ATTR_BAKED_W, hou.attribData.Float)
        arrays[ATTR_BAKED_W] = [list(w) if own else [] for own, w in zip(ids, ws)]
    ga.set_point_arrays(new, arrays)
    for name, val in ((ATTR_BAKED_LAYERS, json.dumps(record)), (ATTR_BAKED_TOKEN, uuid.uuid4().hex)):
        if new.findGlobalAttrib(name) is None:
            new.addAttrib(hou.attribType.Global, name, "")
        new.setGlobalAttribValue(name, val)
    keep = [m.id for m in data.masks if m.kind in model.PAINT_KINDS]
    node.parm(config.MASK_PARM).set(grooming_masks.mask_geometry(node, md, keep, scalp=scalp))
    # the rule's view of it: reach lists and the inputs record, so the next edit updates locally
    p = parts(node, data, new, md)
    reach = logic.territory_reach(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                  p["spread"], p["adjacency"])
    lists = logic.territory_reach_lists(reach, n)
    new.addArrayAttrib(hou.attribType.Point, ATTR_REACH, hou.attribData.Int)
    ga.set_point_arrays(new, {ATTR_REACH: [list(ls) for ls in lists]})
    rule_own, _w = logic.territory_owners(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                          reach, p["take"], p["strength"], p["mask"])
    differ = sum(1 for a, b in zip(owners, rule_own) if set(a) != set(b))
    if ga.region_rule(new) == config.REGION_RULE_BAKED:
        new.setGlobalAttribValue(ga.ATTR_REGION_RULE, config.REGION_RULE)
    if new.findGlobalAttrib(ATTR_INPUTS) is None:
        new.addAttrib(hou.attribType.Global, ATTR_INPUTS, "")
    # the old split's locks only: a lock the running edit has just made is then "changed" for the local update that
    # follows the bake, which gives it its skin (recorded, it was taken as split already and owned no prim)
    new.setGlobalAttribValue(ATTR_INPUTS, json.dumps({str(k): v for k, v in sorted(p["keys"].items()) if k in made}))
    if new.findGlobalAttrib(ga.ATTR_REGION_TOKEN) is None:
        new.addAttrib(hou.attribType.Global, ga.ATTR_REGION_TOKEN, "")
    new.setGlobalAttribValue(ga.ATTR_REGION_TOKEN, uuid.uuid4().hex)
    node.parm(ga.PARM_REGIONS).set(new)
    grooming_store.store(node, data)
    res = {"locks": len(made), "differ": differ, "s": round(time.perf_counter() - t0, 3), "alive": len(alive)}
    bake.last = res
    ga._status(f"{config.HDA_LABEL}: " + BAKE_TEXT.format(n=len(made)))
    refresh_view(node)
    return res


bake.last = {}


# ---------------------------------------------------------------------------
# Color by Root area (view only; "territory" in the code)
# ---------------------------------------------------------------------------

_VIEW: dict = {}   # node path -> its drawables


def view_geometry(node):
    """Color by Territory as one geometry in the node's space: the fine scalp, each prim coloured by who grows there
    (`overlay_colours`: grey none, the lock's colour, white shared), and every lock's root oval as a closed line in
    its colour, lifted off the skin."""
    ga = _ga()
    scalp = ga._cooked(node, ga.NODE_SCALP_FINE)
    regions = ga._cooked(node, ga.NODE_SCALP_REGIONS)
    owners = (regions.primIntListAttribValues(ga.ATTR_LOCK_OWNERS)
              if regions.findPrimAttrib(ga.ATTR_LOCK_OWNERS) is not None else [()] * len(scalp.iterPrims()))
    colours = {lid: tuple(ga.lock_color(lid)) for own in owners for lid in own}
    data = ga.read_data(node)
    p = parts(node, data)
    for lid in p["roots"]:
        colours.setdefault(lid, tuple(ga.lock_color(lid)))
    geo = hou.Geometry()
    geo.merge(scalp)
    cd = overlay_colours(owners, colours)
    if geo.findPrimAttrib("Cd") is None:
        geo.addAttrib(hou.attribType.Prim, "Cd", (0.0, 0.0, 0.0))
    if geo.findPointAttrib("Cd") is not None:
        geo.findPointAttrib("Cd").destroy()
    if len(cd) == len(geo.iterPrims()):
        geo.setPrimFloatAttribValues("Cd", [c for rgb in cd for c in rgb])
    uc = max(float(node.evalParm("unit_cm")), 1e-6)
    lift = config.TERRITORY_OVAL_LIFT_CM / uc
    for lid in sorted(p["roots"]):
        ring = oval_ring(p["roots"][lid], p["radii"][lid], p["normals"].get(lid, (0.0, 1.0, 0.0)), lift=lift)
        poly = geo.createPolygon(is_closed=False)
        for q in ring:
            pt = geo.createPoint()
            pt.setPosition(q)
            poly.addVertex(pt)
        poly.setAttribValue("Cd", colours.get(lid, (1.0, 1.0, 1.0)))
    return geo


def set_view(node, on: bool) -> bool:
    """Color by Territory over the groom in every Scene Viewer (the user's pick D, from mockup C): skin coloured by
    territory, the root ovals outlined. View only: no output, parm or undo step. Call again after an edit to follow it.
    False without a UI."""
    for d in _VIEW.pop(node.path(), []):
        try:
            d.show(False)
            d.enable(False)
        except hou.Error:
            pass
    if not on or not hou.isUIAvailable():
        return False
    geo = view_geometry(node)
    parent = node.parent()
    xform = parent.worldTransform() if hasattr(parent, "worldTransform") else hou.hmath.identityTransform()
    made = []
    for k, pane in enumerate(p for p in hou.ui.paneTabs() if p.type() == hou.paneTabType.SceneViewer):
        d = hou.SimpleDrawable(pane, hou.Geometry(geo), f"mono_grooming_territory_{k}")
        d.setDisplayMode(hou.drawableDisplayMode.CurrentViewportMode)
        d.setTransform(xform)
        d.enable(True)
        d.show(True)
        made.append(d)
    _VIEW[node.path()] = made
    return True


def view_on(node) -> bool:
    return bool(_VIEW.get(node.path()))


def view_wanted(node) -> bool:
    """The node's Color by is Territory (`config.COLOR_BY` item "territory")."""
    parm = node.parm("color_by")
    return (parm is not None and "territory" in config.COLOR_BY
            and parm.eval() == config.COLOR_BY.index("territory"))


def refresh_view(node) -> None:
    """After the split changed: draw Color by Territory again while the node shows it (and a UI is up). Never fails
    the edit."""
    try:
        if hou is not None and hou.isUIAvailable() and (view_on(node) or view_wanted(node)):
            set_view(node, view_wanted(node))
    except Exception:  # noqa: BLE001  (a view must not undo a split)
        pass
