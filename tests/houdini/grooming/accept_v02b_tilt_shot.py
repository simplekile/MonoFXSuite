"""MONO Grooming v0.2b redesign (B2'), a tilt through the shot deform (t91 S4's measure, on the built network): hython,
one suite, one shot scene.

    hython accept_v02b_tilt_shot.py <suite> <hip> <out.json> <frames, comma> <locks, comma> [degrees]

A fresh groom (as accept_v02b_deform makes it). Output 1 at rest (GROOM_REST) and at every frame (GROOM), untilted;
then each lock tilted by `degrees` (default 90) at its middle handle (k = K // 2, `set_tilt`: one undo step), the same
again. Per lock, per station (the tilted handle's share and the shares half a handle step either side) and per frame:
the cross-section's turn from the untilted lock to the tilted one (`accept_v02b_lib.section_turn`: each strand's REST
points give where it crosses the station, the same fractional point index is read at the frame; the tangent at rest is
the measured spine's, at a frame the untilted strands' mean direction there). Also: roots by strand id (tilted against
untilted, cm), strand length tilted / untilted by id (p50, p95 of |x - 1|), the cost of output 1 a frame. Expected
values: logic.tilt_at of the stored tilts."""
import json
import math
import os
import sys
import time

SUITE, HIP, OUT = sys.argv[1:4]
FRAMES = [int(f) for f in sys.argv[4].split(",") if f]
LOCKS = [n for n in sys.argv[5].split(",") if n]
DEG = float(sys.argv[6]) if len(sys.argv) > 6 else 90.0
sys.path.insert(0, SUITE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hou  # noqa: E402
import numpy as np  # noqa: E402
import accept_lib as lib  # noqa: E402
import accept_v02b_lib as alib  # noqa: E402
from tools.fx.grooming import logic  # noqa: E402

T0 = time.perf_counter()
ga, node = lib.open_scene(SUITE, HIP)
rest_frame = node.evalParm("rest_frame")
lib.fresh(ga, node)
node.parm("rest_frame").set(rest_frame)
U = float(node.evalParm("unit_cm"))
NAME = {lk.id: lk.name for lk in ga.read_data(node).locks}
ID = {v: k for k, v in NAME.items()}
groom, rest = node.node("GROOM"), node.node("GROOM_REST")
out = {"suite": SUITE, "hip": HIP, "frames": FRAMES, "rest_frame": rest_frame, "deg": DEG, "locks": {},
       "cost_s": {}, "errors": []}
hou.setFrame(rest_frame)
rest.cook()
ROWS = alib.rows(node, ga.NODE_SPINES_MEASURED)


def by_lock(geo_node, force=False):
    t = time.perf_counter()
    geo_node.cook(force=force)
    dt = time.perf_counter() - t
    return {lid: dict(v) for lid, v in alib.strands(geo_node.geometry(), U).items()}, dt


def run(tag):
    hou.setFrame(rest_frame)
    R, dt = by_lock(rest)
    out["cost_s"][tag + "_rest"] = round(dt, 3)
    keep = {"rest": {n: R[ID[n]] for n in LOCKS}}
    for f in FRAMES:
        hou.setFrame(f)
        G, dt = by_lock(groom, force=True)
        out["cost_s"]["%s_f%d" % (tag, f)] = round(dt, 3)
        keep[str(f)] = {n: G[ID[n]] for n in LOCKS}
    hou.setFrame(rest_frame)
    print(tag, "done", round(time.perf_counter() - T0, 1), flush=True)
    return keep


UNT = run("untilted")
info = {}
for name in LOCKS:
    lid = ID[name]
    K = int(ga.lock_handles(node, [lid])[lid]["count"])
    info[name] = {"id": lid, "K": K, "k": K // 2}
n0 = len(hou.undos.undoLabels())
res = ga.set_tilt(node, {info[n]["id"]: {info[n]["k"]: math.radians(DEG)} for n in LOCKS})
out["undo_steps"] = len(hou.undos.undoLabels()) - n0
out["set_tilt"] = res
TIL = run("tilted")
data = ga.read_data(node)
for name in LOCKS:
    lid, K, k = info[name]["id"], info[name]["K"], info[name]["k"]
    tl = list(data.lock(lid).tilt)
    row = {"P": np.asarray(ROWS[lid]["P"]) * U, "tangent": np.asarray(ROWS[lid]["tangent"]),
           "axis": np.asarray(ROWS[lid]["axis"])}
    step = 1.0 / (K - 1)
    stations = {}
    for s in (k * step - 0.5 * step, k * step, k * step + 0.5 * step):
        xs = alib.tilt_crossings(UNT["rest"][name], TIL["rest"][name], row, s)
        st = {"expected_deg": round(math.degrees(float(logic.tilt_at(tl, s))), 3), "strands": len(xs)}
        for fr in UNT:
            r = alib.section_turn(UNT[fr][name], TIL[fr][name], xs,
                                  alib.rest_tangent(row, s) if fr == "rest" else None)
            st[fr] = None if r is None else {kk: round(v, 3) if isinstance(v, float) else v for kk, v in r.items()}
        stations["%.4f" % s] = st
    roots, length = {}, {}
    for fr in UNT:
        gu, gt = UNT[fr][name], TIL[fr][name]
        ids = [sid for sid in gu if sid in gt]
        roots[fr] = round(float(max(np.linalg.norm(gt[i][0] - gu[i][0]) for i in ids)), 6)
        L = np.array([np.linalg.norm(np.diff(gt[i], axis=0), axis=1).sum()
                      / max(np.linalg.norm(np.diff(gu[i], axis=0), axis=1).sum(), 1e-9) for i in ids])
        length[fr] = {"p50": round(float(np.median(L)), 4), "p95_off": round(float(np.percentile(np.abs(L - 1), 95)), 4)}
    out["locks"][name] = {**info[name], "tilt_rad": tl, "stations": stations, "roots_max_cm": roots,
                          "length_tilted_over_untilted": length, "strands": len(UNT["rest"][name])}
out["errors"] = lib.node_errors(node)
out["deform_problem"] = ga.deform_problem(node)
out["total_s"] = round(time.perf_counter() - T0, 1)
with open(OUT, "w", encoding="utf-8") as fh:
    json.dump(out, fh, indent=1)
print("DONE", OUT, out["total_s"], flush=True)
sys.stdout.flush()
os._exit(0)
