"""Measures shared by accept_v02b.py and accept_v02b_shot.py (hython; not collected by pytest).

Everything here is written apart from the tool's code where it judges the tool: the carry rule a strand or a mesh
point is held to (`carry`), where a lock's strands lie across it (`spread`), the bend a check asks for (`bend`).
Places are in the node's space (scene units) unless a name says cm."""
from __future__ import annotations

import math

import hou
import numpy as np


def strands(geo, unit: float) -> dict[int, list[tuple[int, np.ndarray]]]:
    """{lock id: [(strand id, points cm (n, 3))]} of a strand geometry (GROOM_REST / GROOM)."""
    from apps.houdini import grooming_masks as gm
    P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(np.float64) * unit
    vp, vpt = gm._vertex_tables(geo)
    order = np.argsort(vp, kind="stable")
    lock = np.frombuffer(geo.primIntAttribValuesAsString("lock_id"), np.int32)
    sid = np.frombuffer(geo.primIntAttribValuesAsString("id"), np.int32) if geo.findPrimAttrib("id") \
        else np.arange(len(lock), dtype=np.int32)
    nv = np.bincount(vp, minlength=len(lock))
    s = np.concatenate([[0], np.cumsum(nv)])
    pts = P[vpt[order]]
    out: dict[int, list] = {}
    for k in range(len(lock)):
        out.setdefault(int(lock[k]), []).append((int(sid[k]), pts[s[k]:s[k + 1]]))
    return out


def rows(node, name: str) -> dict:
    """{lock id: P, tangent, axis} of an inner spine node (SPINES_MEASURED / SPINES), scene units."""
    from apps.houdini import grooming_adapter as ga
    n = node.node(name)
    n.cook()
    return ga._spine_rows(n.geometry())


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def frames_at(row: dict, u: np.ndarray):
    """(c, t, a, m) of a spine at parameters u (by point index, as VEX primuv on an open polyline): the frame made
    square (tangent, width axis, thickness axis)."""
    P, T, A = row["P"], row["tangent"], row["axis"]
    n = len(P)
    x = np.clip(np.asarray(u, dtype=float), 0, 1) * (n - 1)
    j = np.minimum(np.floor(x).astype(int), n - 2)
    f = (x - j)[:, None]
    c = P[j] * (1 - f) + P[j + 1] * f
    t = _unit(T[j] * (1 - f) + T[j + 1] * f)
    a = A[j] * (1 - f) + A[j + 1] * f
    a = _unit(a - t * np.sum(a * t, axis=1, keepdims=True))
    return c, t, a, np.cross(t, a)


def nearest_u(X: np.ndarray, P: np.ndarray) -> np.ndarray:
    """Each point's parameter (by point index) at its nearest place on polyline P."""
    a, b = P[:-1], P[1:]
    ab = b - a
    l2 = np.maximum((ab ** 2).sum(1), 1e-18)
    out = np.empty(len(X))
    for i in range(0, len(X), 4000):
        x = X[i:i + 4000]
        t = np.clip(((x[:, None, :] - a[None]) * ab[None]).sum(-1) / l2[None], 0, 1)
        d = np.linalg.norm(x[:, None, :] - (a[None] + t[..., None] * ab[None]), axis=-1)
        j = d.argmin(1)
        out[i:i + 4000] = (j + t[np.arange(len(j)), j]) / (len(P) - 1)
    return out


def carry(X: np.ndarray, u: np.ndarray, before: dict, after: dict) -> np.ndarray:
    """Points X lying at parameters u of the spine `before`, put on the spine `after` by the same offset in its
    frame: the "same bend carried" (the plan's carry rule)."""
    c0, t0, a0, m0 = frames_at(before, u)
    c1, t1, a1, m1 = frames_at(after, u)
    d = X - c0
    return c1 + t1 * np.sum(d * t0, 1, keepdims=True) + a1 * np.sum(d * a0, 1, keepdims=True) \
        + m1 * np.sum(d * m0, 1, keepdims=True)


def poly_dist(X: np.ndarray, C: np.ndarray) -> np.ndarray:
    a, b = C[:-1], C[1:]
    ab = b - a
    l2 = np.maximum((ab ** 2).sum(1), 1e-18)
    t = np.clip(((X[:, None, :] - a[None]) * ab[None]).sum(-1) / l2[None], 0, 1)
    return np.linalg.norm(X[:, None, :] - (a[None] + t[..., None] * ab[None]), axis=-1).min(1)


def follow(before: list, after: list, row0: dict, row1: dict, unit: float) -> dict:
    """How far the edited lock's strands (`after`, cm) lie from the unedited ones (`before`, cm) carried by the
    bend: each point's distance to the carried strand of the same id. cm."""
    old = {sid: P for sid, P in before}
    res = []
    for sid, P in after:
        if sid not in old:
            continue
        X = old[sid] / unit
        C = carry(X, nearest_u(X, row0["P"]), row0, row1) * unit
        res.append(poly_dist(P, C))
    d = np.concatenate(res) if res else np.zeros(0)
    q = (lambda p: float(np.percentile(d, p))) if len(d) else (lambda p: None)
    return {"strands": len(res), "points": int(len(d)), "p50_cm": q(50), "p95_cm": q(95), "max_cm": q(100)}


def spread(lock_strands: list, row: dict, unit: float, stations=(0.3, 0.5, 0.7, 0.9), band: float = 0.025) -> dict:
    """Where the lock's strand points lie across it at each station (a share of its spine): the standard
    deviation of their offsets along the width axis and along the thickness axis there, cm."""
    X = np.concatenate([P for _sid, P in lock_strands]) / unit
    u = nearest_u(X, row["P"])
    out = {}
    for s in stations:
        sel = np.abs(u - s) <= band
        if sel.sum() < 10:
            out[str(s)] = None
            continue
        c, t, a, m = frames_at(row, u[sel])
        d = X[sel] - c
        out[str(s)] = {"width_cm": float(np.std(np.sum(d * a, 1)) * unit),
                       "thick_cm": float(np.std(np.sum(d * m, 1)) * unit), "points": int(sel.sum())}
    return out


def extent(lock_strands: list, row: dict, unit: float, stations=(0.3, 0.5, 0.7, 0.9), band: float = 0.025) -> dict:
    """The hair's width and thickness at each station: the 2nd to the 98th percentile of the offsets across, cm."""
    X = np.concatenate([P for _sid, P in lock_strands]) / unit
    u = nearest_u(X, row["P"])
    out = {}
    for s in stations:
        sel = np.abs(u - s) <= band
        if sel.sum() < 10:
            out[str(s)] = None
            continue
        c, t, a, m = frames_at(row, u[sel])
        d = X[sel] - c
        w, th = np.sum(d * a, 1), np.sum(d * m, 1)
        out[str(s)] = {"width_cm": float((np.percentile(w, 98) - np.percentile(w, 2)) * unit),
                       "thick_cm": float((np.percentile(th, 98) - np.percentile(th, 2)) * unit)}
    return out


def measured_handles(row: dict, K: int) -> np.ndarray:
    """The measured spine's K handles in its root frame (what "no edit" would store), computed here."""
    P, T, A = row["P"], row["tangent"], row["axis"]
    S = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    s = np.linspace(0, S[-1], K)
    j = np.clip(np.searchsorted(S, s, side="right") - 1, 0, len(P) - 2)
    f = ((s - S[j]) / np.maximum(S[j + 1] - S[j], 1e-12))[:, None]
    marks = P[j] * (1 - f) + P[j + 1] * f
    t0 = _unit(T[0])
    a0 = _unit(A[0] - t0 * np.dot(A[0], t0))
    R = np.stack([t0, a0, np.cross(t0, a0)])
    H = (marks - P[0]) @ R.T
    H[0] = 0.0
    return H


def bend(row: dict, K: int, cm: float, unit: float) -> np.ndarray:
    """Handles (root frame) of the measured spine with its far part pushed `cm` along the width axis, growing as
    (k / (K - 1))^2: the tip moves `cm` (the spike's q3 bend)."""
    H = measured_handles(row, K)
    for k in range(1, K):
        H[k, 1] += cm / unit * (k / (K - 1)) ** 2
    return H


def turn(row: dict, K: int, degrees: float) -> np.ndarray:
    """Handles (root frame) of the measured spine turned about its root round the thickness axis."""
    H = measured_handles(row, K)
    a = math.radians(degrees)
    Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    return H @ Rz.T


def to_skin_cm(points, scalp_geo, unit: float, limit: int = 400) -> np.ndarray:
    """Distance of (up to `limit` of) these points (node space) to a surface geometry, cm."""
    pts = np.asarray(points, dtype=float)
    step = max(1, len(pts) // limit)
    out = []
    for x in pts[::step]:
        pr, u, v, _ = scalp_geo.nearestPrim(hou.Vector3(*x))
        if pr is not None:
            out.append((hou.Vector3(*x) - pr.positionAtInterior(u, v)).length() * unit)
    return np.array(out)


def bare_spot(node, unit: float, group: str = "") -> tuple[np.ndarray, np.ndarray]:
    """(place on the rest scalp, its normal): the centre of the fine scalp prim farthest from every lock's root
    (prims under 0.001 cm2, Helen's sliver band by the ears, left out), the spike's rule for a drawn lock's place.
    `group`: only among the prims a lock of that group owns (the spike's lock lay on hair_back skin)."""
    from apps.houdini import grooming_masks as gm
    geo = node.node("SCALP_REGIONS").geometry()
    vp, vpt = gm._vertex_tables(geo)
    P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(np.float64)
    n = geo.intrinsicValue("primitivecount")
    cnt = np.bincount(vp, minlength=n)
    cen = np.stack([np.bincount(vp, weights=P[vpt, k], minlength=n) for k in range(3)], 1) / np.maximum(cnt, 1)[:, None]
    area = np.frombuffer(geo.primFloatAttribValuesAsString("area_cm2"), np.float32)
    sp = rows(node, "SPINES")
    roots = np.array([r["P"][0] for r in sp.values()])
    d = np.sqrt(((cen[:, None, :] - roots[None]) ** 2).sum(-1)).min(1)
    d[area < 0.001] = -1
    if group:
        from apps.houdini import grooming_adapter as ga
        mine = {lk.id for lk in ga.read_data(node).locks if lk.group == group}
        owners = geo.primIntListAttribValues("lock_owners")
        d[[not any(o in mine for o in own) for own in owners]] = -1
    k = int(np.argmax(d))
    scalp = node.node("IN_SCALP").geometry()
    pr, u, v, _ = scalp.nearestPrim(hou.Vector3(*cen[k]))
    return np.array(pr.positionAtInterior(u, v)), np.array(pr.normal())


def drawn_stroke(root, normal, length_cm: float, unit: float, n: int = 16) -> list:
    """A stroke from `root` out along the skin's normal and falling (gravity -y), about `length_cm` long."""
    nrm = _unit(np.asarray(normal, dtype=float))
    down = np.array([0.0, -1.0, 0.0])
    side = down - nrm * np.dot(down, nrm)
    pts = [np.asarray(root) + (nrm * 0.55 * s + _unit(side) * 0.85 * s * s) * length_cm / unit
           for s in np.linspace(0, 1, n)]
    return [list(map(float, p)) for p in pts]


# ---------------------------------------------------------------------------
# tilt (the Edit points redesign, B2'): the measures of t91 S4 (`s4_analyse.py`), written apart from the tool's code.
# Expected values come from logic.tilt_at (B1's rule), never from the VEX.
# ---------------------------------------------------------------------------

def arc_param(P: np.ndarray, share: float) -> float:
    """The parameter (by point index, as `nearest_u`) where polyline P has `share` of its arc length."""
    L = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    x = float(np.interp(min(max(share, 0.0), 1.0) * L[-1], L, np.arange(len(P))))
    return x / (len(P) - 1)


def _crossing(u: np.ndarray, s: float):
    """Fractional point index where a strand's spine parameters `u` first cross `s` (None: it does not)."""
    for i in range(len(u) - 1):
        a, b = u[i], u[i + 1]
        if (a - s) * (b - s) <= 0 and a != b:
            return i + (s - a) / (b - a)
    return None


def _at(P: np.ndarray, x: float):
    i = min(int(math.floor(x)), len(P) - 2)
    f = x - i
    return P[i] * (1 - f) + P[i + 1] * f, _unit(P[i + 1] - P[i])


def _signed(a, b, t) -> float:
    """Signed angle (deg) about t from a to b."""
    return math.degrees(math.atan2(float(np.dot(np.cross(a, b), t)), float(np.dot(a, b))))


def _major(X, t):
    Y = X - t[None] * (X @ t)[:, None]
    w, V = np.linalg.eigh(Y.T @ Y / max(len(Y), 1))
    return V[:, 2]


def tilt_crossings(unt_rest: dict, til_rest: dict, row_cm: dict, share: float) -> dict:
    """{strand id: (crossing index untilted, tilted)}: where each strand's REST points cross the station at `share` of
    the measured spine's arc length (`row_cm` its P in cm), by the nearest place on the spine."""
    P = np.asarray(row_cm["P"], dtype=float)
    s = arc_param(P, share)
    out = {}
    for sid in sorted(set(unt_rest) & set(til_rest)):
        a = _crossing(nearest_u(unt_rest[sid], P), s)
        b = _crossing(nearest_u(til_rest[sid], P), s)
        if a is not None and b is not None:
            out[sid] = (a, b)
    return out


def section_turn(unt: dict, til: dict, xs: dict, tangent=None) -> dict | None:
    """The turn (deg) of the cross-section from the untilted lock to the tilted one at one station: `xs` from
    `tilt_crossings` (the same fractional point index is read at a frame: a strand keeps its point count); the
    tangent given (rest: the measured spine's) or the untilted strands' mean direction there (a frame). `per_id`
    the median signed angle about the tangent from each strand's offset (untilted, from the section's centre) to
    the same strand's (tilted), strands over 30 % of the section's largest offset; `pca` the major axes' angle
    (mod 180)."""
    pu, pt, du = [], [], []
    for sid, (xu, xt) in xs.items():
        if sid in unt and sid in til:
            a, da = _at(unt[sid], xu)
            b, _ = _at(til[sid], xt)
            pu.append(a)
            pt.append(b)
            du.append(da)
    if len(pu) < 8:
        return None
    pu, pt, du = np.array(pu), np.array(pt), np.array(du)
    t = _unit(np.asarray(tangent, dtype=float)) if tangent is not None else _unit(du.mean(0))
    ou, ot = pu - pu.mean(0), pt - pt.mean(0)
    ou -= t[None] * (ou @ t)[:, None]
    ot -= t[None] * (ot @ t)[:, None]
    r = np.linalg.norm(ou, axis=1)
    sel = np.nonzero(r > 0.3 * r.max())[0]
    per = [_signed(ou[i], ot[i], t) for i in sel]
    pca = (_signed(_major(ou, t), _major(ot, t), t) + 90.0) % 180.0 - 90.0
    return {"per_id_deg": float(np.median(per)), "per_id_iqr": float(np.percentile(per, 75) - np.percentile(per, 25)),
            "pca_deg": float(pca), "n": int(len(pu)), "section_cm": float(2 * r.max())}


def rest_tangent(row_cm: dict, share: float) -> np.ndarray:
    """The measured spine's tangent at `share` of its arc length."""
    _c, t, _a, _m = frames_at(row_cm, np.array([arc_param(np.asarray(row_cm["P"]), share)]))
    return t[0]


def under_skin(points_cm: np.ndarray, scalp_geo, unit: float, outward: float, below_cm: float, near_cm: float):
    """(signed distance cm to the scalp's surface along its normal there, distance cm) of each point; `outward` +1 or
    -1 turns the polygons' normal outward. A point is "under the scalp" when signed < -below_cm and its distance under
    near_cm (far points, past the scalp's edge, are left out: their nearest polygon's side says nothing)."""
    sd, dd = np.empty(len(points_cm)), np.empty(len(points_cm))
    for i, x in enumerate(np.asarray(points_cm, dtype=float) / unit):
        pr, u, v, _ = scalp_geo.nearestPrim(hou.Vector3(*x))
        q = np.array(pr.positionAtInterior(u, v))
        n = np.array(pr.normal()) * outward
        sd[i] = float(np.dot(x - q, n)) * unit
        dd[i] = float(np.linalg.norm(x - q)) * unit
    return sd, dd


def scalp_outward(scalp_geo) -> float:
    """+1 when the scalp polygons' normals point away from the head (from the scalp's centre), else -1."""
    P = np.frombuffer(scalp_geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float)
    c = P.mean(0)
    votes = 0.0
    prims = scalp_geo.prims()
    for pr in prims[::max(1, len(prims) // 400)]:
        votes += float(np.dot(np.array(pr.normal()), np.array(pr.positionAtInterior(0.5, 0.5)) - c))
    return 1.0 if votes >= 0 else -1.0


def strand_values(geo, attr: str) -> dict[int, list[tuple[int, np.ndarray]]]:
    """{lock id: [(strand id, values of a point float attribute (n,))]}, in the order of `strands`."""
    from apps.houdini import grooming_masks as gm
    V = np.frombuffer(geo.pointFloatAttribValuesAsString(attr), np.float32).astype(np.float64)
    vp, vpt = gm._vertex_tables(geo)
    order = np.argsort(vp, kind="stable")
    lock = np.frombuffer(geo.primIntAttribValuesAsString("lock_id"), np.int32)
    sid = np.frombuffer(geo.primIntAttribValuesAsString("id"), np.int32) if geo.findPrimAttrib("id") \
        else np.arange(len(lock), dtype=np.int32)
    s = np.concatenate([[0], np.cumsum(np.bincount(vp, minlength=len(lock)))])
    vals = V[vpt[order]]
    out: dict[int, list] = {}
    for k in range(len(lock)):
        out.setdefault(int(lock[k]), []).append((int(sid[k]), vals[s[k]:s[k + 1]]))
    return out


SKIN_SIDE_VEX = """// each strand point: its signed distance to the rest scalp along the nearest polygon's normal there (made
// outward by ch("outward")) and its distance, in scene units (accept_v02b_lib.skin_side)
int hp; vector huv;
float d = xyzdist(1, @P, hp, huv);
vector q = primuv(1, "P", hp, huv);
vector n = normalize(prim_normal(1, hp, huv)) * chf("outward");
f@skin_sd = dot(@P - q, n);
f@skin_d = d;
"""


def skin_side(node, unit: float, outward: float):
    """{lock id: [(strand id, signed cm, distance cm)]} of output 1 at rest against the rest scalp (IN_SCALP), by a
    point wrangle outside the HDA (Object Merges: a node outside a locked HDA cannot be wired to one inside it)."""
    net = node.parent()
    w = net.node("accept_skin_side")
    if w is None:
        m0 = net.createNode("object_merge", "accept_skin_hair")
        m0.parm("objpath1").set(node.node("GROOM_REST").path())
        m1 = net.createNode("object_merge", "accept_skin_scalp")
        m1.parm("objpath1").set(node.node("IN_SCALP").path())
        w = net.createNode("attribwrangle", "accept_skin_side")
        w.setInput(0, m0)
        w.setInput(1, m1)
        w.parm("class").set(2)
        w.addSpareParmTuple(hou.FloatParmTemplate("outward", "outward", 1, default_value=(1.0,)))
        w.parm("snippet").set(SKIN_SIDE_VEX)
    w.parm("outward").set(float(outward))
    w.cook(force=True)
    g = w.geometry()
    sd, dd = strand_values(g, "skin_sd"), strand_values(g, "skin_d")
    return {lid: [(sid, v * unit, dict(dd[lid])[sid] * unit) for sid, v in rows_] for lid, rows_ in sd.items()}
