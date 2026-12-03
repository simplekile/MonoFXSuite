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
        ga.set_tilt(node, {lid: {int(round(k_share * (K - 1))): 0.0}}) if False else None
    K = ga.lock_handles(node, [drawn])[drawn]["count"]
    ga.set_tilt(node, {drawn: {K // 2: 0.0}}) if False else None
    cook()
    hip = OUT + "/qc_untilted.hiplc"
    hou.hipFile.save(hip)
    qc = SUITE + "/.claude/skills/grooming-check/scripts/qc_metrics.py"
    hy = os.path.join(hou.text.expandString("$HFS"), "bin", "hython.exe")
    ref = ("E:/01 Dev/sandbox/claude/grooming/project_helen/01_assets/_characters/char_Helen/04_grooming/publish/"
           "v006/char_Helen_groom_publish.usd")
    out = OUT + "/qc_untilted"
    with open(OUT + "/qc_untilted.log", "w", encoding="utf-8", errors="replace") as fh:
        subprocess.run([hy, qc, SUITE, hip, out, "--ref", ref], stdout=fh, stderr=subprocess.STDOUT, timeout=5400)
    rep = json.load(open(out + "/qc_report.json", encoding="utf-8"))
    return {"passed": rep["passed"], "failed": [(c["check"], c["value"], c["limit"]) for c in rep["checks"]
                                               if not c["pass"]],
            "checks": len(rep["checks"]), "drawn": rep.get("drawn_locks"),
            "edited": rep.get("edited_locks")}


run("qc_same_groom_no_tilt", p_qc_tilted)
print("DONE", flush=True)
