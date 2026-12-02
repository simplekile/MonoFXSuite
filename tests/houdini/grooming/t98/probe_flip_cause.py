"""t98 (B6'): why a flipped lock turns where the tilt rule says 0 (t97 should-fix 9).
    hython probe_flip_cause.py <suite> <scene> <out_dir>
For hair_bang_11 unflipped and flipped: the hair at rest (A), with a tilt too small to turn anything but over
config.TILT_STILL (B: the lock reads edited), and with 45 deg at its middle handle (C). B against A says what
"edited" alone does to the lock; C against B what the tilt's turn does. Writes <out_dir>/probe.json; the scene is a
copy and is never saved."""
import json
import math
import os
import sys

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")
os.makedirs(OUT, exist_ok=True)

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402
import accept_v02b_lib as alib  # noqa: E402
from tools.fx.grooming import config, logic  # noqa: E402

ga, node = lib.open_scene(SUITE, SCENE)
lib.fresh(ga, node)
G = lib.Groom(ga, node)
U = G.unit
NAMES = G.lock_names()
ID = {v: k for k, v in NAMES.items()}
LOCK = sys.argv[sys.argv.index("--lock") + 1] if "--lock" in sys.argv else "hair_bang_11"
CLUMP0 = "--clump0" in sys.argv
RES = {"suite": SUITE, "scene": SCENE, "lock": LOCK, "clump0": CLUMP0}
D0 = node.evalParm(config.DATA_PARM)
REG0 = hou.Geometry(node.parm("regions").evalAsGeometry())
SHARES = (0.2, 0.333, 0.5, 0.667, 0.8)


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


def spine_row(lid):
    return alib.rows(node, ga.NODE_SPINES)[lid]


def per_strand_turn(base, new, lid, share, row):
    """Each strand's signed turn (deg) about the spine at an arc share: where the strand crosses the spine's normal
    plane there (one interpolated point a strand)."""
    P, T, A = row["P"] * U, row["tangent"], row["axis"]
    n = len(P)
    S = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    S /= S[-1]
    u = np.interp(share, S, np.arange(n)) / (n - 1)
    c, t, a, m = (x[0] for x in alib.frames_at({"P": P, "tangent": T, "axis": A}, np.array([u])))
    newd = dict(new[lid])

    def cross_at(Q):
        d = (Q - c) @ t
        for i in range(len(Q) - 1):
            if d[i] <= 0 < d[i + 1]:
                f = -d[i] / (d[i + 1] - d[i])
                X = Q[i] + f * (Q[i + 1] - Q[i])
                if np.linalg.norm(X - c) < 8:
                    return X - c
        return None

    out = []
    for sid, Q in base[lid]:
        x, y = cross_at(Q), cross_at(newd.get(sid, Q[:1]))
        if x is None or y is None:
            continue
        p0, p1 = np.array([x @ a, x @ m]), np.array([y @ a, y @ m])
        if np.linalg.norm(p0) < 0.15:
            continue
        out.append(math.degrees(math.atan2(p0[0] * p1[1] - p0[1] * p1[0], p0 @ p1)))
    if not out:
        return None
    return {"median": round(float(np.median(out)), 2),
            "iqr": round(float(np.percentile(out, 75) - np.percentile(out, 25)), 2), "n": len(out)}


def moves(base, new, lid):
    rb = dict(new[lid])
    got = []
    for sid, Q in base[lid]:
        R = rb.get(sid)
        if R is None or R.shape != Q.shape:
            continue
        v = np.linspace(0, 1, len(Q))
        got += list(zip(v, np.linalg.norm(R - Q, axis=1)))
    got = np.array(got)
    return {f"v{a:.1f}": round(float(np.median(got[(got[:, 0] >= a) & (got[:, 0] < a + 0.2), 1])), 4)
            for a in (0.0, 0.2, 0.4, 0.6, 0.8)} if len(got) else None


def prim_attrs(lid):
    """What the network has on the lock's spine and its first strand: the attributes a flip or an edit may change."""
    out = {}
    g = node.node(ga.NODE_SPINES).geometry()
    for pr in g.prims():
        if int(pr.attribValue("lock_id")) == lid:
            for at in g.primAttribs():
                v = pr.attribValue(at.name())
                if isinstance(v, (int, float, str)):
                    out["spine." + at.name()] = v
            pts = pr.points()
            out["spine.P0"] = [round(x, 5) for x in pts[0].position()]
            out["spine.P1"] = [round(x, 5) for x in pts[-1].position()]
            break
    return out


def setflip(lid):
    data = ga.read_data(node)
    data.lock(lid).root_flip = True
    ga.write_data(node, data, "t98 flip")
    ga.split_regions(node)
    cook()


def one(flip):
    lid = ID[LOCK]
    if CLUMP0:                      # hairclump off on this lock (it runs after the turn)
        data = ga.read_data(node)
        data.lock(lid).overrides["clump"] = 0.0
        ga.write_data(node, data, "t98 clump 0")
    if flip:
        setflip(lid)
    cook()
    A = hair()
    row = spine_row(lid)
    attrs_a = prim_attrs(lid)
    K = ga.lock_handles(node, [lid])[lid]["count"]
    mid = (K - 1) // 2
    ga.set_tilt(node, {lid: {mid: math.radians(0.02)}})
    cook()
    B = hair()
    attrs_b = prim_attrs(lid)
    row_b = spine_row(lid)
    ga.set_tilt(node, {lid: {mid: math.radians(45.0)}})
    cook()
    C = hair()
    tl = ga.lock_handles(node, [lid])[lid]["tilt"]
    res = {"K": K, "mid": mid,
           "spine_moved_by_edit_cm": round(float(np.abs(row_b["P"] - row["P"]).max() * U), 5),
           "attrs_changed_by_edit": {k: (attrs_a.get(k), attrs_b.get(k)) for k in set(attrs_a) | set(attrs_b)
                                     if attrs_a.get(k) != attrs_b.get(k)},
           "move_edit_only_cm": moves(A, B, lid), "move_tilt_cm": moves(B, C, lid),
           "turn_edit_only": {str(s): per_strand_turn(A, B, lid, s, row) for s in SHARES},
           "turn_tilt_vs_edit": {str(s): per_strand_turn(B, C, lid, s, row_b) for s in SHARES},
           "turn_tilt_vs_rest": {str(s): per_strand_turn(A, C, lid, s, row) for s in SHARES},
           "expected": {str(s): round(math.degrees(float(logic.tilt_at(tl, s))), 1) for s in SHARES}}
    restore()
    return res


for name, flip in (("unflipped", False), ("flipped", True)):
    try:
        RES[name] = one(flip)
    except Exception:
        import traceback
        RES[name] = {"error": traceback.format_exc()[-3000:]}
        restore()
    save()
    print("PROBE", name, flush=True)
print("DONE", flush=True)
