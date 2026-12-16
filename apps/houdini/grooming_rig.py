"""
The hair rig's network half (v0.4 W3, docs/plans/grooming_v0_4.md 5.3, block "W3 network + UI"), hou side.
`tools/fx/grooming/rig.py` holds the rules (names, freeze, re-place, roll, weights; no hou); this module reads the
node's geometry into them and writes what the HDA's rig nets and the panel need.

- `cook_skeleton` (the HDA's `rig_skel` Python SOP): the record the next publish would write (`rig.next_record` over
  the scene's copy `GroomData.rig` and the locks as they are now: frozen chains re-placed on the edited guides, new
  ones from their guides, gone ones at their last rest), as a KineFX skeleton: a point a bone (`name`, 3x3
  `transform` rows X, Y along the bone, Z; `P`), a two-point line parent -> child, parents first. Point `kind`
  (root / group / control / deform / end), `lock_id`, `gone`, `Cd` (the lock's colour; gone chains grey). Detail
  `rig_record` (the record as `rig.to_json`) and `rig_summary` (the pre-publish list as JSON) or `rig_error`.
- `cook_weights` (`rig_weights`, after Joint Capture Proximity and Capture Attribute Unpack): every rig-mesh point's
  weights replaced by its ring's (`rig.ring_weights`): the two deform bones around the ring, caps their ring's.
- `preview` / `review`: the same dry run for the panel (the pre-publish list), from the inner nodes.
- `rename_bones`: "Rename bones" on locks, one undo step (the scene's pending list, carried out by the next publish).
- `set_bones_overlay`: the viewport's Bones toggle, a drawable per Scene Viewer of `RIG_BONES_SHOW` (view only).

Where `c_hair_root.x` and the centre plane come from: the rest scalp's bounding box centre (`rig.scalp_place`).
The depth axis for the roll (P15): the rig mesh's side S/4 minus its ring's centre (the tilt counts), along the guide
(`rig.depth_along`). Outward: the scalp polygon's normal under the root, turned away from the scalp's centre.
"""

from __future__ import annotations

import json
import os
from typing import Any

try:
    import hou
except ImportError:
    hou = None  # type: ignore[assignment]

from tools.fx.grooming import config, logic, model, rig

UNDO_PREFIX = "MONO Grooming: "
NODE_RIG_SLOTS = "rig_slots"
NODE_RIG_MESH = "RIG_MESH"
NODE_RIG_SKEL = "RIG_SKEL"
NODE_RIG_SKIN = "RIG_SKIN"
NODE_RIG_BONES_SHOW = "RIG_BONES_SHOW"
NODE_IN_SCALP = "IN_SCALP"
PREVIEW_VERSION = "next"            # the version a dry run's new chains carry (Publish passes the real one, W4)
GONE_GREY = (0.45, 0.45, 0.48)
ROOT_GREY = (0.85, 0.85, 0.88)
UNDO_RENAME = UNDO_PREFIX + "Rename bones"


def _np():
    import numpy as np
    return np


# ---------------------------------------------------------------------------
# Reading the node into rig.LockGuide

def _tubes(mesh_geo) -> dict[int, list]:
    """The rig mesh's points per lock, in their order (lock_id per point; W2's order holds them together)."""
    np = _np()
    ids = mesh_geo.pointIntAttribValues("lock_id")
    P = np.asarray(mesh_geo.pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    out: dict[int, list] = {}
    for i, lid in enumerate(ids):
        out.setdefault(int(lid), []).append(P[i])
    return out


def _ring_depths(tube, rings: int, sides: int):
    """Per ring: side S/4 minus the ring's centre (the depth axis as the rig mesh lays it out, plan 5.2)."""
    np = _np()
    T = np.asarray(tube[:rings * sides], dtype=float).reshape(rings, sides, 3)
    centre = T.sum(axis=1) / sides
    return T[:, sides // 4, :] - centre


def _outward(scalp_geo, root, centre) -> tuple:
    """The scalp's normal under `root`, on the side away from the scalp's centre (a scalp may be wound inward)."""
    np = _np()
    if scalp_geo is None or not scalp_geo.iterPrims():
        v = np.asarray(root, float) - np.asarray(centre, float)
    else:
        hit = scalp_geo.nearestPrim(hou.Vector3(root))
        prim = hit[0] if hit else None
        v = np.asarray(prim.normal(), float) if prim is not None and hasattr(prim, "normal") else \
            np.asarray(root, float) - np.asarray(centre, float)
        if float(np.dot(v, np.asarray(root, float) - np.asarray(centre, float))) < 0:
            v = -v
    return tuple(float(c) for c in v)


def lock_guides(data: model.GroomData, slots_geo, mesh_geo, scalp_geo) -> tuple[list, float, tuple]:
    """(locks, centre_x, root) for `rig.next_record`: every lock on the spines (prim `lock_id` >= 0, its frozen place
    `rig_slot` / `rig_rings` / `rig_sides` from `rig_slots`; slot -1 = excluded), its guide the edited spine at rest."""
    scalp_pts = scalp_geo.pointFloatAttribValues("P") if scalp_geo is not None else ()
    centre_x, root = rig.scalp_place(scalp_pts) if len(scalp_pts) else (0.0, (0.0, 0.0, 0.0))
    tubes = _tubes(mesh_geo) if mesh_geo is not None and mesh_geo.findPointAttrib("lock_id") else {}
    groups = {g.id: g.name for g in data.groups}
    by_id = {lk.id: lk for lk in data.locks}
    locks = []
    for prim in slots_geo.prims():
        lid = int(prim.attribValue("lock_id"))
        if lid < 0:
            continue
        lk = by_id.get(lid)
        name = lk.name if lk is not None else str(prim.attribValue("name"))
        group = lk.group if lk is not None else ""
        slot, R, S = (int(prim.attribValue(a)) for a in ("rig_slot", "rig_rings", "rig_sides"))
        guide = [tuple(v.point().position()) for v in prim.vertices()]
        tube = tubes.get(lid)
        excluded = slot < 0 or tube is None or len(guide) < 2
        if not excluded and len(tube) >= R * S and R >= 2 and S >= 4:
            depth = rig.depth_along(guide, _ring_depths(tube, R, S))
        else:
            minor = [tuple(v.point().attribValue("lock_minor")) for v in prim.vertices()] \
                if slots_geo.findPointAttrib("lock_minor") else [(0.0, 0.0, 1.0)] * len(guide)
            depth = minor
        outward = _outward(scalp_geo, guide[0], root) if guide else (0.0, 0.0, 1.0)
        locks.append(rig.LockGuide(lock_id=lid, name=name, group=group, group_name=groups.get(group, group),
                                   guide=guide, depth=depth, outward=outward, excluded=excluded,
                                   side=lk.side if lk is not None else None,
                                   slot=slot, rings=max(R, 2), sides=max(S, 4)))
    return locks, centre_x, root


def auto_sides(node) -> dict[int, str]:
    """{lock_id: side} by P8's rule alone (`rig.auto_side`, the artist's override left out), for the Properties
    Side row's "Auto (Right)". Reads only `rig_slots`' guides and the rest scalp: no tubes, no record."""
    try:
        slots, scalp = _cooked(node, NODE_RIG_SLOTS), _cooked(node, NODE_IN_SCALP)
    except Exception:           # an older HDA without the rig net, or a failed cook: the row reads plain "Auto"
        return {}
    if slots is None:
        return {}
    pts = scalp.pointFloatAttribValues("P") if scalp is not None else ()
    centre_x = rig.scalp_place(pts)[0] if len(pts) else 0.0
    unit = _unit_cm(node)
    from apps.houdini import grooming_masks
    # every lock pick asks: read in bulk (a point at a time, Helen's 61 guides took 85 ms)
    ids = slots.primIntAttribValues("lock_id")
    P = slots.pointFloatAttribValues("P")
    prims, points = grooming_masks._vertex_tables(slots)
    tips = dict(zip(prims.tolist(), points.tolist()))       # in vertex order: the last one stays
    return {lid: rig.auto_side((P[3 * tips[i]:3 * tips[i] + 3],), centre_x, unit)
            for i, lid in enumerate(ids) if lid >= 0 and i in tips}


def _unit_cm(node) -> float:
    p = node.parm("unit_cm")
    return max(float(p.eval()), 1e-9) if p is not None else 100.0


def next_of(node, data: model.GroomData, slots_geo, mesh_geo, scalp_geo, version: str = PREVIEW_VERSION):
    """(record, summary) the publish `version` would write (rig.next_record, pure)."""
    locks, centre_x, root = lock_guides(data, slots_geo, mesh_geo, scalp_geo)
    return rig.next_record(data.rig, locks, version=version, unit_cm=_unit_cm(node), centre_x=centre_x, root=root,
                           pending=data.rig_pending)


def _cooked(node, name: str):
    inner = node.node(name)
    if inner is None:
        raise RuntimeError(f"{node.path()} has no {name}: rebuild the MONO Grooming HDA (v0.4)")
    inner.cook()
    return inner.geometry()


def preview(node, data: model.GroomData | None = None, version: str = PREVIEW_VERSION):
    """The dry run from the node's inner nets: (record, summary). ValueError says why the rig cannot be made."""
    from apps.houdini import grooming_adapter as ga
    data = data if data is not None else ga.read_data(node)
    return next_of(node, data, _cooked(node, NODE_RIG_SLOTS), _cooked(node, NODE_RIG_MESH),
                   _cooked(node, NODE_IN_SCALP), version)


def summary_dict(summary: rig.Summary) -> dict:
    return {"counts": summary.counts(), "text": summary.text(), "changed": summary.changed,
            "new": summary.new, "frozen": summary.frozen, "gone": summary.gone, "renamed": summary.renamed,
            "still_gone": summary.still_gone, "warnings": summary.warning_lines()}


def publish_dir(node, data: model.GroomData | None = None) -> str | None:
    """The asset's grooming publish folder (the folder of the vNNN folders) for the open scene, or None."""
    from apps.houdini import grooming_adapter as ga
    data = data if data is not None else ga.read_data(node)
    path = hou.hipFile.path()
    asset = data.asset or ga.asset_from_scene(hou.hipFile.basename())
    try:
        usd, _ = logic.publish_paths(os.path.dirname(path), asset, "v001")
    except (ValueError, OSError):
        return None
    return os.path.dirname(os.path.dirname(usd))


def adoption_of(node, data: model.GroomData, folder: str | None = None) -> rig.Adoption | None:
    """W8 F1: the last publish's record when the scene's copy is missing or older (`rig.adoption`), else None.
    ValueError when the newest `rig_map.json` cannot be read (P2: an older one is not the truth)."""
    folder = folder if folder is not None else publish_dir(node, data)
    if not folder:
        return None
    return rig.adoption(data.rig, data.rig_pending, rig.last_rig_map(folder), [(lk.id, lk.name) for lk in data.locks])


def undo_adopt(version: str) -> str:
    return f"{UNDO_PREFIX}Use {version}'s bone names"


def adopt(node, data: model.GroomData, taken: rig.Adoption) -> model.GroomData:
    """Write the taken record into the scene: one undo step of its own ("Use v001's bone names"). An undo of it (or of
    the publish's own record step) never locks Publish: the next Publish or review takes it again."""
    data.rig, data.rig_pending = taken.record, list(taken.pending)
    with hou.undos.group(undo_adopt(taken.version)):
        node.parm(config.DATA_PARM).set(data.to_json())
    return data


def adopt_rig(node) -> str:
    """The panel's "Use vNNN's bone names" (the review strip, when Publish could not take them by itself): the last
    publish's record into the scene, the locks it does not find listed (their chains go at the next publish). The
    result line; ValueError says why nothing changed."""
    from apps.houdini import grooming_adapter as ga
    data = ga.read_data(node)
    taken = adoption_of(node, data)
    if taken is None:
        return "Bone names: this scene already holds the last publish's"
    adopt(node, data, taken)
    text = taken.done_text()
    return text[:1].upper() + text[1:]


def _fresh_slots(locks, record: model.RigRecord):
    """A dry run on a record the scene does not hold yet: RIG_SLOTS laid the locks out without it, so a lock the record
    does not know takes the record's next slot instead of its provisional one (never a slot given before)."""
    import dataclasses
    return [lk if record.entry(lk.lock_id) is not None else dataclasses.replace(lk, slot=-1) for lk in locks]


def review(node, version: str = PREVIEW_VERSION) -> dict:
    """The pre-publish list for the panel: `summary_dict`, or {"error": line} when the rig cannot be made. A scene
    without the last publish's record (or with an older one) is listed against that record (W8 F1: "61 frozen",
    never "61 new"), with `adopt`: what Publish takes by itself (`auto`) or what needs "Use vNNN's bone names"."""
    from apps.houdini import grooming_adapter as ga
    data = ga.read_data(node)
    try:
        taken = adoption_of(node, data)
        if taken is None:
            _, summary = preview(node, data, version=version)
        else:
            data.rig, data.rig_pending = taken.record, list(taken.pending)
            locks, centre_x, root = lock_guides(data, _cooked(node, NODE_RIG_SLOTS), _cooked(node, NODE_RIG_MESH),
                                                _cooked(node, NODE_IN_SCALP))
            _, summary = rig.next_record(data.rig, _fresh_slots(locks, data.rig), version=version,
                                         unit_cm=_unit_cm(node), centre_x=centre_x, root=root,
                                         pending=data.rig_pending)
    except (ValueError, RuntimeError) as e:
        return {"error": str(e)}
    out = summary_dict(summary)
    if taken is not None:
        out["adopt"] = {"version": taken.version, "auto": taken.auto, "missing": list(taken.missing),
                        "renamed": [list(p) for p in taken.renamed],
                        "text": taken.done_text() if taken.auto else taken.ask_text()}
        if not taken.auto:
            out["changed"] = True       # the strip shows the way on
    return out


def bone_info(data: model.GroomData, lock_id: int) -> str:
    """Guide Properties' meta text: "6, frozen at v003", or "" for a lock with no published bones."""
    e = data.rig.entry(lock_id) if data.rig is not None else None
    if e is None:
        return ""
    return f"{e.joints}, gone since the last publish" if e.gone else f"{e.joints}, frozen at {e.first_version}"


# ---------------------------------------------------------------------------
# The HDA's Python SOPs

def cook_skeleton(sop) -> None:
    """`rig_skel`: inputs 0 rig_slots, 1 RIG_MESH, 2 IN_SCALP."""
    from apps.houdini import grooming_adapter as ga
    geo = sop.geometry()
    geo.clear()
    for name, default in (("name", ""), ("kind", "")):
        geo.addAttrib(hou.attribType.Point, name, default)
    geo.addAttrib(hou.attribType.Point, "transform", (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))
    geo.addAttrib(hou.attribType.Point, "lock_id", -1)
    geo.addAttrib(hou.attribType.Point, "gone", 0)
    geo.addAttrib(hou.attribType.Point, "Cd", (1.0, 1.0, 1.0))
    for name in ("rig_record", "rig_summary", "rig_error"):
        geo.addAttrib(hou.attribType.Global, name, "")
    ins = sop.inputs()
    node = sop.parent()
    try:
        record, summary = next_of(node, ga.read_data(node), ins[0].geometry(), ins[1].geometry(),
                                  ins[2].geometry() if len(ins) > 2 and ins[2] is not None else None)
    except ValueError as e:
        geo.setGlobalAttribValue("rig_error", str(e))
        raise hou.NodeWarning(str(e))
    write_skeleton(geo, rig.hierarchy(record))
    geo.setGlobalAttribValue("rig_record", rig.to_json(record))
    geo.setGlobalAttribValue("rig_summary", json.dumps(summary_dict(summary), sort_keys=True))


def write_skeleton(geo, bones: list) -> None:
    """Bones (rig.hierarchy, parents first) as KineFX joints: points and parent -> child lines."""
    pts = geo.createPoints([b.position for b in bones])
    by_name = {}
    names, kinds, xf, lids, gone, cd = [], [], [], [], [], []
    for pt, b in zip(pts, bones):
        by_name[b.name] = pt
        names.append(b.name)
        kinds.append(b.kind)
        xf.extend(c for row in b.axes for c in row)
        lids.append(-1 if b.lock_id is None else int(b.lock_id))
        gone.append(int(b.gone))
        col = GONE_GREY if b.gone else (ROOT_GREY if b.lock_id is None else logic.lock_color(int(b.lock_id)))
        cd.extend(col)
    geo.setPointStringAttribValues("name", names)
    geo.setPointStringAttribValues("kind", kinds)
    geo.setPointFloatAttribValues("transform", xf)
    geo.setPointIntAttribValues("lock_id", lids)
    geo.setPointIntAttribValues("gone", gone)
    geo.setPointFloatAttribValues("Cd", cd)
    for b in bones:
        if b.parent is not None:
            line = geo.createPolygon(is_closed=False)
            line.addVertex(by_name[b.parent])
            line.addVertex(by_name[b.name])


def cook_weights(sop) -> None:
    """`rig_weights`: input 0 the rig mesh with boneCapture unpacked (Joint Capture Proximity gave its paths), 1
    RIG_SKEL, 2 rig_slots. Each point takes its ring's weights; a point of a lock with no live chain keeps none."""
    geo = sop.geometry()
    ins = sop.inputs()
    skel, slots = ins[1].geometry(), ins[2].geometry()
    paths = list(geo.attribValue("boneCapture_pCaptPath"))
    index = {p: i for i, p in enumerate(paths)}
    deform: dict[int, list[str]] = {}
    for name, kind, lid, gone in zip(skel.pointStringAttribValues("name"), skel.pointStringAttribValues("kind"),
                                     skel.pointIntAttribValues("lock_id"), skel.pointIntAttribValues("gone")):
        if kind == "deform" and not gone:
            deform.setdefault(int(lid), []).append(name)
    size = {int(p.attribValue("lock_id")): (int(p.attribValue("rig_rings")), int(p.attribValue("rig_sides")))
            for p in slots.prims() if int(p.attribValue("rig_slot")) >= 0}
    seen: dict[int, int] = {}
    missing = set()
    cache: dict[tuple, list] = {}
    for pt, lid in zip(geo.points(), geo.pointIntAttribValues("lock_id")):
        k = seen.get(lid, 0)
        seen[lid] = k + 1
        names = deform.get(lid)
        if not names or lid not in size:
            pt.setAttribValue("boneCapture_index", [])
            pt.setAttribValue("boneCapture_data", [])
            continue
        R, S = size[lid]
        key = (R, len(names))
        if key not in cache:
            cache[key] = rig.ring_weights(R, len(names))
        ring = k // S if k < R * S else (0 if k == R * S else R - 1)
        ii, ww = [], []
        for j, w in cache[key][ring]:
            n = names[j]
            if n not in index:
                missing.add(n)
                continue
            ii.append(index[n])
            ww.append(w)
        pt.setAttribValue("boneCapture_index", ii)
        pt.setAttribValue("boneCapture_data", ww)
    if missing:
        raise hou.NodeError(f"deform bones not in the capture: {', '.join(sorted(missing)[:4])}")
    # W4: each lock's mesh is named after its chain's base (the FBX / USD mesh name), which only Rename bones changes
    bases = {lid: n[:-len("_end.x")] for n, kind, lid, gone in zip(
        skel.pointStringAttribValues("name"), skel.pointStringAttribValues("kind"),
        skel.pointIntAttribValues("lock_id"), skel.pointIntAttribValues("gone")) if kind == "end" and not gone}
    if bases and geo.findPrimAttrib("name") is not None:
        pt_lock = geo.pointIntAttribValues("lock_id")
        names = list(geo.primStringAttribValues("name"))
        for prim in geo.prims():
            verts = prim.vertices()
            if verts:
                base = bases.get(int(pt_lock[verts[0].point().number()]))
                if base:
                    names[prim.number()] = base
        geo.setPrimStringAttribValues("name", names)


# ---------------------------------------------------------------------------
# Panel commands

def _rename_plan(node, data, lock_ids) -> tuple[list, dict[str, list[int]], dict[int, str]]:
    """`rig.rename_plan` for `lock_ids` as the scene is now, and the locks' names."""
    locks, centre_x, _ = lock_guides(data, _cooked(node, NODE_RIG_SLOTS), _cooked(node, NODE_RIG_MESH),
                                     _cooked(node, NODE_IN_SCALP))
    by_id = {lk.lock_id: lk for lk in locks}
    asked = []
    for lid in lock_ids:
        if int(lid) not in by_id:
            raise ValueError(f"lock {lid} is not on the spines")
        asked.append(by_id[int(lid)])
    pending, what = rig.rename_plan(data.rig, list(data.rig_pending), asked, centre_x=centre_x,
                                    unit_cm=_unit_cm(node))
    return pending, what, {lk.lock_id: lk.name for lk in asked}


def rename_check(node, lock_ids) -> dict[str, list[int]]:
    """A dry run of Rename bones, so the panel warns only when names change: `rig.rename_plan`'s lock ids."""
    from apps.houdini import grooming_adapter as ga
    return _rename_plan(node, ga.read_data(node), lock_ids)[1]


def rename_bones(node, lock_ids) -> str:
    """"Rename bones" on `lock_ids` (the panel asked it twice: the warn line, then the click): each chain's names
    derived again from its lock's name and side now, pending until the next publish. Locks with nothing to rename are
    left out. One undo step. Returns the result line; ValueError says why nothing changed."""
    from apps.houdini import grooming_adapter as ga
    data = ga.read_data(node)
    pending, what, names = _rename_plan(node, data, lock_ids)
    if not what["rename"] and not what["cancel"]:
        raise ValueError("nothing to rename: the bones of these locks already match them")
    data.rig_pending = pending
    ga.write_data(node, data, UNDO_RENAME)
    said = []
    if what["rename"]:
        said.append(f"Bones of {logic.names_text([names[i] for i in what['rename']])} take their new names at the "
                    "next publish")
    if what["cancel"]:
        said.append(f"Bones of {logic.names_text([names[i] for i in what['cancel']])} keep their published names")
    return "; ".join(said)


_BONES: dict = {}   # node path -> its Bones drawables (view only: never in the node's output, no undo)


def set_bones_overlay(node, on: bool) -> None:
    """The view bar's Bones toggle: the chains that would be exported (RIG_BONES_SHOW: joints as small spheres, bones
    as lines in the lock's colour, gone chains grey) drawn in every Scene Viewer. Called again after a cook."""
    for d in _BONES.pop(node.path(), []):
        try:
            d.show(False)
            d.enable(False)
        except hou.Error:
            pass
    if not on or not hou.isUIAvailable():
        return
    try:
        geo = _cooked(node, NODE_RIG_BONES_SHOW)
    except (RuntimeError, hou.Error):
        return
    parent = node.parent()
    xform = parent.worldTransform() if hasattr(parent, "worldTransform") else hou.hmath.identityTransform()
    made = []
    for k, pane in enumerate(p for p in hou.ui.paneTabs() if p.type() == hou.paneTabType.SceneViewer):
        d = hou.SimpleDrawable(pane, geo.freeze(), f"mono_grooming_bones_{k}")
        d.setDisplayMode(hou.drawableDisplayMode.CurrentViewportMode)
        d.setTransform(xform)
        d.enable(True)
        d.show(True)
        made.append(d)
    _BONES[node.path()] = made


def bones_shown(node) -> bool:
    return bool(_BONES.get(node.path()))


def joint_near(node, origin, direction, radius_cm: float = 0.6) -> dict[str, Any] | None:
    """The joint nearest a ray (the viewport's cursor) within `radius_cm`, for the HUD: {"name", "lock_id", "kind"}."""
    np = _np()
    try:
        geo = _cooked(node, NODE_RIG_SKEL)
    except (RuntimeError, hou.Error):
        return None
    P = np.asarray(geo.pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    if not len(P):
        return None
    o, d = np.asarray(origin, float), np.asarray(direction, float)
    d = d / max(float(np.linalg.norm(d)), 1e-12)
    rel = P - o
    t = np.clip(rel @ d, 0.0, None)
    dist = np.linalg.norm(rel - t[:, None] * d, axis=1)
    i = int(np.argmin(dist))
    if dist[i] * _unit_cm(node) > radius_cm:
        return None
    return {"name": geo.pointStringAttribValues("name")[i], "lock_id": geo.pointIntAttribValues("lock_id")[i],
            "kind": geo.pointStringAttribValues("kind")[i]}


# ---------------------------------------------------------------------------
# W4: the export at Publish (plan 5.4, block "W4 export")

NODE_RIG_WEIGHTS = "rig_weights"
NODE_PUBLISH_RIG_FBX = "PUBLISH_RIG_FBX"
PARM_PUBLISH_RIG_FBX_PATH = "publish_rig_fbx_path"


def has_export(node) -> bool:
    """Whether the node's HDA has the W4 export (a node built before it publishes without a rig)."""
    return node.node(NODE_PUBLISH_RIG_FBX) is not None and node.parm(PARM_PUBLISH_RIG_FBX_PATH) is not None


def _vertex_values(geo, name: str, width: int):
    """`name` on every vertex of `geo` in one read (the order of `grooming_masks._vertex_tables`): its first `width`
    components, (vertices, width) floats; None without it. Read as 64-bit: the floats `Vertex.attribValue` gives (a
    32-bit value widens exactly)."""
    np = _np()
    attrib = geo.findVertexAttrib(name)
    if attrib is None:
        return None
    raw = np.frombuffer(geo.vertexFloatAttribValuesAsString(name, float_type=hou.numericData.Float64), np.float64)
    return raw.reshape(-1, attrib.size())[:, :width].astype(float)


def export_meshes(node, joint_names: list[str]):
    """The rig mesh with its skin as the export writes it, one mesh a lock (prim `name`, the chain's base):
    ([rig_usd.RigMesh], [shot.AnimMesh] with the faces a shot's SOP will hold, for the point-order table)."""
    from apps.houdini import grooming_masks
    from tools.fx.grooming import rig_usd, shot
    np = _np()
    geo = _cooked(node, NODE_RIG_WEIGHTS)
    paths = list(geo.attribValue("boneCapture_pCaptPath"))
    P = np.asarray(geo.pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    lids = np.asarray(geo.pointIntAttribValues("lock_id"), dtype=np.int64)
    names = geo.primStringAttribValues("name")
    by_name: dict[str, list] = {}
    for i, name in enumerate(names):
        by_name.setdefault(name, []).append(i)
    if not by_name:
        return [], []
    # the vertices read in bulk (one hou call a vertex took 3.4 s of each Publish on Helen, t199 OL17 / OL18): each
    # one's prim and point, put lock by lock and prim by prim; a prim's own vertices keep their bulk order, which is
    # its vertex order (VEX_RIG_MESH adds each polygon's vertices in order and no node after it reorders them)
    vprim, vpoint = grooming_masks._vertex_tables(geo)
    lock_of = np.empty(len(names), dtype=np.int64)
    for k, prims in enumerate(by_name.values()):
        lock_of[prims] = k
    vlock = lock_of[vprim]
    rows = np.argsort(vlock * len(names) + vprim, kind="stable")
    bounds = np.concatenate([[0], np.cumsum(np.bincount(vlock, minlength=len(by_name)))])
    nverts = np.bincount(vprim, minlength=len(names)).astype(np.int64)
    uv_all, gid_all = _vertex_values(geo, "uv", 2), _vertex_values(geo, "groom_id", 2)
    meshes, anim = [], []
    for k, (name, prims) in enumerate(by_name.items()):
        at = rows[bounds[k]:bounds[k + 1]]          # the lock's vertices, as prim.vertices() prim by prim gave them
        counts = nverts[prims]
        glob = vpoint[at]
        order = np.unique(glob)
        local = np.searchsorted(order, glob)
        pts = [geo.point(int(i)) for i in order]
        J, W = rig_usd.skin_arrays([p.intListAttribValue("boneCapture_index") for p in pts],
                                   [p.floatListAttribValue("boneCapture_data") for p in pts], paths, joint_names)
        uv = uv_all[at] if uv_all is not None else None
        gid = gid_all[at] if gid_all is not None else None
        if gid is None:
            raise ValueError("the rig mesh has no groom_id: rebuild the MONO Grooming HDA (v0.4)")
        meshes.append(rig_usd.RigMesh(name, P[order], counts, local, uv, gid, lids[order], J, W))
        a_counts, a_faces = rig_usd.faces_after_anim(counts, local)
        anim.append(shot.AnimMesh(name, len(order), a_counts, a_faces,
                                  shot.per_point_gid(gid, local, len(order))))
    return meshes, anim


def export_files(node, data: model.GroomData, version: str, staged, rig_usd_path: str, rig_fbx_path: str,
                 map_path: str):
    """Stage the hair rig of publish `version`: the rig USD, the FBX (the HDA's PUBLISH_RIG_FBX) and
    `_grooming/rig_map.json` (with the point-order table). Returns (record, summary); ValueError / RuntimeError say
    why the rig cannot be exported (the publish then writes nothing)."""
    from tools.fx.grooming import rig_usd, shot
    record, summary = preview(node, data, version)
    bones = rig.hierarchy(record)
    names = [b.name for b in bones]
    skel = _cooked(node, NODE_RIG_SKEL)
    error = skel.attribValue("rig_error") if skel.findGlobalAttrib("rig_error") else ""
    if error:
        raise ValueError(error)
    if list(skel.pointStringAttribValues("name")) != names:
        raise RuntimeError("the network's skeleton is not the record's (cook RIG_SKEL again)")
    meshes, anim = export_meshes(node, names)
    table = shot.point_table(anim, shot.shot_layout([lk.id for lk in data.locks], record))
    rig_usd.write(staged.stage(rig_usd_path), bones, meshes, _unit_cm(node))
    rop = node.node(NODE_PUBLISH_RIG_FBX)
    fbx_tmp = staged.stage(rig_fbx_path)
    with hou.undos.disabler():
        node.parm(PARM_PUBLISH_RIG_FBX_PATH).set(fbx_tmp)
        try:
            rop.render()
        finally:
            node.parm(PARM_PUBLISH_RIG_FBX_PATH).set("")
    errors = rop.errors()
    if errors or not os.path.isfile(fbx_tmp):
        raise RuntimeError("rig FBX: " + ("; ".join(errors) or "the FBX export wrote no file"))
    staged.write_text(map_path, rig.rig_map_text(record, table))
    return record, summary


__all__ = ["lock_guides", "next_of", "preview", "review", "summary_dict", "bone_info", "cook_skeleton",
           "write_skeleton", "cook_weights", "rename_bones", "set_bones_overlay", "bones_shown", "joint_near",
           "NODE_RIG_SKEL", "NODE_RIG_SKIN", "NODE_RIG_BONES_SHOW", "UNDO_RENAME", "PREVIEW_VERSION",
           "has_export", "export_meshes", "export_files", "NODE_PUBLISH_RIG_FBX", "PARM_PUBLISH_RIG_FBX_PATH",
           "publish_dir", "adoption_of", "adopt", "adopt_rig", "undo_adopt", "rename_check"]
