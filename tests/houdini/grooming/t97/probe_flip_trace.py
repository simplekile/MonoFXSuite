"""t97 independent probes (hython): what B1'-B5' say they did not measure.
    hython probe_hython.py <suite> <scene> <out_dir>
Everything is written to <out_dir>/probe.json; the scene is a copy in the t97 sandbox and is never saved over."""
import json
import math
import os
import sys

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")
os.makedirs(OUT, exist_ok=True)

import hou
import numpy as np

import accept_lib as lib
import accept_v02b_lib as alib
from tools.fx.grooming import config, logic, model

ga, node = lib.open_scene(SUITE, SCENE)
lib.fresh(ga, node)
G = lib.Groom(ga, node)
U = G.unit
node.cook()
G.rest.cook()
NAMES = G.lock_names()
ID = {v: k for k, v in NAMES.items()}
RES = {"suite": SUITE, "scene": SCENE, "lookup_per_piece": int(node.evalParm("lookup_per_piece"))}
D0 = node.evalParm(config.DATA_PARM)
REG0 = hou.Geometry(node.parm("regions").evalAsGeometry())


def save():
    with open(OUT + "/probe.json", "w", encoding="utf-8") as fh:
        json.dump(RES, fh, indent=1, default=str)


def cook():
    node.cook()
    G.rest.cook()


def restore():
    with hou.undos.disabler():
        node.parm(config.DATA_PARM).set(D0)
        node.parm("regions").set(REG0)
    cook()


def hair():
    G.rest.cook()
    return alib.strands(G.rest.geometry(), U)


def rows(name):
    return alib.rows(node, name)


def turn_at(base, new, lid, share, spine_row, band=0.03):
    """Median signed angle (deg) about the spine's tangent between each strand's offset before and after, over the
    strand points whose nearest spine parameter lies within `band` of `share` (my own measure, not the tool's)."""
    P, T = spine_row["P"] * U, spine_row["tangent"]
    n = len(P)
    S = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    S /= S[-1]
    newd = {sid: Q for sid, Q in new.get(lid, [])}
    angs, rad = [], []
    for sid, Q in base.get(lid, []):
        if sid not in newd or newd[sid].shape != Q.shape:
            continue
        u = alib.nearest_u(Q, P)
        sh = np.interp(u * (n - 1), np.arange(n), S)
        m = np.abs(sh - share) < band
        if not m.any():
            continue
        c, t, a, mm = alib.frames_at({"P": P, "tangent": T, "axis": spine_row["axis"]}, u[m])
        for X, Y in ((Q[m], newd[sid][m]),):
            d0 = X - c
            d1 = Y - c
            x0, y0 = (d0 * a).sum(1), (d0 * mm).sum(1)
            x1, y1 = (d1 * a).sum(1), (d1 * mm).sum(1)
            r = np.hypot(x0, y0)
            keep = r > 0.15
            angs += list(np.degrees(np.arctan2(x0 * y1 - y0 * x1, x0 * x1 + y0 * y1))[keep])
    if not angs:
        return None
    return {"median_deg": float(np.median(angs)), "n": len(angs)}


def per_lock_max(base, new):
    out = {}
    for lid, rs in base.items():
        rb = {s: P for s, P in new.get(lid, [])}
        worst = 0.0
        for sid, P in rs:
            Q = rb.get(sid)
            if Q is None or Q.shape != P.shape:
                worst = float("inf")
                break
            worst = max(worst, float(np.abs(Q - P).max()))
        out[lid] = worst
    return out


def run(name, fn):
    try:
        RES[name] = fn()
    except Exception:
        import traceback
        RES[name] = {"error": traceback.format_exc()[-3000:]}
    save()
    print("PROBE", name, flush=True)
    restore()


BASE_HAIR = hair()



def tilt_turn(lid, deg=45.0):
    h0 = hair(); row = rows(ga.NODE_SPINES)[lid]
    K = ga.lock_handles(node, [lid])[lid]["count"]; mid = (K - 1) // 2
    ga.set_tilt(node, {lid: {mid: math.radians(deg)}}); cook()
    h1 = hair(); share = mid / (K - 1)
    with hou.undos.disabler():
        pass
    ref = None
    try:
        from accept_v02b_lib import __dict__ as _d
    except Exception:
        pass
    return {"K": K, "share": share, "expected": math.degrees(float(logic.tilt_at(ga.lock_handles(node, [lid])[lid]["tilt"], share))),
            "mine": turn_at(h0, h1, lid, share, row), "per_id": per_id(h0, h1, lid, share, row),
            "spine_P0_end": [row["P"][0].round(4).tolist(), row["P"][-1].round(4).tolist()]}

def per_id(base, new, lid, share, spine_row):
    """Each strand's turn at the arc share, from one interpolated point per strand (not nearest points)."""
    P, T, A = spine_row["P"] * U, spine_row["tangent"], spine_row["axis"]
    n = len(P); S = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]); S /= S[-1]
    u = np.interp(share, S, np.arange(n)) / (n - 1)
    c, t, a, m = alib.frames_at({"P": P, "tangent": T, "axis": A}, np.array([u]))
    c, t, a, m = c[0], t[0], a[0], m[0]
    newd = dict(new[lid]); out = []
    def cross_at(Q):
        d = (Q - c) @ t
        for i in range(len(Q) - 1):
            if d[i] <= 0 < d[i + 1]:
                f = -d[i] / (d[i + 1] - d[i]); X = Q[i] + f * (Q[i + 1] - Q[i])
                if np.linalg.norm(X - c) < 8: return X - c
        return None
    for sid, Q in base[lid]:
        x = cross_at(Q); y = cross_at(newd.get(sid, Q[:1]))
        if x is None or y is None: continue
        p0 = np.array([x @ a, x @ m]); p1 = np.array([y @ a, y @ m])
        if np.linalg.norm(p0) < 0.15: continue
        out.append(math.degrees(math.atan2(p0[0]*p1[1]-p0[1]*p1[0], p0 @ p1)))
    if not out: return None
    return {"median_deg": float(np.median(out)), "iqr": float(np.percentile(out,75)-np.percentile(out,25)), "n": len(out)}

def setflip(lid):
    data = ga.read_data(node); lk = data.lock(lid); lk.root_flip = True
    ga.write_data(node, data, "t97 flip"); ga.split_regions(node); cook()


def p_trace():
    lid = ID["hair_bang_11"]; out = {}
    for name, flip in (("unflipped", False), ("flipped", True)):
        if flip: setflip(lid)
        h0 = hair(); row = rows(ga.NODE_SPINES)[lid]; P = row["P"] * U
        K = ga.lock_handles(node, [lid])[lid]["count"]; mid = (K - 1) // 2
        u_first = np.array([alib.nearest_u(Q[:1], P)[0] for _s, Q in h0[lid]])
        u_last = np.array([alib.nearest_u(Q[-1:], P)[0] for _s, Q in h0[lid]])
        far = []
        for _s, Q in h0[lid]:
            uu = alib.nearest_u(Q, P); c = alib.frames_at({"P": P, "tangent": row["tangent"], "axis": row["axis"]}, uu)[0]
            far.append(np.linalg.norm(Q - c, axis=1))
        far = np.concatenate(far)
        ga.set_tilt(node, {lid: {mid: math.radians(45.0)}}); cook(); h1 = hair()
        tl = ga.lock_handles(node, [lid])[lid]["tilt"]
        # against the rule as the network states it: each point turned about the spine by tilt(its share) x root fade
        res_v = {}
        newd = dict(h1[lid])
        T = row["tangent"]; n = len(P)
        S = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]); S /= S[-1]
        errs, moves = [], []
        for sid, Q in h0[lid]:
            R = newd[sid]; m = len(Q)
            for i in range(m):
                v = i / (m - 1); moves.append((v, float(np.linalg.norm(R[i] - Q[i]))))
        moves = np.array(moves)
        bins = {f"v{a:.1f}": round(float(np.median(moves[(moves[:,0]>=a)&(moves[:,0]<a+0.2),1])),3) for a in (0,0.2,0.4,0.6,0.8)}
        turns = {str(sh): per_id(h0, h1, lid, sh, row) for sh in (0.2, 0.333, 0.5, 0.667, 0.8)}
        expect = {str(sh): round(math.degrees(float(logic.tilt_at(tl, sh))), 1) for sh in (0.2, 0.333, 0.5, 0.667, 0.8)}
        out[name] = {"u_first_p5_p50_p95": np.percentile(u_first, [5,50,95]).round(3).tolist(),
                     "u_last_p5_p50_p95": np.percentile(u_last, [5,50,95]).round(3).tolist(),
                     "offset_from_spine_cm_p50_p95": np.percentile(far, [50,95]).round(3).tolist(),
                     "point_move_cm_by_strand_v": bins, "per_strand_turn_by_share": turns, "expected_by_share": expect}
        restore()
    return out
run("flip_trace", p_trace)
