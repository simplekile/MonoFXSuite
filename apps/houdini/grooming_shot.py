"""
The shot's network half (v0.4 W5, docs/plans/grooming_v0_4.md 5.5, block "W5 network"), hou side.
`tools/fx/grooming/shot.py` holds the rules (match, ring frames, root zones by kind, lines; no hou); this module reads
the node's geometry into them and writes what the HDA's shot net needs.

- `cook_rest_frames` (the HDA's `rig_rest_frames` Python SOP on RIG_MESH): every lock the frozen record holds
  (`shot.shot_layout`), its rig-mesh tube at rest (output 3) as ring frames (`shot.frames_of`): an open polyline a
  lock, a point a ring (`P` the ring's centre, `ax` width axis, `ay` depth axis, `an` normal, `aw` / `ad` width and
  depth), prim `lock_id`, `name`, `kind` and its root zone (`z0`, `zb`, `zshare`: shares of the strand when 1, else cm).
  The strands are bound to these (VEX_SHOT_BIND), so rest and animated frames both come from `frames_of`.
- `cook_shot` (`RIG_SHOT`, per frame): input 2's rig mesh matched once per input change (`shot.match`, kept per node
  by a signature of its faces and `groom_id`), this frame's ring frames (`shot.solve_frame`) of the locks that follow
  their tube, in the same layout; detail `rig_line` (the panel's line), `rig_info` (the node info's list),
  `rig_scalp_ok` (the animated scalp carries the roots at this frame), counts and timings.
- `cook_sim_rest` (`sim_guides_rest`, W6): the rest guide of every lock marked Houdini sim (`Lock.motion`, plan 5.6),
  one point on the scalp then its ring centres; VEX_SIM_GUIDES moves it for this frame -> output 4 "Sim guides".
- `cook_sim` (`RIG_SIM`, W6, only while input 4 is wired): RIG_SHOT's frames with each sim lock's replaced by its
  simmed guide's (`shot.sim_frames`); everything else copied as it is.
- `shot_status`: the same for the panel and the preflight, without cooking anything for a shot of the v0.2b kind.

Input 2 is a rig mesh when it carries `groom_id` (point or vertex; RIG_TOPO's `rig_input`): W2's output 3 or W4b's
anim cache (`primvars:groom_id`). A packed USD input is unpacked with that primvar; meshes without it (the body)
read groom_id (0, 0), which is in no cell, and are left out before the match. The point-order table route (a mesh
without groom_id, rig_map.json) waits for W4's table and is not read here.
"""

from __future__ import annotations

import hashlib
import time

try:
    import hou
except ImportError:
    hou = None  # type: ignore[assignment]

from tools.fx.grooming import model, modelled, shot

NODE_RIG_TOPO = "RIG_TOPO"
NODE_RIG_SHOT = "RIG_SHOT"
NODE_REST_FRAMES = "rig_rest_frames"
NODE_ANIM_HAIR = "ANIM_HAIR"
NODE_RIG_SIM = "RIG_SIM"
NODE_ANIM_CARDS = "ANIM_CARDS"      # Motion Modelled mesh: the animated cards (cook_cards)
NODE_SIM_GUIDES = "SIM_GUIDES"          # output 4; an Object Merge of <node>/SIM_GUIDES feeds the FX artist's sim

_MATCH: dict = {}          # node session id -> (signature, Match, kept point numbers, layout signature)
_DATA: dict = {}           # node session id -> (data text hash, GroomData)
_CARDS: dict = {}          # ANIM_CARDS session id -> cook_cards' rest side and name match (see there)
_BLANK: dict = {}          # point count -> a geometry of that many points at the origin (cook_cards)


def _np():
    import numpy as np
    return np


def _data(node) -> model.GroomData:
    """The node's groom data, parsed once per text (a shot frame must not pay for the JSON)."""
    from apps.houdini import grooming_adapter
    text = grooming_adapter.data_text(node)
    key = hashlib.sha1(text.encode("utf-8")).hexdigest()
    got = _DATA.get(node.sessionId())
    if got is None or got[0] != key:
        got = (key, grooming_adapter.read_data(node))
        _DATA[node.sessionId()] = got
    return got[1]


def _layout(data: model.GroomData) -> shot.ShotLayout:
    return shot.shot_layout([lk.id for lk in data.locks], data.rig)


def _kinds(data: model.GroomData) -> dict:
    groups = {g.id: g.name for g in data.groups}
    return {lk.id: (lk.name, shot.lock_kind(lk.name, groups.get(lk.group, ""))) for lk in data.locks}


def _floats(geo, name: str, cls: str = "point", size: int = 3):
    np = _np()
    raw = (geo.pointFloatAttribValuesAsString(name) if cls == "point" else
           geo.vertexFloatAttribValuesAsString(name))
    return np.frombuffer(raw, dtype=np.float32).astype(float).reshape(-1, size)


def _write_lines(geo, rows: list, prim_attribs: dict) -> None:
    """`rows`: per lock (lock id, Frames); an open polyline a lock, a point a ring. `prim_attribs`: {name: (default,
    [value a row])}."""
    np = _np()
    for name in ("ax", "ay", "an"):
        geo.addAttrib(hou.attribType.Point, name, (0.0, 0.0, 0.0))
    for name in ("aw", "ad"):
        geo.addAttrib(hou.attribType.Point, name, 0.0)
    geo.addAttrib(hou.attribType.Prim, "lock_id", -1)
    for name, (default, _v) in prim_attribs.items():
        geo.addAttrib(hou.attribType.Prim, name, default)
    if not rows:
        return
    counts = [len(f.centre) for _i, f in rows]
    geo.createPoints([hou.Vector3()] * sum(counts))
    cat = (lambda k: np.concatenate([getattr(f, k) for _i, f in rows]).astype(np.float32))
    geo.setPointFloatAttribValuesFromString("P", cat("centre").tobytes())
    geo.setPointFloatAttribValuesFromString("ax", cat("width_axis").tobytes())
    geo.setPointFloatAttribValuesFromString("ay", cat("depth_axis").tobytes())
    geo.setPointFloatAttribValuesFromString("an", cat("normal").tobytes())
    geo.setPointFloatAttribValuesFromString("aw", cat("width").tobytes())
    geo.setPointFloatAttribValuesFromString("ad", cat("depth").tobytes())
    at, pts = 0, geo.points()
    for n in counts:
        poly = geo.createPolygon(is_closed=False)
        for k in range(n):
            poly.addVertex(pts[at + k])
        at += n
    geo.setPrimIntAttribValues("lock_id", [int(i) for i, _f in rows])
    for name, (default, values) in prim_attribs.items():
        if isinstance(default, str):
            geo.setPrimStringAttribValues(name, list(values))
        elif isinstance(default, int):
            geo.setPrimIntAttribValues(name, [int(v) for v in values])
        else:
            geo.setPrimFloatAttribValues(name, [float(v) for v in values])


def _frames_of_lines(geo) -> dict:
    """{lock id: Frames} back from `_write_lines`' layout (centres and the rest; `ok` all True)."""
    np = _np()
    out = {}
    if not len(geo.iterPrims()):
        return out
    P = _floats(geo, "P")
    ax, ay, an = _floats(geo, "ax"), _floats(geo, "ay"), _floats(geo, "an")
    aw = np.asarray(geo.pointFloatAttribValues("aw"), float)
    ad = np.asarray(geo.pointFloatAttribValues("ad"), float)
    ids = geo.primIntAttribValues("lock_id")
    for prim, lid in zip(geo.iterPrims(), ids):
        idx = [v.point().number() for v in prim.vertices()]
        out[int(lid)] = shot.Frames(P[idx], ax[idx], ay[idx], an[idx], aw[idx], ad[idx], np.ones(len(idx), bool))
    return out


# ---------------------------------------------------------------------------
# rest frames (rest only: recooks when the rig mesh or the record changes)

def cook_rest_frames(sop) -> None:
    np = _np()
    node = sop.parent()
    geo = sop.geometry()
    mesh = sop.inputs()[0].geometry()       # input 0: RIG_MESH (output 3) at rest
    geo.clear()
    data = _data(node)
    lay = _layout(data)
    kinds = _kinds(data)
    rows, names, kind_of, z0, zb, share = [], [], [], [], [], []
    if lay.slots and len(mesh.iterPoints()):
        P = _floats(mesh, "P")
        ids = np.asarray(mesh.pointIntAttribValues("lock_id"))
        for lid, s in sorted(lay.slots.items()):
            at = np.flatnonzero(ids == lid)
            if len(at) != s.rings * s.sides + 2:
                continue                    # excluded, or another R x S than its record: it stays a follicle
            f = shot.frames_of(P[at[:s.rings * s.sides]].reshape(s.rings, s.sides, 3))
            kind = kinds.get(lid, ("", shot.KIND_BASE))[1]
            a, b, sh = shot.ROOT_ZONES[kind]
            rows.append((lid, f))
            names.append(kinds.get(lid, (f"lock {lid}", kind))[0])
            kind_of.append(kind)
            z0.append(a)
            zb.append(b)
            share.append(int(sh))
    _write_lines(geo, rows, {"name": ("", names), "kind": ("", kind_of), "z0": (0.0, z0), "zb": (0.0, zb),
                             "zshare": (0, share)})


# ---------------------------------------------------------------------------
# the shot, per frame

def _anim_mesh(geo):
    """(AnimMesh, kept point numbers, signature) of input 2 as RIG_TOPO left it; None when it holds no rig mesh."""
    np = _np()
    if geo.findGlobalAttrib("rig_input") is None or not geo.attribValue("rig_input"):
        return None
    counts = np.asarray(geo.attribValue("rig_counts"), dtype=np.int64)
    faces = np.asarray(geo.attribValue("rig_faces"), dtype=np.int64)
    n = len(geo.iterPoints())
    pa = geo.findPointAttrib("groom_id")
    if pa is not None:
        raw = _floats(geo, "groom_id", "point", pa.size())[:, :2]
        vuv = None
    else:
        raw = None
        vuv = np.asarray(geo.attribValue("rig_vuv"), dtype=float).reshape(-1, 2)
    sig = hashlib.sha1(counts.tobytes() + faces.tobytes() + (raw if raw is not None else vuv).tobytes()).hexdigest()
    return counts, faces, n, raw, vuv, sig


def _build_mesh(counts, faces, n, raw, vuv):
    """The kept faces and points: a face whose every corner reads groom_id (0, 0) exactly (a mesh without the primvar,
    the body of a USD input) goes with the points only such faces use. (0, 0) is in no cell (`logic.groom_id_cell`)."""
    np = _np()
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    if raw is not None:
        zero_pt = (raw == 0.0).all(axis=1)
        zero_face = np.array([zero_pt[faces[a:a + c]].all() for a, c in zip(starts, counts)], bool)
    else:
        zero_v = (vuv == 0.0).all(axis=1)
        zero_face = np.array([zero_v[a:a + c].all() for a, c in zip(starts, counts)], bool)
    keep_v = np.repeat(~zero_face, counts)
    used = np.zeros(n, bool)
    used[faces[keep_v]] = True
    keep = np.flatnonzero(used if zero_face.any() else np.ones(n, bool))
    new = np.full(n, -1, dtype=np.int64)
    new[keep] = np.arange(len(keep))
    kc, kf = counts[~zero_face], new[faces[keep_v]]
    if raw is not None:
        gid = raw[keep]
    else:
        gid = shot.per_point_gid(vuv[keep_v], kf, len(keep))
    return shot.AnimMesh("input 2", int(len(keep)), kc, kf, gid), keep


def cook_shot(sop) -> None:
    np = _np()
    t0 = time.perf_counter()
    node = sop.parent()
    geo = sop.geometry()
    anim = sop.inputs()[0].geometry()       # input 0: RIG_TOPO
    geo.clear()
    rest_geo = sop.inputs()[1].geometry()
    scalp_geo = sop.inputs()[2].geometry()
    for name, default in (("rig_input", 0), ("rig_line", ""), ("rig_locks", 0), ("rig_moving", 0),
                          ("rig_at_rest", 0), ("rig_scalp_ok", 0), ("rig_match_s", 0.0), ("rig_frame_s", 0.0),
                          ("rig_matched_now", 0)):
        geo.addAttrib(hou.attribType.Global, name, default)
    geo.addArrayAttrib(hou.attribType.Global, "rig_info", hou.attribData.String)
    got = _anim_mesh(anim)
    if got is None:
        _write_lines(geo, [], {})
        return
    counts, faces, n, raw, vuv, sig = got
    data = _data(node)
    lay = _layout(data)
    lay_sig = repr((sorted((i, tuple(s)) for i, s in lay.slots.items()), lay.unpublished,
                    sorted((lk.id, lk.name) for lk in data.locks)))
    cached = _MATCH.get(node.sessionId())
    t_match = 0.0
    if cached is None or cached[0] != sig or cached[3] != lay_sig:
        t1 = time.perf_counter()
        mesh, keep = _build_mesh(counts, faces, n, raw, vuv)
        m = shot.match([mesh], lay, {lk.id: lk.name for lk in data.locks})
        t_match = time.perf_counter() - t1
        cached = (sig, m, keep, lay_sig)
        _MATCH[node.sessionId()] = cached
        geo.setGlobalAttribValue("rig_matched_now", 1)
    _sig, m, keep, _ls = cached
    P = _floats(anim, "P")[keep]
    rest = _frames_of_lines(rest_geo)
    fr = shot.solve_frame(m, P, rest)
    # Modelled-mesh locks never ride their tube: they go to rest here (skin-carried), and the network's mm branch puts
    # back those whose card is there this frame (ANIM_CARDS' mm_ok)
    mm_ids = set(modelled.modelled_ids(data.locks))
    rows = [(i, f) for i, f in sorted(fr.frames.items()) if i in rest and i not in mm_ids]
    cards = sop.inputs()[3].geometry() if len(sop.inputs()) > 3 and sop.inputs()[3] is not None else None
    mm_status = _card_status(cards) if mm_ids else {}
    mm_following = sum(1 for c, _w in mm_status.values() if c == modelled.FOLLOWS)
    # the scalp (input 4) at this frame: ANIM_SCALP's check (point count against the rest scalp, finite points)
    wired = len(node.inputs()) > 3 and node.inputs()[3] is not None
    scalp_ok = bool(wired and scalp_geo.findGlobalAttrib("deform_ok") is not None
                    and scalp_geo.attribValue("deform_ok"))
    scalp_text = ""
    if not scalp_ok:
        pts = _floats(scalp_geo, "P") if wired and len(scalp_geo.iterPoints()) else None
        rest_n = int(scalp_geo.attribValue("rest_points")) if scalp_geo.findGlobalAttrib("rest_points") else 0
        scalp_text = shot.scalp_line(pts, rest_n) or "the animated scalp cannot carry the roots at this frame"
    line, info = shot.shot_lines(m, _kinds(data), fr, scalp_text)
    if mm_status:
        mm_line, mm_info = modelled.lines(mm_status, {lk.id: lk.name for lk in data.locks})
        line = "; ".join(x for x in (line, mm_line) if x)
        info = list(info) + mm_info
    _write_lines(geo, rows, {})
    geo.addAttrib(hou.attribType.Global, "mm_following", 0)
    geo.setGlobalAttribValue("mm_following", int(mm_following))
    geo.setGlobalAttribValue("rig_input", 1)
    geo.setGlobalAttribValue("rig_line", line)
    geo.setGlobalAttribValue("rig_info", info)
    geo.setGlobalAttribValue("rig_locks", len(m.locks))
    geo.setGlobalAttribValue("rig_moving", len(rows) + mm_following)
    geo.setGlobalAttribValue("rig_at_rest", max(len(m.locks) - len(rows) - mm_following, 0))
    geo.setGlobalAttribValue("rig_scalp_ok", int(scalp_ok))
    geo.setGlobalAttribValue("rig_match_s", float(t_match))
    geo.setGlobalAttribValue("rig_frame_s", float(time.perf_counter() - t0))


# ---------------------------------------------------------------------------
# W6: the sim fallback (plan 5.6, P11 (a): the hook only; the Vellum sim is the FX artist's)

def sim_lock_ids(data: model.GroomData) -> set:
    from tools.fx.grooming import config
    return {lk.id for lk in data.locks if lk.motion == config.MOTION_HOUDINI_SIM}


def cook_sim_rest(sop) -> None:
    """Input 0: rig_rest_frames. Per sim lock an open polyline of shot.SIM_ROOT_POINTS + R points at rest (the first
    the ring-0 centre, which VEX_SIM_GUIDES puts on the scalp), point `rest`, prim `lock_id` and `name`."""
    np = _np()
    node = sop.parent()
    geo = sop.geometry()
    rest_geo = sop.inputs()[0].geometry()
    geo.clear()
    geo.addAttrib(hou.attribType.Point, "rest", (0.0, 0.0, 0.0))
    geo.addAttrib(hou.attribType.Prim, "lock_id", -1)
    geo.addAttrib(hou.attribType.Prim, "name", "")
    data = _data(node)
    ids = sim_lock_ids(data)
    if not ids:
        return
    names = {lk.id: lk.name for lk in data.locks}
    rest = _frames_of_lines(rest_geo)
    rows = [(i, rest[i].centre) for i in sorted(ids) if i in rest]
    if not rows:
        return
    pts = np.concatenate([np.concatenate([c[:shot.SIM_ROOT_POINTS], c]) for _i, c in rows]).astype(np.float32)
    geo.createPoints([hou.Vector3()] * len(pts))
    geo.setPointFloatAttribValuesFromString("P", pts.tobytes())
    geo.setPointFloatAttribValuesFromString("rest", pts.tobytes())
    at, all_pts = 0, geo.points()
    for _i, c in rows:
        poly = geo.createPolygon(is_closed=False)
        for k in range(len(c) + shot.SIM_ROOT_POINTS):
            poly.addVertex(all_pts[at + k])
        at += len(c) + shot.SIM_ROOT_POINTS
    geo.setPrimIntAttribValues("lock_id", [int(i) for i, _c in rows])
    geo.setPrimStringAttribValues("name", [names.get(i, f"lock {i}") for i, _c in rows])


def _lines_by_lock(geo) -> dict:
    """{lock id: (N, 3) points} of a polyline geometry with prim `lock_id` (the first prim of an id wins)."""
    np = _np()
    out = {}
    if geo is None or geo.findPrimAttrib("lock_id") is None or not len(geo.iterPoints()):
        return out
    P = _floats(geo, "P")
    for prim, lid in zip(geo.iterPrims(), geo.primIntAttribValues("lock_id")):
        if int(lid) in out:
            continue
        out[int(lid)] = P[[v.point().number() for v in prim.vertices()]]
    return out


def cook_sim(sop) -> None:
    """Inputs: 0 RIG_SHOT, 1 rig_rest_frames, 2 the simmed guides (input 4, IN_SIM), 3 SIM_GUIDES (this frame's
    guides). Writes RIG_SHOT's lines with each sim lock's frames from its simmed guide, its details copied, the panel
    line and node info extended, and `sim_following` / `sim_locks`."""
    node = sop.parent()
    geo = sop.geometry()
    shot_geo = sop.inputs()[0].geometry()
    geo.clear()
    frames = _frames_of_lines(shot_geo)
    rest = _frames_of_lines(sop.inputs()[1].geometry())
    sims = _lines_by_lock(sop.inputs()[2].geometry())
    guides = _lines_by_lock(sop.inputs()[3].geometry())
    data = _data(node)
    names = {lk.id: lk.name for lk in data.locks}
    marked = {i: names.get(i, f"lock {i}") for i in sim_lock_ids(data) if i in rest}
    following, missing, refused = [], [], {}
    for i in sorted(marked):
        if i not in sims:
            missing.append(i)
            continue
        if i not in guides:
            refused[i] = "no guide on output 4"
            continue
        c, why = shot.sim_centres(sims[i], guides[i])
        if c is None or len(c) != len(rest[i].centre):
            refused[i] = why or "another ring count than its tube"
            continue
        frames[i] = shot.sim_frames(c, frames.get(i, rest[i]), rest[i])
        following.append(i)
    for a in shot_geo.globalAttribs():
        if a.isArrayType():
            geo.addArrayAttrib(hou.attribType.Global, a.name(), a.dataType(), a.size())
        else:
            geo.addAttrib(hou.attribType.Global, a.name(), a.defaultValue())
        geo.setGlobalAttribValue(a.name(), shot_geo.attribValue(a.name()))
    _write_lines(geo, sorted(frames.items()), {})
    line, info = shot.sim_lines(marked, following, missing, refused, True)
    geo.addAttrib(hou.attribType.Global, "sim_following", 0)
    geo.addAttrib(hou.attribType.Global, "sim_locks", 0)
    geo.setGlobalAttribValue("sim_following", len(following))
    geo.setGlobalAttribValue("sim_locks", len(marked))
    if geo.findGlobalAttrib("rig_line") is not None:
        old = str(geo.attribValue("rig_line"))
        geo.setGlobalAttribValue("rig_line", "; ".join(x for x in (old, line) if x))
        geo.setGlobalAttribValue("rig_info", list(geo.attribValue("rig_info")) + info)
        if geo.attribValue("rig_input"):
            moving = len(frames) + (int(geo.attribValue("mm_following"))
                                    if geo.findGlobalAttrib("mm_following") is not None else 0)
            geo.setGlobalAttribValue("rig_moving", moving)
            geo.setGlobalAttribValue("rig_at_rest", max(int(geo.attribValue("rig_locks")) - moving, 0))


# ---------------------------------------------------------------------------
# Motion "Modelled mesh" per lock (the user's ask, 2026-12-14; rules in tools/fx/grooming/modelled.py)

def cook_mm_locks(sop) -> None:
    """`MM_LOCKS` (input 0 SPINES, so it recooks with the data): detail `mm_count`, `mm_ids`, the blast group of
    those locks' strands `mm_group`, and per lock id (arrays as long as the highest id + 1) W5's root zone of its kind
    `mm_z0`, `mm_zb`, `mm_share`. No geometry: the switches read `mm_count` to keep every modelled-mesh node uncooked
    while no lock is set so (main's network as it was)."""
    geo = sop.geometry()
    geo.clear()
    data = _data(sop.parent())
    ids = modelled.modelled_ids(data.locks)
    zones = modelled.zones(ids, _kinds(data))
    n = (max(ids) + 1) if ids else 0
    z0, zb, share = [0.0] * n, [0.0] * n, [0] * n
    for i, (a, b, sh) in zones.items():
        z0[i], zb[i], share[i] = float(a), float(b), int(sh)
    geo.addAttrib(hou.attribType.Global, "mm_count", 0)
    geo.addAttrib(hou.attribType.Global, "mm_group", "")
    geo.addArrayAttrib(hou.attribType.Global, "mm_ids", hou.attribData.Int)
    geo.addArrayAttrib(hou.attribType.Global, "mm_z0", hou.attribData.Float)
    geo.addArrayAttrib(hou.attribType.Global, "mm_zb", hou.attribData.Float)
    geo.addArrayAttrib(hou.attribType.Global, "mm_share", hou.attribData.Int)
    geo.setGlobalAttribValue("mm_count", len(ids))
    # an empty Blast group deletes everything: a group no strand is in while no lock is set
    geo.setGlobalAttribValue("mm_group", " ".join(f"@lock_id=={i}" for i in ids) or "@lock_id==-1")
    geo.setGlobalAttribValue("mm_ids", ids)
    geo.setGlobalAttribValue("mm_z0", z0)
    geo.setGlobalAttribValue("mm_zb", zb)
    geo.setGlobalAttribValue("mm_share", share)


def _strings(geo, name: str, cls: str = "point") -> list:
    if cls == "point":
        return list(geo.pointStringAttribValues(name)) if geo.findPointAttrib(name) is not None else \
            [""] * len(geo.iterPoints())
    return list(geo.primStringAttribValues(name)) if geo.findPrimAttrib(name) is not None else \
        [""] * len(geo.iterPrims())


def cook_cards(sop) -> None:
    """`ANIM_CARDS`, per frame. Inputs: 0 the card part of input 2 (faces without groom_id, point `mm_name` = their
    mesh's name), 1 the rest hair mesh (`mesh_pu`'s points with `piece` and `mm_name`), 2 SPINES, 3 MM_LOCKS.
    Writes the rest hair mesh's points with the animated cards' places (`modelled.card_points`; rest where a card mesh
    is missing), so `mm_piece_fit` reads it as `piece_fit` reads ANIM_HAIR; detail `mm_ok` (per lock id, 1 = follows
    its card this frame), `mm_ids` / `mm_codes` / `mm_whys` (`modelled.lock_status`) and `mm_following`. Empty while
    no lock is on Modelled mesh."""
    np = _np()
    geo = sop.geometry()
    geo.clear()
    ins = sop.inputs()
    mm = ins[3].geometry()
    for name, data_type in (("mm_ok", hou.attribData.Int), ("mm_ids", hou.attribData.Int),
                            ("mm_codes", hou.attribData.String), ("mm_whys", hou.attribData.String)):
        geo.addArrayAttrib(hou.attribType.Global, name, data_type)
    geo.addAttrib(hou.attribType.Global, "mm_following", 0)
    ids = [int(i) for i in mm.attribValue("mm_ids")] if mm.findGlobalAttrib("mm_ids") is not None else []
    if not ids:
        return
    anim = ins[0].geometry()
    anim_P = _floats(anim, "P") if len(anim.iterPoints()) else np.zeros((0, 3))
    anim_names = tuple(_strings(anim, "mm_name"))
    # the rest side (inputs 1, 2) and the name match do not change from frame to frame: kept per node while those
    # inputs have not cooked again and input 2's names are the same (W8 F3, t220)
    rest_key = (ins[1].sessionId(), ins[1].cookCount(), ins[2].sessionId(), ins[2].cookCount(), tuple(ids))
    kept = _CARDS.get(sop.sessionId())
    if kept is None or kept["rest_key"] != rest_key:
        kept = {"rest_key": rest_key, **_cards_rest(ins[1].geometry(), ins[2].geometry(), ids)}
        _CARDS[sop.sessionId()] = kept
    if kept.get("anim_names") != anim_names:
        kept["anim_names"] = anim_names
        kept["index"] = modelled.card_index(kept["rest_names"], anim_names)
    rest_names, piece_points, drawn = kept["rest_names"], kept["piece_points"], kept["drawn"]
    P, covered, by_name = modelled.card_points(rest_names, anim_names, anim_P, kept["rest_P"], index=kept["index"])
    status = modelled.lock_status(ids, piece_points, drawn, covered, P, rest_names, by_name)
    ok = [0] * (max(ids) + 1)
    for i, (code, _why) in status.items():
        ok[i] = int(code == modelled.FOLLOWS)
    _blank_points(geo, len(P))
    geo.setPointFloatAttribValuesFromString("P", np.nan_to_num(P).astype(np.float32).tobytes())
    geo.setGlobalAttribValue("mm_ok", ok)
    geo.setGlobalAttribValue("mm_ids", sorted(status))
    geo.setGlobalAttribValue("mm_codes", [status[i][0] for i in sorted(status)])
    geo.setGlobalAttribValue("mm_whys", [status[i][1] for i in sorted(status)])
    geo.setGlobalAttribValue("mm_following", sum(ok))


def _cards_rest(rest, spines, ids) -> dict:
    """cook_cards' rest side: the rest hair mesh's P and mesh names, each Modelled-mesh lock's piece points and the
    drawn ones."""
    np = _np()
    rest_P = _floats(rest, "P")
    piece_of_point = np.asarray(rest.pointIntAttribValues("piece")) if rest.findPointAttrib("piece") is not None \
        else np.full(len(rest_P), -1)
    lock_ids = spines.primIntAttribValues("lock_id")
    pa = "mesh_piece" if spines.findPrimAttrib("mesh_piece") is not None else "piece"
    pieces = spines.primIntAttribValues(pa) if spines.findPrimAttrib(pa) is not None else [-1] * len(lock_ids)
    drawn_v = spines.primIntAttribValues("drawn") if spines.findPrimAttrib("drawn") is not None else [0] * len(lock_ids)
    want = set(ids)
    piece_points, drawn = {}, set()
    for lid, pc, dr in zip(lock_ids, pieces, drawn_v):
        if lid not in want:
            continue
        if dr:
            drawn.add(lid)
        elif pc >= 0:
            piece_points[lid] = np.flatnonzero(piece_of_point == pc)
    return {"rest_P": rest_P, "rest_names": _strings(rest, "mm_name"), "piece_points": piece_points, "drawn": drawn}


def _blank_points(geo, n: int) -> None:
    """Add `n` points at the origin to `geo`, which holds no point (W8 F3, t220): `createPoints([Vector3()] * n)` took
    0.41 s a frame for Helen's 196,202 card points; one geometry of n points is made once and merged in (~0.01 s)."""
    blank = _BLANK.get(n)
    if blank is None:
        blank = hou.Geometry()
        blank.createPoints([(0.0, 0.0, 0.0)] * n)
        _BLANK.clear()
        _BLANK[n] = blank
    geo.merge(blank)


def _card_status(geo) -> dict:
    """{lock id: (code, why)} from ANIM_CARDS' detail; {} without it."""
    if geo is None or geo.findGlobalAttrib("mm_ids") is None:
        return {}
    return {int(i): (c, w) for i, c, w in zip(geo.attribValue("mm_ids"), geo.attribValue("mm_codes"),
                                               geo.attribValue("mm_whys"))}


def sim_wired(node) -> bool:
    return len(node.inputs()) > 4 and node.inputs()[4] is not None


# ---------------------------------------------------------------------------
# the panel

def shot_status(node) -> dict:
    """{"rig": input 2 holds a rig mesh, "line": the panel's line ("" when every lock follows its tube and the scalp
    is good), "info": the node info's list, "locks", "moving", "at_rest", "modelled": {lock id: (code, why)} of the
    Modelled-mesh locks (`modelled.lock_status`)}. Cooks only RIG_TOPO's check for a shot
    of the v0.2b kind (an animated modelled mesh), RIG_SHOT for a rig mesh."""
    out = {"rig": False, "line": "", "info": [], "locks": 0, "moving": 0, "at_rest": 0, "modelled": {}}
    if not (len(node.inputs()) > 2 and node.inputs()[2] is not None):
        return out
    topo = node.node(NODE_RIG_TOPO)
    if topo is None:
        return out                          # an HDA built before W5
    try:
        topo.cook()
        g = topo.geometry()
        if g.findGlobalAttrib("rig_input") is None or not g.attribValue("rig_input"):
            return out
        sh = node.node(NODE_RIG_SIM) if sim_wired(node) and node.node(NODE_RIG_SIM) else node.node(NODE_RIG_SHOT)
        sh.cook()
        g = sh.geometry()
    except hou.Error:
        return out
    out.update({"rig": True, "line": str(g.attribValue("rig_line")), "info": list(g.attribValue("rig_info")),
                "locks": int(g.attribValue("rig_locks")), "moving": int(g.attribValue("rig_moving")),
                "at_rest": int(g.attribValue("rig_at_rest"))})
    # Motion Modelled mesh: each such lock's card status this frame, from ANIM_CARDS, which RIG_SHOT has just cooked
    # (its input 3): nothing extra is cooked. {} on an HDA before it or with no lock on Modelled mesh
    cards = node.node(NODE_ANIM_CARDS)
    if cards is not None:
        try:
            out["modelled"] = _card_status(cards.geometry())
        except hou.Error:
            pass
    return out


def is_rig_input(node) -> bool:
    return shot_status(node)["rig"]


__all__ = ["cook_rest_frames", "cook_shot", "cook_sim_rest", "cook_sim", "sim_lock_ids", "sim_wired",
           "shot_status", "is_rig_input"]

