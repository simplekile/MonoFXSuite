"""Houdini side of MONO Brow (`mono::brow::0.1`, otls/mono_brow.hdalc). Spec: docs/plans/brow_v0_1.md.

The HDA's Python SOP `generate` calls cook(); its PythonModule is `from apps.houdini.brow_adapter import *`,
so every callback the HDA names is in __all__. The generator itself is tools/fx/brow/core.py (numpy, no hou).

Per centre curve (input 2, one per brow, head -> tail):
- the brow plane: skin normal averaged along the curve, x from the head toward the tail, y up the forehead
  (the right brow mirrors);
- the curve normalised by the brow's length up to Roots End, so the ramps read u 0..1 from head to last root;
- the root band from the Band Height ramp, or from the outlines (input 3, top and / or bottom: a prim above
  the curve is the top one) measured along the curve's normals;
- strands from core.generate, then laid on the skin: each in the skin's tangent plane at its root (smooth point
  normals), following the skin's curvature with a quadratic fitted to the skin height under it, lifted off at Lift.
Output attributes are the groom's (see HAIR_* below), so the strand set joins the Groom chain and its shading.
"""
import json
import math
import os

import hou
import numpy as np

from tools.fx.brow.core import Curve, generate

__all__ = ["cook", "apply_preset", "cb_apply_preset", "on_created", "params", "PRESETS"]

LAYERS = ("bottom", "top")
SCALED = {"length": "length_scale", "bend": "bend_scale", "density": "density_scale"}   # ramp value x scale
RAW = ("follow", "follow_edge", "bendpos")
PRESETS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "tools", "fx", "brow", "presets.json")
with open(PRESETS_FILE, encoding="utf-8") as _fh:
    PRESETS = json.load(_fh)


def _ramp_keys(node, name, scale=1.0, n=21):
    r = node.parm(name).evalAsRamp()
    return [(float(u), r.lookup(float(u)) * scale) for u in np.linspace(0, 1, n)]


def params(node):
    """The generator's parameter dict from the HDA's parms."""
    P = {"curve_pos": node.evalParm("curve_pos"), "head_len": node.evalParm("head_len"),
         "head_bottom": node.evalParm("head_bottom"), "head_top": node.evalParm("head_top"),
         "head_length": node.evalParm("head_length"), "tail_converge": node.evalParm("tail_converge"),
         "tip_limit": node.evalParm("tip_overshoot") if node.evalParm("limit_tips") else None}
    for L_ in LAYERS:
        d = {}
        for k in RAW:
            d[k] = _ramp_keys(node, f"{L_}_{k}")
        for k, sc in SCALED.items():
            d[k] = _ramp_keys(node, f"{L_}_{k}", node.evalParm(f"{L_}_{sc}"))
        P[L_] = d
    return P


def _set_ramp(node, name, keys, scale=1.0):
    keys = sorted(keys)
    node.parm(name).set(hou.Ramp([hou.rampBasis.Linear] * len(keys), [float(a) for a, _ in keys],
                                 [float(b) / scale for _, b in keys]))


def apply_preset(node, name=None):
    """Set the ramps and head parms from a preset (presets.json: the five AOV brows), one undo step."""
    name = name or node.parm("preset").evalAsString()
    P = PRESETS[name]
    with hou.undos.group(f"Brow preset {name}"):
        for k in ("curve_pos", "head_len", "head_bottom", "head_top", "head_length"):
            node.parm(k).set(P.get(k, node.parm(k).parmTemplate().defaultValue()[0]))
        bs = max(b for _, b in P["band"]) * 1.25
        node.parm("band_scale").set(round(bs, 3))
        _set_ramp(node, "band", P["band"], bs)
        for L_ in LAYERS:
            for k in RAW:
                _set_ramp(node, f"{L_}_{k}", P[L_].get(k) or P[L_]["follow"])
            for k, sc in SCALED.items():
                keys = P[L_][k]
                s = max(abs(b) for _, b in keys) * 1.25 or 1
                node.parm(f"{L_}_{sc}").set(round(s, 3))
                _set_ramp(node, f"{L_}_{k}", keys, s)


def cb_apply_preset(kwargs):
    apply_preset(kwargs["node"])


WIDTH_PROFILE = [(0.0, .1), (.25, 1.0), (1.0, .15)]   # root thin, thickest at a quarter, tip fine (the AOV XGen brows)


def on_created(node):
    """A new node: the YN preset and the width profile (ramps have no defaults in a parm template)."""
    apply_preset(node, "YN")
    _set_ramp(node, "width_profile", WIDTH_PROFILE)


def _ray_to_polyline(p, n, Q, sign):
    """Distance along +sign*n from p to the 2D polyline Q (first hit), or None."""
    best = None
    d = n * sign
    for a, b in zip(Q[:-1], Q[1:]):
        e = b - a
        M = np.array([[d[0], -e[0]], [d[1], -e[1]]])
        if abs(np.linalg.det(M)) < 1e-12:
            continue
        t, w = np.linalg.solve(M, a - p)
        if t >= 0 and -1e-6 <= w <= 1 + 1e-6 and (best is None or t < best):
            best = t
    return best


def _sides(C, top2, bot2, n=61):
    """u -> (distance down to the bottom outline, distance up to the top outline) along the curve's normals.
    Where a ray misses an outline (past its end) the nearest measured value is used."""
    us, lo, hi = [], [], []
    for s in np.linspace(0, C.L, n):
        p = C.world(s, 0)[0]
        nn = C.N[int(np.argmin(abs(C.s - s)))]
        us.append(C.u_at(s))
        hi.append(_ray_to_polyline(p, nn, top2, 1) if top2 is not None else None)
        lo.append(_ray_to_polyline(p, nn, bot2, -1) if bot2 is not None else None)
    us = np.array(us)

    def fill(v):
        v = np.array([np.nan if x is None else x for x in v], float)
        ok = ~np.isnan(v)
        return np.interp(us, us[ok], v[ok]) if ok.any() else None
    return us, fill(lo), fill(hi)


def _prim_points(prim):
    return np.array([v.point().position() for v in prim.vertices()], float)


def cook(node):
    """Python SOP `generate`: input 0 skin (with smooth point N), 1 centre curves, 2 outlines (top / bottom)."""
    hda = node.parent()
    geo = node.geometry()
    geo.clear()
    ins = node.inputs()
    if len(ins) < 2 or ins[0] is None or ins[1] is None or not ins[1].geometry().prims():
        raise hou.NodeError("Input 1: skin mesh. Input 2: one centre curve per brow, drawn head -> tail. "
                            "Optional: input 3 outlines (top and / or bottom, any order), input 4 animated skin.")
    skin, crv = ins[0].geometry(), ins[1].geometry()
    outl = ins[2].geometry() if len(ins) > 2 and ins[2] is not None else None
    P = params(hda)
    n = hda.evalParm("count")
    seed = hda.evalParm("seed")
    npts = max(hda.evalParm("npts"), 3)
    lift = math.radians(hda.evalParm("lift"))
    unit_cm = max(hda.evalParm("unit_cm"), 1e-9)
    width = hda.evalParm("width_cm") / unit_cm
    width_r = hda.parm("width_profile").evalAsRamp()
    colour = hda.parmTuple("color").eval()
    hair_name = hda.evalParm("hair_name") or "Eyebrow"
    group = hda.evalParm("group_name") or "Brow"
    band_scale = hda.evalParm("band_scale")
    band_r = hda.parm("band").evalAsRamp()
    use_h = hda.evalParm("use_curve_height")
    h_attr = crv.findPointAttrib("height")
    has_n = skin.findPointAttrib("N") is not None
    pos, nor, uvw = hou.Vector3(), hou.Vector3(), hou.Vector3()

    # the groom's hair attributes (Hair Generate's, as the groomed Eyebrow had) and MONO Grooming's contract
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
        "layer": geo.addAttrib(hou.attribType.Prim, "brow_layer", 0),
        "brow_u": geo.addAttrib(hou.attribType.Prim, "brow_u", 0.0),
        "brow": geo.addAttrib(hou.attribType.Prim, "brow", 0),
        "width": geo.addAttrib(hou.attribType.Point, "width", 0.0),
        "rest": geo.addAttrib(hou.attribType.Point, "rest", (0.0, 0.0, 0.0)),
        "tightness": geo.addAttrib(hou.attribType.Point, "tightness", 0.0),
        "curveu": geo.addAttrib(hou.attribType.Point, "curveu", 0.0),
    }
    geo.addAttrib(hou.attribType.Global, "gl_shadeopencurves", 1)

    def skin_normal(p):
        prim, u, v, _d = skin.nearestPrim(hou.Vector3(p))
        n_ = np.array(prim.attribValueAtInterior("N", u, v)) if has_n else np.array(prim.normal())
        return n_ / max(np.linalg.norm(n_), 1e-9), np.array(prim.attribValueAtInterior("P", u, v)), prim, u, v

    def skin_hit(q, d, reach):
        """Skin point under q along -d and its smooth normal (interpolated point normals), facing d."""
        hit = skin.intersect(hou.Vector3(q + d * reach), hou.Vector3(-d), pos, nor, uvw, min_hit=0.0,
                             max_hit=reach * 2, tolerance=reach * 1e-5)   # scene-unit free (Helen is in metres)
        if hit >= 0:
            sp = np.array(pos)
            sn = np.array(skin.prim(hit).attribValueAtInterior("N", uvw[0], uvw[1])) if has_n else np.array(nor)
            sn /= max(np.linalg.norm(sn), 1e-9)
        else:
            sn, sp = skin_normal(q)[:2]
        return sp, (sn if sn @ d >= 0 else -sn)

    sid = 0
    for bi, prim in enumerate(crv.prims()):
        C3 = _prim_points(prim)
        if len(C3) < 2:
            continue
        nrm = np.mean([skin_normal(p)[0] for p in C3], axis=0)
        nrm /= np.linalg.norm(nrm)
        X = C3[-1] - C3[0]
        X -= nrm * (X @ nrm)
        X /= np.linalg.norm(X)
        Y = np.cross(nrm, X)
        if Y[1] < 0:
            Y = -Y                                         # up the forehead on both sides (the right brow mirrors)
        O = C3[0]
        # Roots End: roots grow along the first part of the drawn curve; the rest carries the tail's tips.
        sl3 = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(C3, axis=0), axis=1))])
        re_ = min(max(hda.evalParm("roots_end"), .2), 1.0)
        s_end = re_ * sl3[-1]
        p_end = np.array([np.interp(s_end, sl3, C3[:, k]) for k in range(3)])
        span = float((p_end - O) @ X)
        if span <= 0:
            continue
        reach = span                                       # rays start one brow length off the skin
        c2 = np.column_stack([(C3 - O) @ X, (C3 - O) @ Y]) / span
        sl2 = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c2, axis=0), axis=1))])
        root_len = float(np.interp(s_end, sl3, sl2)) if re_ < 1 else None
        if use_h and h_attr is not None:
            hv = np.array([v.point().attribValue("height") for v in prim.vertices()], float) / span
            band = (lambda xs, hs: (lambda u: float(np.interp(u, xs, hs))))(c2[:, 0], hv)
        else:
            band = lambda u: band_r.lookup(u) * band_scale
        C = Curve(c2, band, root_len=root_len)
        T3 = B3 = None
        if outl is not None and outl.prims():
            # the outlines of this brow: the two prims nearest its curve; one above it is the top, below the bottom
            near = sorted(outl.prims(), key=lambda pr: np.min(np.linalg.norm(_prim_points(pr) - C3.mean(0), axis=1)))[:2]
            for pr in near:
                Q = _prim_points(pr)
                if np.min(np.linalg.norm(Q - C3.mean(0), axis=1)) > span:
                    continue                               # another brow's outline
                y_rel = np.mean(((Q - O) @ Y) - np.interp((Q - O) @ X, (C3 - O) @ X, (C3 - O) @ Y))
                if y_rel >= 0 and T3 is None:
                    T3 = Q
                elif y_rel < 0 and B3 is None:
                    B3 = Q
        if T3 is not None or B3 is not None:
            flat = lambda Q: np.column_stack([(Q - O) @ X, (Q - O) @ Y]) / span
            us, lo, hi = _sides(C, flat(T3) if T3 is not None else None, flat(B3) if B3 is not None else None)
            cp = P.get("curve_pos", .5)
            lo_f = (lambda u: float(np.interp(u, us, lo))) if lo is not None else (lambda u: cp * band(u))
            hi_f = (lambda u: float(np.interp(u, us, hi))) if hi is not None else (lambda u: (1 - cp) * band(u))
            C = Curve(c2, band, sides=lambda u: (lo_f(u), hi_f(u)), root_len=root_len)
        side = "L" if (O + p_end)[0] / 2 >= 0 else "R"
        for st in generate(C, P, n=n, seed=seed + 101 * bi, npts=npts):
            pts = st["pts"] * span
            L = st["length"] * span
            Q = O + np.outer(pts[:, 0], X) + np.outer(pts[:, 1], Y)
            r0, n0 = skin_hit(Q[0], nrm, reach)
            D = Q - Q[0]
            base = r0 + D - np.outer(D @ n0, n0)          # in the skin's tangent plane at the root
            tt = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(base, axis=0), axis=1))])
            hs = np.array([(skin_hit(b_, n0, reach)[0] - r0) @ n0 for b_ in base])
            M = np.column_stack([tt, tt * tt])
            coef = np.linalg.lstsq(M[1:], hs[1:], rcond=None)[0]
            t = np.linspace(0, 1, len(pts))
            z = M @ coef + L * math.sin(lift) * t * (1 - .75 * t)
            z = np.maximum(z, hs + 1e-3 * span * (t > 0))   # never under the skin where the fit dips below it
            out = base + np.outer(z, n0)
            pl = geo.createPolygon(is_closed=False)
            for k, pt in enumerate(geo.createPoints([hou.Vector3(p) for p in out])):
                pt.setAttribValue(A["curveu"], float(t[k]))
                pt.setAttribValue(A["rest"], tuple(out[k]))
                pt.setAttribValue(A["width"], float(width * width_r.lookup(float(t[k]))))
                pl.addVertex(pt)
            _n, _p, sprim, su, sv = skin_normal(r0)
            pl.setAttribValue(A["name"], hair_name)
            pl.setAttribValue(A["group"], group)
            pl.setAttribValue(A["side"], side)
            for k_ in ("id", "clumpid", "clump_id"):
                pl.setAttribValue(A[k_], sid)
            pl.setAttribValue(A["skinprim"], sprim.number())
            pl.setAttribValue(A["skinprimuv"], (float(su), float(sv), 0.0))
            pl.setAttribValue(A["restroot"], tuple(r0))
            pl.setAttribValue(A["Cd"], tuple(colour))
            pl.setAttribValue(A["layer"], 0 if st["layer"] == "bottom" else 1)
            pl.setAttribValue(A["brow_u"], float(st["u"]))
            pl.setAttribValue(A["brow"], bi)
            sid += 1
