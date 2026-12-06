"""Houdini side of MONO Lash (`mono::lash::0.1`, otls/mono_lash.hdalc). Spec: docs/plans/lash_v0_1.md.

The HDA's Python SOP `generate` calls cook(); its PythonModule is `from apps.houdini.lash_adapter import *`, so
every callback the HDA names is in __all__. The generator itself is tools/fx/lash/core.py (numpy, no hou).

Lids come from input 2 (curves: per eye an upper and a lower one, or one closed loop, drawn either way), else from
Lid Edges, an edge group (or a pattern such as `p12-13 p13-14`) on the skin: the edges where the lid meets the eye.
Per eye: the forward axis (the opening's plane, on the skin normal's side), the eye's width (corner to corner),
strands from core.generate_lid per lid; each root is moved onto the skin (nearest point) and the strand with it.
Output attributes are the groom's (as MONO Brow's), so the lashes join the Groom chain and its shading.
"""
import json
import os

import hou
import numpy as np

from tools.fx.lash.core import KEEP_OFF_MAX, chains, eye_axes, eyes_from_lines, generate_lid, lid_pair

__all__ = ["cook", "apply_preset", "cb_apply_preset", "on_created", "params", "PRESETS", "lid_lines"]

LIDS = (("upper", "up"), ("lower", "dn"))
RAMPS = ("length", "elevation", "curl", "fan", "density", "width")
SCALARS = ("count", "start", "end", "clumped", "clump_size", "clump_size_var", "clump_amount", "clump_amount_var",
           "stray", "stray_angle", "width_cm", "length_base", "curl_base", "elevation_min", "elevation_max",
           "fan_min", "fan_max")
PRESETS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "tools", "fx", "lash", "presets.json")
with open(PRESETS_FILE, encoding="utf-8") as _fh:
    PRESETS = json.load(_fh)
WIDTH_PROFILE = [(0.0, .6), (.15, 1.0), (.7, .7), (1.0, .08)]   # thick near the root, a fine tip
WARN_ATTRIB = "lash_warnings"   # detail string: the cook's warnings, shown in the HDA's Status parm
SKIN_GAP = .1      # an eye whose lid lines lie farther than this from the skin (x eye width, median) gets no lashes
LID_RINGS = 3      # prims kept around the lid lines' skin points for the nearest-point search
NEAR_REACH = .08   # a hit on the lid rings farther than half this (x the largest lid's extent): the whole skin


def _ramp_keys(node, name, n=21):
    r = node.parm(name).evalAsRamp()
    return [(float(u), r.lookup(float(u))) for u in np.linspace(0, 1, n)]


def params(node):
    """Per lid: the core's parameter dict from the HDA's parms."""
    out = {}
    for lid, pre in LIDS:
        P = {k: _ramp_keys(node, f"{pre}_{k}") for k in RAMPS}
        for k in SCALARS:
            P[k] = node.evalParm(f"{pre}_{k}")
        out[lid] = P
    return out


def _set_ramp(node, name, keys):
    keys = sorted(keys)
    node.parm(name).set(hou.Ramp([hou.rampBasis.Linear] * len(keys), [float(a) for a, _ in keys],
                                 [float(b) for _, b in keys]))


def apply_preset(node, name=None):
    """Set both lids' ramps and values from a preset (presets.json: the five AOV lashes), one undo step."""
    name = name or node.parm("preset").evalAsString()
    P = PRESETS[name]
    with hou.undos.group(f"Lash preset {name}"):
        for lid, pre in LIDS:
            for k in RAMPS:
                _set_ramp(node, f"{pre}_{k}", P[lid][k])
            for k in SCALARS:
                node.parm(f"{pre}_{k}").set(P[lid][k])


def cb_apply_preset(kwargs):
    """The Preset menu's callback: picking a preset applies it."""
    apply_preset(kwargs["node"])


def on_created(node):
    """A new node: the YN preset and the width profile (ramps have no defaults in a parm template)."""
    apply_preset(node, "YN")
    _set_ramp(node, "width_profile", WIDTH_PROFILE)


def _prim_points(prim):
    return np.array([v.point().position() for v in prim.vertices()], float)


def lid_lines(skin, curves, edge_pattern):
    """[(points, closed)] from the curves geometry (each prim a line), else from the skin's edges."""
    if curves is not None and curves.prims():
        out = []
        for pr in curves.prims():
            P = _prim_points(pr)
            closed = bool(getattr(pr, "isClosed", lambda: False)())
            out.append((P, closed))
        return out
    if not edge_pattern.strip():
        return []
    edges = skin.globEdges(edge_pattern)
    pairs = [(e.points()[0].number(), e.points()[1].number()) for e in edges]
    pos = {p.number(): p.position() for p in skin.points()}
    return [(np.array([pos[i] for i in path], float), closed) for path, closed in chains(pairs)]


def lid_skin(skin, lines, reach=NEAR_REACH, rings=LID_RINGS):
    """Per lid line, the skin's prims `rings` rings around the skin points it runs through, built anew (prim
    attribute `orig` = the prim's number on the skin). Returns (subs, owner, L, R): L the lines' points stacked,
    owner[i] the sub of L[i], R the distance past which a hit is looked up on the whole skin.
    hou.Geometry.nearestPrim tests every prim (5.1 ms a call on a 16,000-face head, 0.35 ms on the 970 prims within
    .08 of the lids). A root lies on its lid line, at most ROOT_BAND x the eye's width onto the lid, so the rings
    around the nearest lid line hold its nearest point (2 rings moved one of LD's roots, 3 none). Lid Edges are those
    skin points; curves made from the edge loops lie on them too."""
    L = np.vstack([ln for ln, _closed in lines])
    owner = np.concatenate([np.full(len(ln), j) for j, (ln, _closed) in enumerate(lines)])
    R = reach * max(float(np.ptp(ln, axis=0).max()) for ln, _closed in lines)
    P = np.array(skin.pointFloatAttribValues("P")).reshape(-1, 3)
    subs = []
    for ln, _closed in lines:
        keep, pts = set(), {int(np.argmin(((P - q) ** 2).sum(1))) for q in ln}
        for _ in range(rings):
            ring = {pr.number() for i in pts for pr in skin.point(i).prims()} - keep
            keep |= ring
            pts = {v.point().number() for n in ring for v in skin.prim(n).vertices()}
        keep = sorted(keep)
        nums = [[v.point().number() for v in skin.prim(n).vertices()] for n in keep]
        used = sorted({i for vs in nums for i in vs})
        at = {old: new for new, old in enumerate(used)}
        sub = hou.Geometry()
        sub.addAttrib(hou.attribType.Prim, "orig", 0)
        sub.createPoints([tuple(P[i]) for i in used])
        sub.createPolygons(tuple(tuple(at[i] for i in vs) for vs in nums), True)
        sub.setPrimIntAttribValues("orig", keep)
        subs.append(sub)
    return subs, owner, L, R


def write_strands(geo, W, hair_name, group, colour):
    """The strands gathered by `cook` into `geo`: points, one open polygon each, then every attribute in one call."""
    if not W["pts"]:
        return
    n = [len(p) for p in W["pts"]]
    X = np.vstack(W["pts"])
    geo.createPoints([tuple(x) for x in X.tolist()])
    ends = np.cumsum(n)
    geo.createPolygons(tuple(tuple(range(e - k, e)) for k, e in zip(n, ends.tolist())), False)
    geo.setPointFloatAttribValues("rest", X.ravel().tolist())
    geo.setPointFloatAttribValues("width", np.concatenate(W["width"]).tolist())
    geo.setPointFloatAttribValues("curveu", np.concatenate([np.linspace(0, 1, k) for k in n]).tolist())
    m = len(n)
    geo.setPrimStringAttribValues("name", [hair_name] * m)
    geo.setPrimStringAttribValues("group", [group] * m)
    geo.setPrimStringAttribValues("side", W["side"])
    geo.setPrimIntAttribValues("id", W["id"])
    geo.setPrimIntAttribValues("clumpid", W["clump"])
    geo.setPrimIntAttribValues("clump_id", W["clump"])
    geo.setPrimIntAttribValues("skinprim", W["skinprim"])
    geo.setPrimIntAttribValues("lash_lid", W["lid"])
    geo.setPrimFloatAttribValues("skinprimuv", np.ravel(W["skinprimuv"]).tolist())
    geo.setPrimFloatAttribValues("restroot", np.ravel(W["restroot"]).tolist())
    geo.setPrimFloatAttribValues("Cd", list(colour) * m)
    geo.setPrimFloatAttribValues("lash_u", [float(u) for u in W["lash_u"]])
    geo.setPrimFloatAttribValues("lash_turned", [float(t) for t in W["turned"]])


def cook(node):
    """Python SOP `generate`: input 0 skin (with smooth point N), 1 lid curves (optional)."""
    hda = node.parent()
    geo = node.geometry()
    geo.clear()
    ins = node.inputs()
    if not ins or ins[0] is None:
        raise hou.NodeError("Input 1: skin mesh. Lids: input 2 curves (per eye upper + lower, or one closed loop), "
                            "or Lid Edges, the edges on the skin where the lid meets the eye.")
    skin = ins[0].geometry()
    curves = ins[1].geometry() if len(ins) > 1 and ins[1] is not None else None
    lines = lid_lines(skin, curves, hda.evalParm("lid_edges"))
    if not lines:
        raise hou.NodeError("No lids: connect lid curves to input 2 or set Lid Edges (edges on the skin).")
    P = params(hda)
    seed = hda.evalParm("seed")
    npts = max(hda.evalParm("npts"), 3)
    unit_cm = max(hda.evalParm("unit_cm"), 1e-9)
    width_r = hda.parm("width_profile").evalAsRamp()
    colour = hda.parmTuple("color").eval()
    hair_name = hda.evalParm("hair_name") or "Eyelash"
    group = hda.evalParm("group_name") or "Lash"
    lm = hda.evalParm("length_mult")
    jitter = hda.evalParm("jitter")
    has_n = skin.findPointAttrib("N") is not None
    keep = hda.evalParm("keep_off_skin")

    A = {
        "name": geo.addAttrib(hou.attribType.Prim, "name", ""),
        "group": geo.addAttrib(hou.attribType.Prim, "group", ""),
        "side": geo.addAttrib(hou.attribType.Prim, "side", ""),
        "id": geo.addAttrib(hou.attribType.Prim, "id", 0),
        "clumpid": geo.addAttrib(hou.attribType.Prim, "clumpid", 0),
        "clump_id": geo.addAttrib(hou.attribType.Prim, "clump_id", 0),
        "skinprim": geo.addAttrib(hou.attribType.Prim, "skinprim", 0),
        "skinprimuv": geo.addAttrib(hou.attribType.Prim, "skinprimuv", (0.0, 0.0, 0.0)),
        "restroot": geo.addAttrib(hou.attribType.Prim, "restroot", (0.0, 0.0, 0.0)),
        "Cd": geo.addAttrib(hou.attribType.Prim, "Cd", (1.0, 1.0, 1.0)),
        "lid": geo.addAttrib(hou.attribType.Prim, "lash_lid", 0),
        "lash_u": geo.addAttrib(hou.attribType.Prim, "lash_u", 0.0),
        "turned": geo.addAttrib(hou.attribType.Prim, "lash_turned", 0.0),
        "width": geo.addAttrib(hou.attribType.Point, "width", 0.0),
        "rest": geo.addAttrib(hou.attribType.Point, "rest", (0.0, 0.0, 0.0)),
        "tightness": geo.addAttrib(hou.attribType.Point, "tightness", 0.0),
        "curveu": geo.addAttrib(hou.attribType.Point, "curveu", 0.0),
    }
    geo.addAttrib(hou.attribType.Global, "gl_shadeopencurves", 1)

    near_subs, near_owner, near_L, near_r = lid_skin(skin, lines)
    near_cache = {}

    def nearest(p):
        """(prim number on the skin, u, v, closest skin point); a strand's root never moves once made (keep_off,
        strays and the pull turn or pull about it), so each root is looked up once"""
        key = tuple(np.round(np.asarray(p, float), 9))
        hit = near_cache.get(key)
        if hit is None:
            near_skin = near_subs[near_owner[int(np.argmin(((near_L - p) ** 2).sum(1)))]]
            prim, u, v, _d = near_skin.nearestPrim(hou.Vector3(p))
            if prim is not None:
                hit = (prim.attribValue("orig"), u, v, np.array(prim.attribValueAtInterior("P", u, v)))
            if prim is None or np.linalg.norm(hit[3] - p) > .5 * near_r:     # far from the lids: the whole skin
                prim, u, v, _d = skin.nearestPrim(hou.Vector3(p))
                hit = (prim.number(), u, v, np.array(prim.attribValueAtInterior("P", u, v)))
            near_cache[key] = hit
        return hit

    def skin_n(p):
        pn, u, v, _q = nearest(p)
        prim = skin.prim(pn)
        n_ = np.array(prim.attribValueAtInterior("N", u, v)) if has_n else np.array(prim.normal())
        return n_ / max(np.linalg.norm(n_), 1e-9)

    hp, hn, huvw = hou.Vector3(), hou.Vector3(), hou.Vector3()
    profiles = {}

    def profile(n):
        """Width Profile at a strand's n points (root to tip), looked up once per point count"""
        if n not in profiles:
            profiles[n] = np.array([width_r.lookup(float(t)) for t in np.linspace(0, 1, n)])
        return profiles[n]

    def on_skin(pts):
        return pts + (nearest(pts[0])[3] - pts[0])

    def crosses(pts):
        """the strand, its root moved onto the skin, passes through the skin (past its first hundredth)"""
        q = on_skin(pts)
        seg = np.diff(q, axis=0)
        sl = np.linalg.norm(seg, axis=1)
        L = float(sl.sum())
        dirs = seg / np.maximum(sl, 1e-12)[:, None]
        for k in np.nonzero(sl >= 1e-12)[0]:
            o = q[k] + dirs[k] * (L * .01 if k == 0 else 0.0)
            if skin.intersect(hou.Vector3(o), hou.Vector3(dirs[k]), hp, hn, huvw, min_hit=0.0, max_hit=float(sl[k])) >= 0:
                return True
        return False

    # what the strands write, gathered and set in one call per attribute (a call per point was ~0.1 s of a cook)
    W = {k: [] for k in ("pts", "width", "side", "id", "clump", "skinprim", "skinprimuv", "restroot", "lid", "lash_u",
                         "turned")}
    sid = 0
    clump_base = 0
    stuck = 0
    bare = []
    for ei, eye in enumerate(eyes_from_lines(lines)):
        U, D = lid_pair(eye["upper"], eye["lower"])   # Start / End past a corner run on along the other lid
        # no skin under this eye's lids (the skin blasted down to the other eye): every root would land on the one
        # nearest skin point left, a tuft at the other eye's corner; make none and say so
        lid_pts = np.vstack([U.P[::10], D.P[::10]])
        gap = float(np.median([np.linalg.norm(nearest(p)[3] - p) for p in lid_pts]))
        eye_w = float(np.linalg.norm(U.P[-1] - U.P[0]))
        if gap > SKIN_GAP * eye_w:
            bare.append(f"{eye['side']} ({gap / eye_w:.1f} x its width)")
            continue
        hint = np.mean([skin_n(p) for p in np.vstack([U.P[::20], D.P[::20]])], axis=0)
        f0, centre = eye_axes(U, D, hint)
        width = float(np.linalg.norm(U.P[-1] - U.P[0]))
        for li, (lid, pre) in enumerate(LIDS):
            rng = np.random.default_rng(seed + 1009 * ei + 101 * li)
            S = generate_lid(U if lid == "upper" else D, f0, centre, P[lid], width, rng, npts=npts,
                             length_mult=lm, jitter=jitter, crosses=crosses if keep else None)
            w_lid = P[lid]["width_cm"] / unit_cm
            for st in S:
                stuck += st["crossing"]
                pts = st["pts"]
                spn, su, sv, root = nearest(pts[0])
                W["pts"].append(pts + (root - pts[0]))   # the root on the skin, the strand moved with it
                W["width"].append(w_lid * st["thick"] * profile(len(pts)))
                W["side"].append(eye["side"])
                W["id"].append(sid)
                W["clump"].append(clump_base + st["clump"])
                W["skinprim"].append(spn)
                W["skinprimuv"].append((float(su), float(sv), 0.0))
                W["restroot"].append(tuple(root))
                W["lid"].append(li)
                W["lash_u"].append(st["u"])
                W["turned"].append(st["turned"])
                sid += 1
            clump_base += max([st["clump"] for st in S], default=-1) + 1
    write_strands(geo, W, hair_name, group, colour)
    warn = []
    if bare:
        warn.append("No lashes on eye " + ", ".join(bare) + ": its lid lines are that far from the skin (input 1). "
                    "Keep the skin under both eyes' lids, or give only this eye's lid curves.")
    if stuck:
        warn.append(f"{stuck} lashes still pass through the skin after turning {KEEP_OFF_MAX:.0f} deg off it.")
    # a warning added here stays on this inner node (a locked HDA passes none up): the HDA's Status parm reads this
    # detail attribute, and the output drops it
    geo.addAttrib(hou.attribType.Global, WARN_ATTRIB, "")
    geo.setGlobalAttribValue(WARN_ATTRIB, " ".join(warn))
    for w in warn:
        node.addWarning(w)
