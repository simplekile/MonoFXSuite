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


# ---- 1: a drawn lock tilted: do its strands turn by the asked angle? ----
def p_drawn_tilt():
    a = sys.modules[__name__]
    sk = node.node("IN_SCALP").geometry()
    spot = hou.Vector3(0.02807, 1.51098, 0.00315)
    pr = sk.nearestPrim(spot)[0]
    nrm = np.array(pr.normal())
    s = np.array(tuple(spot))
    stroke = [list(map(float, s + nrm * 0.03 * f + np.array([0.0, -0.08 * f, 0.0]))) for f in np.linspace(0, 1, 20)]
    d = ga.draw_lock(node, stroke, 2.0, 0.6, 0.3)
    lid = d["id"]
    cook()
    h0 = hair()
    row = rows(ga.NODE_SPINES)[lid]
    K = ga.lock_handles(node, [lid])[lid]["count"]
    mid = (K - 1) // 2
    ga.set_tilt(node, {lid: {mid: math.radians(45.0)}})
    cook()
    h1 = hair()
    share = mid / (K - 1)
    spine_same = float(np.abs(rows(ga.NODE_SPINES)[lid]["P"] - row["P"]).max()) * U
    others = {NAMES.get(i, i): v for i, v in per_lock_max(h0, h1).items() if i != lid and v > 0}
    got = turn_at(h0, h1, lid, share, row)
    expect = math.degrees(float(logic.tilt_at(ga.lock_handles(node, [lid])[lid]["tilt"], share)))
    reset = ga.reset_points(node, [lid])
    cook()
    back = per_lock_max(h0, hair()).get(lid)
    return {"id": lid, "K": K, "handle": mid, "share": share, "turn": got, "expected_deg": expect,
            "spine_moved_cm": spine_same, "other_locks_changed": others, "after_reset_max_cm": back,
            "reset": reset["message"], "strands": len(h0.get(lid, []))}


run("drawn_lock_tilt", p_drawn_tilt)


# ---- 2: a tilt on a flipped lock (root_flip) ----
def p_flip():
    lid = ID["hair_bang_11"]
    data = ga.read_data(node)
    lk = data.lock(lid)
    flip = None
    for attr in ("root_flip", "flip"):
        if hasattr(lk, attr):
            flip = attr
    if flip is None:
        return {"error": "no flip field"}
    setattr(lk, flip, not getattr(lk, flip))
    ga.write_data(node, data, "t97 flip")
    cook()
    h0 = hair()
    row = rows(ga.NODE_SPINES)[lid]
    K = ga.lock_handles(node, [lid])[lid]["count"]
    mid = (K - 1) // 2
    ga.set_tilt(node, {lid: {mid: math.radians(45.0)}})
    cook()
    h1 = hair()
    share = mid / (K - 1)
    return {"field": flip, "K": K, "turn": turn_at(h0, h1, lid, share, row),
            "expected_deg": math.degrees(float(logic.tilt_at(ga.lock_handles(node, [lid])[lid]["tilt"], share)))}


run("flipped_lock_tilt", p_flip)


# ---- 3: all handles (the root among them) tilted 90 deg (N + ring drag): strands near the root, the mesh ----
def p_root_tilt():
    lid = ID["hair_bang_11"]
    row = rows(ga.NODE_SPINES)[lid]
    K = ga.lock_handles(node, [lid])[lid]["count"]
    mesh0 = node.node(ga.NODE_MESH_CARRIED)
    mesh0.cook()
    g0 = mesh0.geometry()
    P0 = np.array(g0.pointFloatAttribValues("P")).reshape(-1, 3)
    ga.set_tilt(node, {lid: {k: math.radians(90.0) for k in range(K)}}, add=True)
    cook()
    h1 = hair()
    mesh0.cook()
    P1 = np.array(mesh0.geometry().pointFloatAttribValues("P")).reshape(-1, 3)
    turns = {str(sh): turn_at(BASE_HAIR, h1, lid, sh, row) for sh in (0.03, 0.1, 0.2, 0.5, 0.8)}
    roots0 = {s: P[0] for s, P in BASE_HAIR[lid]}
    roots1 = {s: P[0] for s, P in h1[lid]}
    rm = max(float(np.linalg.norm(roots1[s] - roots0[s])) for s in roots0 if s in roots1)
    moved = np.linalg.norm(P1 - P0, axis=1) * U
    return {"K": K, "turn_by_share": turns, "strand_roots_moved_max_cm": rm,
            "carried_mesh_points_moved": int((moved > 0.001).sum()), "carried_mesh_max_move_cm": float(moved.max())}


run("root_all_tilt", p_root_tilt)


# ---- 4: two locks, every handle picked (both roots), Houdini's handle rotate about the mean of the roots:
#         the state's _set_points path (space "frame"), then where the roots end up ----
def p_multi_root_rotate():
    from tools.fx.grooming import points_view as pv
    ids = [ID["hair_bang_11"], ID["hair_bang_12"]]
    h = ga.lock_handles(node, ids)
    worlds = {i: np.array(h[i]["points"], dtype=float) for i in ids}
    pairs = [(i, k) for i in ids for k in range(h[i]["count"])]
    pivot = pv.handle_pivot(worlds, pairs)
    th = math.radians(30.0)
    n = np.array(h[ids[0]]["axes"][2])
    n = n / np.linalg.norm(n)
    c, s = math.cos(th), math.sin(th)
    Kx = np.array([[0, -n[2], n[1]], [n[2], 0, -n[0]], [-n[1], n[0], 0]])
    R = np.eye(3) + s * Kx + (1 - c) * Kx @ Kx
    moved = {i: (worlds[i] - pivot) @ R.T + pivot for i in ids}
    scalp = node.node("IN_SCALP").geometry()

    def off(p):
        return float(scalp.nearestPrim(hou.Vector3(*map(float, p)))[3]) * U
    frame = {}
    for i in ids:
        H = np.array(h[i]["frame"], dtype=float)
        W = moved[i]
        m = np.linalg.norm(W - worlds[i], axis=1) > 0
        H[m] = logic.world_to_frame(W[m], np.array(h[i]["origin"]), np.array(h[i]["axes"]))
        frame[i] = H.tolist()
    preview_off = {NAMES[i]: off(moved[i][0]) for i in ids}
    preview_move = {NAMES[i]: float(np.linalg.norm(moved[i][0] - worlds[i][0])) * U for i in ids}
    res = ga.set_points(node, frame, space="frame", step="rotate")
    cook()
    after = ga.lock_handles(node, ids)
    return {"pivot_to_each_root_cm": {NAMES[i]: float(np.linalg.norm(pivot - worlds[i][0])) * U for i in ids},
            "preview_root_off_skin_cm": preview_off, "preview_root_moved_cm": preview_move,
            "after_commit_root_off_skin_cm": {NAMES[i]: off(after[i]["points"][0]) for i in ids},
            "after_commit_root_moved_cm": {NAMES[i]: float(np.linalg.norm(
                np.array(after[i]["points"][0]) - worlds[i][0])) * U for i in ids},
            "after_commit_preview_vs_cooked_root_cm": {NAMES[i]: float(np.linalg.norm(
                np.array(after[i]["points"][0]) - moved[i][0])) * U for i in ids},
            "roots_moved": res["roots_moved"], "message": res["message"]}


run("multi_root_rotate", p_multi_root_rotate)


# ---- 5: grooming-check on a TILTED groom (B2' did not run it): fringe, back lock, a drawn lock ----
def p_qc_tilted():
    import subprocess
    sk = node.node("IN_SCALP").geometry()
    spot = hou.Vector3(0.02807, 1.51098, 0.00315)
    nrm = np.array(sk.nearestPrim(spot)[0].normal())
    s = np.array(tuple(spot))
    stroke = [list(map(float, s + nrm * 0.03 * f + np.array([0.0, -0.08 * f, 0.0]))) for f in np.linspace(0, 1, 20)]
    drawn = ga.draw_lock(node, stroke, 2.0, 0.6, 0.3)["id"]
    cook()
    for name, k_share, deg in (("hair_bang_11", 0.5, 90.0), ("hair_back_05", 0.5, 90.0), ("hair_bang_05", 1.0, -60.0)):
        lid = ID[name]
        K = ga.lock_handles(node, [lid])[lid]["count"]
        ga.set_tilt(node, {lid: {int(round(k_share * (K - 1))): math.radians(deg)}})
    K = ga.lock_handles(node, [drawn])[drawn]["count"]
    ga.set_tilt(node, {drawn: {K // 2: math.radians(45.0)}})
    cook()
    hip = OUT + "/qc_tilted.hiplc"
    hou.hipFile.save(hip)
    qc = SUITE + "/.claude/skills/grooming-check/scripts/qc_metrics.py"
    hy = os.path.join(hou.text.expandString("$HFS"), "bin", "hython.exe")
    ref = ("E:/01 Dev/sandbox/claude/grooming/project_helen/01_assets/_characters/char_Helen/04_grooming/publish/"
           "v006/char_Helen_groom_publish.usd")
    out = OUT + "/qc_tilted"
    with open(OUT + "/qc_tilted.log", "w", encoding="utf-8", errors="replace") as fh:
        subprocess.run([hy, qc, SUITE, hip, out, "--ref", ref], stdout=fh, stderr=subprocess.STDOUT, timeout=5400)
    rep = json.load(open(out + "/qc_report.json", encoding="utf-8"))
    return {"passed": rep["passed"], "failed": [(c["check"], c["value"], c["limit"]) for c in rep["checks"]
                                               if not c["pass"]],
            "checks": len(rep["checks"]), "drawn": rep.get("drawn_locks"),
            "edited": rep.get("edited_locks")}


run("qc_on_tilted_groom", p_qc_tilted)
print("DONE", flush=True)
