"""
The scalp under a groom changing (v0.3 W2 phase B part 2c, notes 33 / 36 / 37 of docs/plans/grooming_v0_3.md), hou side.
`tools/fx/grooming/scalp.py` holds the rules (numpy); this module reads and writes the node.

- Update regions records the input scalp (`record`: detail `scalp_sig` / `scalp_digest`, the fine grid's digest
  `fine_digest`, and each frozen point's `uv`, the uv of its fine prim). A split made before has none of them and
  is read as before.
- `cook_frozen` (the HDA's "frozen_regions" Python SOP): while the fine scalp is the one the split was made on, the
  split as stored (the groom byte for byte as before). On another grid (another Region subdivisions or smoothing, a
  new scalp) each frozen point is put on the new grid at its own uv when both share one (`grooming_masks.scalp_map`),
  so `region_prims` reads the split back by position there; without a shared uv the split is read by the closest
  position (as before). Nothing is split again: the owners are the stored ones.
- `scalp_change` is the panel's line; `set_grid` the panel's Scalp grid (level and smoothing, one undo step);
  `fit_to_new_scalp` the move / turn / scale of the old scalp onto the new one applied to drawn locks, edits, masks and
  the stored split (one undo step).
"""

from __future__ import annotations

from typing import Any

try:
    import hou
except ImportError:
    hou = None  # type: ignore[assignment]

from apps.houdini import grooming_masks as gm
from tools.fx.grooming import config, model
from tools.fx.grooming import lock_curve
from tools.fx.grooming import scalp as sc

PARM_REGIONS = "regions"
PARM_LEVEL = "region_subdiv"
PARM_METHOD = "region_subdiv_method"     # note 36: 0 bilinear (today's, a scene saved before), 1 Catmull-Clark
ATTR_SIG = "scalp_sig"                   # detail float array: the input scalp at Update regions (scalp.sig_to_list)
ATTR_SIG_DIGEST = "scalp_digest"         # detail string: its points' digest
ATTR_FINE_DIGEST = "fine_digest"         # detail string: the fine scalp's points' digest the split was made on
ATTR_UV = "uv"                           # frozen point: the uv of its fine prim
UNDO_PREFIX = "MONO Grooming: "


def _np():
    import numpy as np
    return np


def _P(geo):
    np = _np()
    return np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)


def prim_uvs(geo):
    """uv per prim of a polygon geometry (the mean of its vertices' uv, so a prim on a uv seam keeps its own side),
    (n, 3) float32; None without uv."""
    np = _np()
    n = geo.intrinsicValue("primitivecount")
    vprim, vpoint = gm._vertex_tables(geo)
    if geo.findVertexAttrib("uv") is not None:
        raw = np.frombuffer(geo.vertexFloatAttribValuesAsString("uv"), np.float32).reshape(len(vprim), -1)
    elif geo.findPointAttrib("uv") is not None:
        raw = np.frombuffer(geo.pointFloatAttribValuesAsString("uv"), np.float32).reshape(-1, geo.findPointAttrib("uv").size())[vpoint]
    else:
        return None
    cnt = np.maximum(np.bincount(vprim, minlength=n), 1)
    out = np.zeros((n, 3), np.float32)
    for k in range(min(raw.shape[1], 3)):
        out[:, k] = np.bincount(vprim, weights=raw[:, k], minlength=n) / cnt
    return out


def _in_scalp(node):
    inner = node.node("IN_SCALP")
    return inner.geometry() if inner is not None else None


def _fine(node):
    return node.node(gm.NODE_SCALP_FINE).geometry()


def record(node, frozen, fine=None) -> None:
    """Update regions: what the split is made on, on the frozen geometry (before it is stored). One frozen point a fine
    prim, in prim order (split_regions makes them so)."""
    fine = fine if fine is not None else _fine(node)
    src = _in_scalp(node)
    if src is not None:
        sig = sc.signature(_P(src), src.intrinsicValue("primitivecount"))
        frozen.addArrayAttrib(hou.attribType.Global, ATTR_SIG, hou.attribData.Float)
        frozen.setGlobalAttribValue(ATTR_SIG, sc.sig_to_list(sig))
        frozen.addAttrib(hou.attribType.Global, ATTR_SIG_DIGEST, "")
        frozen.setGlobalAttribValue(ATTR_SIG_DIGEST, sig["digest"])
    frozen.addAttrib(hou.attribType.Global, ATTR_FINE_DIGEST, "")
    frozen.setGlobalAttribValue(ATTR_FINE_DIGEST, sc.p_digest(_P(fine)))
    uv = prim_uvs(fine)
    if uv is not None and len(uv) == frozen.intrinsicValue("pointcount"):
        frozen.addAttrib(hou.attribType.Point, ATTR_UV, (0.0, 0.0, 0.0))
        frozen.setPointFloatAttribValuesFromString(ATTR_UV, uv.tobytes())


def _detail(geo, name: str, default=None):
    if geo is None or geo.findGlobalAttrib(name) is None:
        return default
    return geo.attribValue(name)


def frozen_map(node, frozen, fine) -> tuple[Any, str, float] | None:
    """(new positions of the frozen points, "uv" | "position", far share) when the fine scalp is not the one the split
    was made on; None when it is (or the split carries no record: read as before). Positions None for "position"."""
    want = _detail(frozen, ATTR_FINE_DIGEST)
    np = _np()
    P = _P(fine)
    if not want:
        # a split from before the record: the same grid when it has a point a prim (read as before, byte for byte);
        # else another level, carried by the closest position
        if frozen.intrinsicValue("pointcount") == fine.intrinsicValue("primitivecount"):
            return None
    elif sc.p_digest(P) == want:
        return None
    unit = float(node.evalParm("unit_cm")) if node.parm("unit_cm") is not None else 1.0
    fP = _P(frozen)
    f_uv = None
    if frozen.findPointAttrib(ATTR_UV) is not None:
        f_uv = np.frombuffer(frozen.pointFloatAttribValuesAsString(ATTR_UV), np.float32).reshape(-1, 3)
    # a frozen point is its fine prim's centre with that prim's uv: matched against the new grid's prim centres and
    # prim uvs, so a scalp of the same layout moved / scaled puts each point on its own prim's centre (matched against
    # the grid's points it fell half a cell off, and the carry gave each lock its neighbours' prims too: t121 m37)
    C = prim_centres(fine)
    src, by, far = gm.scalp_map(fP, f_uv, C.astype(np.float32), prim_uvs(fine), unit)
    if by != "uv":
        return None, by, far
    src_geo = _in_scalp(node)
    if src_geo is not None and _detail(frozen, ATTR_SIG_DIGEST) == sc.p_digest(_P(src_geo)):
        return fP.astype(np.float64), by, far     # the same scalp, another grid: the points are where they were
    places, _how = sc.carried_places(fP, C[src], cell_size(fine))
    return places, by, far


def cell_size(geo) -> float:
    """The grid's cell, sqrt(area / prims) in scene units (triangle fans). Not a median of prim sizes: half of Helen's
    fine prims are slivers by the ears."""
    np = _np()
    vprim, vpoint = gm._vertex_tables(geo)
    n = geo.intrinsicValue("primitivecount")
    if not len(vprim) or not n:
        return 0.0
    P = _P(geo).astype(np.float64)[vpoint]
    first = np.r_[True, vprim[1:] != vprim[:-1]]
    start = np.maximum.accumulate(np.where(first, np.arange(len(vprim)), 0))
    nxt = np.r_[vprim[1:] == vprim[:-1], False]
    i = np.nonzero(nxt & ~first)[0]
    area = 0.5 * np.linalg.norm(np.cross(P[i] - P[start[i]], P[i + 1] - P[start[i]]), axis=1).sum()
    return float(np.sqrt(area / n))


def prim_centres(geo):
    """Per prim the mean of its points, (n, 3) float64."""
    np = _np()
    n = geo.intrinsicValue("primitivecount")
    P = _P(geo).astype(np.float64)
    vprim, vpoint = gm._vertex_tables(geo)
    cnt = np.maximum(np.bincount(vprim, minlength=n), 1)
    return np.stack([np.bincount(vprim, weights=P[vpoint, k], minlength=n) for k in range(3)], axis=1) / cnt[:, None]


def carry_owners(old_at, owners, dists, new_centres, weights=None):
    """Pure but for the point lookup: the stored split read onto another grid. Each old frozen point (`old_at`, its place
    on the new grid) gives its owners to the new prim whose centre is nearest it, and each new prim also takes the
    owners of the old point nearest its centre (so a finer grid leaves no prim without them). A coarser grid keeps
    every lock: one prim then holds the owners of all the old prims it covers (read by the closest centre alone, 19 of
    Helen's 61 locks lost all their skin going from level 2 to 1). Owners in order: the nearest old point's first, then
    the others by how many old points gave them. Returns (owners, owner_dist) per new prim; with `weights` (note 49
    Overlap: the frozen `owner_weight` lists) also the weights, each owner's from the old point it came by, and []
    where the old point had none (an owner without a weight there: [] for the prim, owners share evenly)."""
    np = _np()
    n_new = len(new_centres)
    to_new = gm._nearest(np.asarray(old_at, np.float32), np.asarray(new_centres, np.float32))
    from_old = gm._nearest(np.asarray(new_centres, np.float32), np.asarray(old_at, np.float32))
    gave: list[dict[int, list]] = [dict() for _ in range(n_new)]
    def _w(i):
        w = list(weights[i]) if weights is not None else []
        return w if len(w) == len(owners[i]) else [None] * len(owners[i])

    for i, j in enumerate(to_new):
        g = gave[int(j)]
        for o, d, w in zip(owners[i], dists[i] if dists is not None else [-1.0] * len(owners[i]), _w(i)):
            r = g.setdefault(int(o), [0, float(d), w])
            r[0] += 1
    out_o, out_d, out_w = [], [], []
    for j in range(n_new):
        k = int(from_old[j])
        first = [int(o) for o in owners[k]]
        dk = list(dists[k]) if dists is not None else [-1.0] * len(first)
        rest = sorted((o for o in gave[j] if o not in first), key=lambda o: (-gave[j][o][0], o))
        out_o.append(first + rest)
        out_d.append([float(d) for d in dk] + [gave[j][o][1] for o in rest])
        if weights is not None:
            ws = _w(k) + [gave[j][o][2] for o in rest]
            out_w.append([] if any(w is None for w in ws) else [float(w) for w in ws])
    if weights is not None:
        return out_o, out_d, out_w
    return out_o, out_d


_CARRIED: dict[tuple, Any] = {}      # (stored split digest, fine digest) -> the split carried onto that grid; the last few


def _carried(node, frozen, fine, got):
    np = _np()
    key = (sc.p_digest(_P(frozen)), _detail(frozen, ATTR_FINE_DIGEST), sc.p_digest(_P(fine)),
           frozen.intrinsicValue("pointcount"), got[1])
    hit = _CARRIED.get(key)
    if hit is not None:
        return hit
    old_at = got[0] if got[0] is not None else _P(frozen)
    owners = frozen.pointIntListAttribValues("lock_owners") if hasattr(frozen, "pointIntListAttribValues") else \
        [p.intListAttribValue("lock_owners") for p in frozen.points()]
    has_d = frozen.findPointAttrib("owner_dist") is not None
    dists = (frozen.pointFloatListAttribValues("owner_dist") if hasattr(frozen, "pointFloatListAttribValues") else
             [p.floatListAttribValue("owner_dist") for p in frozen.points()]) if has_d else None
    centres = prim_centres(fine)
    has_w = frozen.findPointAttrib("owner_weight") is not None     # note 49 Overlap: only while a lock is in Overlap
    if has_w:
        wts = (frozen.pointFloatListAttribValues("owner_weight") if hasattr(frozen, "pointFloatListAttribValues") else
               [p.floatListAttribValue("owner_weight") for p in frozen.points()])
        own, dist, wout = carry_owners(old_at, owners, dists, centres, weights=wts)
    else:
        own, dist = carry_owners(old_at, owners, dists, centres)
    out = hou.Geometry(frozen)       # its details and attributes as they are, its points made again
    out.deletePoints(out.points())
    out.createPoints([tuple(float(v) for v in c) for c in centres])
    if out.findPointAttrib(config.ATTR_LOCK_OWNER) is None:
        out.addAttrib(hou.attribType.Point, config.ATTR_LOCK_OWNER, config.NO_OWNER)
    out.setPointIntAttribValues(config.ATTR_LOCK_OWNER, [o[0] if o else config.NO_OWNER for o in own])
    if out.findPointAttrib(ATTR_UV) is not None:
        out.findPointAttrib(ATTR_UV).destroy()
    for pt, o, d in zip(out.points(), own, dist):
        pt.setAttribValue("lock_owners", o)
        if has_d:
            pt.setAttribValue("owner_dist", d)
    if has_w:
        for pt, w in zip(out.points(), wout):
            pt.setAttribValue("owner_weight", w)
    # any other point attribute (whatever the split rule stores per point) comes from the old point nearest the new
    # prim's centre: the carry depends only on the owners, never on how they were computed
    skip = {"P", "Pw", "lock_owners", "owner_dist", "owner_weight", config.ATTR_LOCK_OWNER, ATTR_UV}
    others = [a for a in frozen.pointAttribs() if a.name() not in skip]
    if others:
        from_old = gm._nearest(np.asarray(centres, np.float32), np.asarray(old_at, np.float32))
        old_pts = frozen.points()
        for a in others:
            name = a.name()
            vals = [old_pts[int(k)].attribValue(name) for k in from_old]
            for pt, v in zip(out.points(), vals):
                pt.setAttribValue(name, v)
    out = out.freeze(read_only=True)
    while len(_CARRIED) >= 4:
        del _CARRIED[next(iter(_CARRIED))]
    _CARRIED[key] = out
    return out


def cook_frozen(sop) -> None:
    """Python SOP "frozen_regions" (input 0: SCALP_FINE): the stored split, carried onto another grid (`carry_owners`)."""
    geo = sop.geometry()
    geo.clear()
    node = sop.parent()
    frozen = node.parm(PARM_REGIONS).evalAsGeometry()
    if frozen is None:
        return
    try:
        fine = sop.inputs()[0].geometry()
    except (IndexError, AttributeError):
        fine = None
    got = frozen_map(node, frozen, fine) if fine is not None else None
    if got is None:
        geo.merge(frozen)
        return
    geo.merge(_carried(node, frozen, fine, got))


def grid_info(node) -> dict:
    """The panel's Scalp grid: {"level", "method", "levels", "methods", "points", "prims", "text"}."""
    level = int(node.evalParm(PARM_LEVEL)) if node.parm(PARM_LEVEL) is not None else 0
    p = node.parm(PARM_METHOD)
    method = sc.method_of(p.eval()) if p is not None else sc.METHODS[0]
    out = {"level": level, "method": method, "levels": list(sc.LEVELS), "methods": list(sc.METHODS) if p else
           [sc.METHODS[0]], "labels": dict(sc.METHOD_LABELS), "points": 0, "prims": 0}
    try:
        fine = _fine(node)
        out["points"] = fine.intrinsicValue("pointcount")
        out["prims"] = fine.intrinsicValue("primitivecount")
    except (hou.Error, AttributeError):
        pass
    out["text"] = sc.level_text(level, method, out["points"])
    return out


def set_grid(node, level: int | None = None, method: str | None = None) -> dict:
    """The fine scalp's level (Region subdivisions) and / or smoothing, one undo step. Masks and regions are carried to
    the new grid when read (nothing is rewritten). Returns grid_info + "message"."""
    if level is not None:
        level = int(level)
        if level not in sc.LEVELS:
            raise ValueError(f"level {level}: one of {list(sc.LEVELS)}")
    if method is not None:
        if method not in sc.METHODS:
            raise ValueError(f"method {method!r}: one of {list(sc.METHODS)}")
        if node.parm(PARM_METHOD) is None:
            raise ValueError("this node's build has no scalp smoothing choice")
    with hou.undos.group(UNDO_PREFIX + "Scalp grid"):
        if level is not None and int(node.evalParm(PARM_LEVEL)) != level:
            node.parm(PARM_LEVEL).set(level)
        if method is not None and sc.method_of(node.parm(PARM_METHOD).eval()) != method:
            node.parm(PARM_METHOD).set(sc.METHODS.index(method))
    info = grid_info(node)
    notes = [info["text"]]
    md = gm.read_masks(node) if node.parm(config.MASK_PARM) is not None and \
        node.parm(config.MASK_PARM).evalAsGeometry() is not None else None
    if md is not None and md.moved:
        notes.append(md.moved_text())
    frozen = node.parm(PARM_REGIONS).evalAsGeometry()
    if frozen is not None and frozen.intrinsicValue("pointcount"):
        got = frozen_map(node, frozen, _fine(node))
        if got is not None:
            how = "by UV" if got[1] == "uv" else "by the closest position"
            notes.append(f"regions read on the new grid {how}: Update regions to split on it")
    info["message"] = "; ".join(notes)
    return info


def scalp_change(node) -> str:
    """The panel's one line when the input scalp is not the one Update regions saw (note 37), "" when it is (or the
    split has no record)."""
    parm = node.parm(PARM_REGIONS)
    frozen = parm.evalAsGeometry() if parm is not None else None
    if frozen is None or not frozen.intrinsicValue("pointcount"):
        return ""
    values = _detail(frozen, ATTR_SIG)
    if values is None:
        return ""
    old = sc.sig_from_list(values, _detail(frozen, ATTR_SIG_DIGEST, "") or "")
    src = _in_scalp(node)
    if src is None or old is None:
        return ""
    unit = float(node.evalParm("unit_cm")) if node.parm("unit_cm") is not None else 1.0
    new = sc.signature(_P(src), src.intrinsicValue("primitivecount"))
    diff = sc.compare(old, new, unit)
    if not diff["changed"]:
        return ""
    got = frozen_map(node, frozen, _fine(node))
    by, far = (got[1], got[2]) if got is not None else (None, 0.0)
    return sc.change_text(diff, by, far)


# ---------------------------------------------------------------------------
# Fit to the new scalp (note 37 step 3)
# ---------------------------------------------------------------------------

def scalp_fit(node) -> dict | None:
    """The move / turn / uniform scale from the scalp the split was made on to the input scalp: {"s", "R", "t", "rms_cm",
    "by"}. By the frozen points' uv on the new grid when both share one (turn included), else the box: centre and
    size, no turn ("by" "box"). None without a recorded split."""
    np = _np()
    frozen = node.parm(PARM_REGIONS).evalAsGeometry()
    if frozen is None or not frozen.intrinsicValue("pointcount") or _detail(frozen, ATTR_SIG) is None:
        return None
    fine = _fine(node)
    unit = float(node.evalParm("unit_cm")) if node.parm("unit_cm") is not None else 1.0
    fP = _P(frozen).astype(np.float64)
    got = frozen_map(node, frozen, fine)
    if got is not None and got[1] == "uv":
        s, R, t, rms = sc.fit(fP, got[0])
        return {"s": s, "R": R, "t": t, "rms_cm": rms * unit, "by": "uv"}
    old = sc.sig_from_list(_detail(frozen, ATTR_SIG))
    src = _in_scalp(node)
    new = sc.signature(_P(src), src.intrinsicValue("primitivecount"))
    c0 = (np.asarray(old["lo"]) + np.asarray(old["hi"])) / 2
    c1 = (np.asarray(new["lo"]) + np.asarray(new["hi"])) / 2
    d0 = float(np.linalg.norm(np.asarray(old["hi"]) - np.asarray(old["lo"])))
    d1 = float(np.linalg.norm(np.asarray(new["hi"]) - np.asarray(new["lo"])))
    s = d1 / d0 if d0 > 0 else 1.0
    return {"s": s, "R": np.eye(3), "t": c1 - s * c0, "rms_cm": float("nan"), "by": "box"}


def fit_data(data: model.GroomData, s: float, R, t) -> tuple[model.GroomData, dict]:
    """Pure: `data` with the move / turn / scale applied to what lives in scene space or scales with the scalp: a drawn
    lock's curve and curve as drawn (s R p + t), its width and depth (x s); an edit's handles (in the lock's root frame:
    x s, the frame turns with the mesh); each lock's detection root / length / direction, so the hair mesh brought at
    the same scale re-matches. Returns (new data, counts)."""
    np = _np()
    out = model.GroomData.from_json(data.to_json())
    got = {"drawn": 0, "edited": 0}
    Rm = np.asarray(R, float)
    for lk in out.locks:
        if lk.drawn:
            lk.curve = [[float(v) for v in sc.apply(s, Rm, t, p)] for p in lk.curve]
            lk.drawn_curve = [[float(v) for v in sc.apply(s, Rm, t, p)] for p in lk.drawn_curve]
            # t250: a Bezier lock's arms are offsets: turned and scaled, never moved
            lk.arms = lock_curve.transform_arms(lk.arms, lambda A: s * (A @ Rm.T))
            lk.drawn_arms = lock_curve.transform_arms(lk.drawn_arms, lambda A: s * (A @ Rm.T))
            lk.width_cm *= s
            lk.depth_cm *= s
            got["drawn"] += 1
        elif lk.spine:
            lk.spine = [[float(v) * s for v in p] for p in lk.spine]
            got["edited"] += 1
        lk.root = tuple(float(v) for v in sc.apply(s, Rm, t, lk.root))
        lk.length = float(lk.length) * s
        if lk.direction is not None:
            lk.direction = tuple(float(v) for v in Rm @ np.asarray(lk.direction, float))
    for orphan in out.orphans:
        if orphan.spine:
            orphan.spine = [[float(v) * s for v in p] for p in orphan.spine]
    return out, got


def fit_to_new_scalp(node) -> dict:
    """Note 37 step 3, one undo step: the move / turn / scale from the old scalp to the new one (`scalp_fit`) applied
    to drawn locks, lock edits, the painted masks' stored points and the stored split (its points and whorl centres),
    which then records the new scalp. The hair mesh is modelling's: the message asks for it at the same scale."""
    np = _np()
    fit = scalp_fit(node)
    if fit is None:
        raise ValueError("no Update regions recorded on this node: nothing to fit from")
    s, R, t = fit["s"], fit["R"], fit["t"]
    from apps.houdini import grooming_store
    data = grooming_store.read(node)
    new, got = fit_data(data, s, R, t)
    frozen = hou.Geometry(node.parm(PARM_REGIONS).evalAsGeometry())
    fP = sc.apply(s, R, t, _P(frozen).astype(np.float64)).astype(np.float32)
    frozen.setPointFloatAttribValuesFromString("P", fP.tobytes())
    if frozen.findGlobalAttrib("whorl_centres") is not None:
        wc = np.asarray(frozen.attribValue("whorl_centres"), float).reshape(-1, 3)
        if len(wc):
            frozen.setGlobalAttribValue("whorl_centres", [float(v) for v in sc.apply(s, R, t, wc).reshape(-1)])
    src = _in_scalp(node)
    if src is not None:
        sig = sc.signature(_P(src), src.intrinsicValue("primitivecount"))
        frozen.setGlobalAttribValue(ATTR_SIG, sc.sig_to_list(sig))
        frozen.setGlobalAttribValue(ATTR_SIG_DIGEST, sig["digest"])
    masks = None
    mparm = node.parm(config.MASK_PARM)
    stored = mparm.evalAsGeometry() if mparm is not None else None
    if stored is not None and stored.intrinsicValue("pointcount"):
        masks = hou.Geometry(stored)
        mP = sc.apply(s, R, t, _P(masks).astype(np.float64)).astype(np.float32)
        masks.setPointFloatAttribValuesFromString("P", mP.tobytes())
    new.mark_stale("fitted to a new scalp")
    with hou.undos.group(UNDO_PREFIX + "Fit to the new scalp"):
        grooming_store.store(node, new)
        if masks is not None:
            mparm.set(masks)
        # the split's points now lie where the old ones fall on the new scalp; its fine digest stays the old grid's, so
        # it is still carried to the new grid (by uv, or by the closest position from these fitted points) until
        # Update regions splits on it
        node.parm(PARM_REGIONS).set(frozen)
    turn = float(np.degrees(np.arccos(np.clip((np.trace(np.asarray(R)) - 1) / 2, -1, 1))))
    msg = (f"Fitted to the new scalp: x{s:.3f}" + (f", turned {turn:.1f} deg" if turn > 0.05 else "")
           + f"; {got['drawn']} drawn locks, {got['edited']} edits"
           + (", masks" if masks is not None else "") + " moved with it; ask modelling for the hair mesh at the same"
           " scale; then Update regions")
    return {"s": s, "turn_deg": turn, "by": fit["by"], "rms_cm": fit["rms_cm"], **got, "masks": masks is not None,
            "message": msg}


__all__ = ["record", "cook_frozen", "frozen_map", "grid_info", "set_grid", "scalp_change", "scalp_fit", "fit_data",
           "fit_to_new_scalp", "prim_uvs"]
