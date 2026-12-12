"""One shot of accept_v04.py's W5 steps (items 8, 9, 10, 11, 14's control), in a process of its own (hython):

    hython accept_v04_shot.py <suite> <scene> <anim dir> <out.json> [--shot sh025] [--tube-every 15] [--no-freeze]

<scene>: the shot scene the anim was made from (t134_s_anim's `<shot>_s_anim.hiplc`: Helen's groom, its body anim
under `shot_keep_P_name`); another groom's output 3 is not the anim's rest shape (t79's copies: up to 11.6 cm). <anim dir>: a clean
anim of W2's rig mesh (sandbox `t136_clean_anim/out/<shot>`, `rig_mesh.$F4.bgeo.sc`: the whole rig mesh a frame, its
caps, attributes and `groom_id`). What the run does, as the artist's shot would:
  1. The hair rig record frozen as W4's publish will write it (RIG_SKEL's dry run, `rig.from_json`; --no-freeze keeps
     the scene's own, which a v0.3 scene does not have: then nothing matches).
  2. Control (item 14): input 2 = the groom's own rig mesh at rest (output 3), input 4 = the rest scalp: output 1 must
     be the rest groom within 0.001 cm.
  3. Input 2 = the clean anim, input 4 = the shot's animated scalp (S-ROOT's head -> scalp copies on
     `shot_keep_P_name`, as accept_v02b_deform makes it); every frame of the anim, output 1 read and measured.

Measured per lock and frame (cm; qc_metrics' definitions, vectorised): every root's distance to the place of the
scalp face it is bound to on the animated scalp (the shot's own binding read again from the rest root; the user's
pick 2026-12-13; the plain nearest-surface distance is kept as `roots_nearest_surface`), the first 35 % stretch per strand (max and lock p95), the root-half joint turn (lock p95), folds (s6's
rule on the centre line of every 5th strand, as S-ROOT), and per frame pair the lock's largest hair move over its
tube's (pairs whose tube moves under 0.01 cm left out: the lead's grading in S-ROOT, a ratio of two float noises
otherwise). Item 10 on every --tube-every'th frame (qc_metrics.judge_tube, every 20th point). Graded by
qc_metrics.judge_shot; per lock kind (shot.lock_kind) too. The JSON is read by accept_v04.py.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import time

SUITE, HIP, ANIM, OUT = (a.replace("\\", "/") for a in sys.argv[1:5])
ARGS = sys.argv[5:]
SHOT = ARGS[ARGS.index("--shot") + 1] if "--shot" in ARGS else os.path.basename(ANIM.rstrip("/"))
TUBE_EVERY = int(ARGS[ARGS.index("--tube-every") + 1]) if "--tube-every" in ARGS else 15
sys.path.insert(0, SUITE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SUITE + "/.claude/skills/grooming-check/scripts")
import hou  # noqa: E402

# item 8's measure: the root of output 1's strand (input 0) against the place of its bound face on the animated
# scalp (input 1); the face and uv from its rest root (input 3, GROOM_REST, prim for prim) on the rest scalp (input 2)
ROOTS_VEX = """
vector r = point(0, "P", primpoint(0, @primnum, 0));
vector r0 = point(3, "P", primpoint(3, @primnum, 0));
int sp; vector suv;
xyzdist(2, r0, sp, suv);
f@rd = sp >= 0 ? distance(r, primuv(1, "P", sp, suv)) : xyzdist(1, r);
f@rd_near = xyzdist(1, r);
"""
import numpy as np  # noqa: E402
import accept_lib as lib  # noqa: E402
import qc_metrics as qc  # noqa: E402
from tools.fx.grooming import rig, shot  # noqa: E402

LIM = qc.SHOT_LIMITS
STILL_TUBE_CM = 0.01
result = {"shot": SHOT, "hip": HIP, "anim": ANIM, "done": False, "errors": []}


def write():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=float)


def floats(geo, name="P"):
    return np.frombuffer(geo.pointFloatAttribValuesAsString(name), np.float32).astype(float).reshape(-1, 3)


def main():
    t_all = time.perf_counter()
    ga, node = lib.open_scene(SUITE, HIP)
    net = node.parent()
    U = float(node.evalParm("unit_cm"))
    REST = node.evalParm("rest_frame")
    hou.setFrame(REST)
    data = ga.read_data(node)
    if "--no-freeze" not in ARGS:
        skel = node.node("RIG_SKEL")
        skel.cook(force=True)
        data.rig = rig.from_json(skel.geometry().attribValue("rig_record"))
        ga.write_data(node, data, "accept_v04: freeze the hair rig record")
    groups = {g.id: g.name for g in data.groups}
    kind = {lk.id: shot.lock_kind(lk.name, groups.get(lk.group, "")) for lk in data.locks}
    name = {lk.id: lk.name for lk in data.locks}
    result["record_locks"] = len(data.rig.locks) if data.rig else 0

    # the rest groom and its strands (points contiguous per strand, root first)
    rest_node = node.node("GROOM_REST")
    rest_node.cook()
    G = rest_node.geometry()
    P0 = floats(G) * U
    counts = np.array([p.numVertices() for p in G.prims()])
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    for j in (0, len(counts) // 2, len(counts) - 1):
        pts = [v.point().number() for v in G.prim(j).vertices()]
        assert pts == list(range(starts[j], starts[j] + counts[j])), "points not contiguous per strand"
    s_lock = np.array(G.primIntAttribValues("lock_id"))
    NS, NP = len(counts), len(P0)
    pt_strand = np.repeat(np.arange(NS), counts)
    locks = sorted(set(s_lock.tolist()))
    result.update({"strands": int(NS), "points": int(NP), "locks": len(locks), "rest_frame": REST, "unit_cm": U})

    # ---- 2. control: the groom's own rig mesh at rest and the rest scalp -> the rest groom ----
    om = net.createNode("object_merge", "accept_v04_rig_rest")
    om.parm("objpath1").set(node.node("RIG_MESH").path())
    om.parm("xformtype").set(0)
    ts = net.createNode("timeshift", "accept_v04_rest_scalp")
    ts.setInput(0, node.inputs()[0])
    ts.parm("frame").deleteAllKeyframes()
    ts.parm("frame").set(REST)
    node.setInput(2, om)
    node.setInput(3, ts)
    gnode = node.node("GROOM")
    for f in (REST, REST + 7):
        hou.setFrame(f)
        gnode.cook(force=True)
        d = np.linalg.norm(floats(gnode.geometry()) * U - P0, axis=1)
        sh = node.node("RIG_SHOT").geometry()
        result.setdefault("control", []).append({
            "frame": f, "max_cm": float(d.max()), "p95_cm": float(np.percentile(d, 95)),
            "moving": int(sh.attribValue("rig_moving")), "line": sh.attribValue("rig_line")})

    # ---- 3. the clean anim ----
    fnode = net.createNode("file", "accept_v04_rig_anim")
    fnode.parm("file").set(ANIM + "/rig_mesh.$F4.bgeo.sc")
    a_head, a_scalp = hou.copyNodesTo([net.node("head"), net.node("scalp")], net)
    a_head.setInput(0, net.node("shot_keep_P_name"))
    a_scalp.setInput(0, a_head)
    a_head.parm("group").set("@name=Geo_Head @name=Geo_Head_LOCDUP")
    node.setInput(2, fnode)
    node.setInput(3, a_scalp)
    om_g = net.createNode("object_merge", "accept_v04_groom")
    om_g.parm("objpath1").set(gnode.path())
    om_g.parm("xformtype").set(0)
    # item 8 (the user's pick, 2026-12-13, "measure against the face it rides on"): each root against the scalp face it is bound to,
    # read the way the shot binds it (VEX_SHOT_BIND: xyzdist of the rest root to the rest scalp IN_SCALP gives the
    # face and its uv) and found on the animated scalp by primuv; xyzdist to the animated scalp (`rd_near`) is kept
    # for the record: on a face that bends out of plane it reads a root riding that face up to 0.16 cm off (t197).
    om_rs = net.createNode("object_merge", "accept_v04_rest_scalp_in")
    om_rs.parm("objpath1").set(node.node("IN_SCALP").path())
    om_rs.parm("xformtype").set(0)
    om_rg = net.createNode("object_merge", "accept_v04_rest_groom")
    om_rg.parm("objpath1").set(rest_node.path())
    om_rg.parm("xformtype").set(0)
    roots = net.createNode("attribwrangle", "accept_v04_roots")
    roots.setInput(0, om_g)
    roots.setInput(1, a_scalp)
    roots.setInput(2, om_rs)
    roots.setInput(3, om_rg)
    roots.parm("class").set(1)
    roots.parm("snippet").set(ROOTS_VEX)
    frames = sorted(int(re.search(r"\.(\d+)\.bgeo", p).group(1)) for p in glob.glob(ANIM + "/rig_mesh.*.bgeo.sc"))
    result["frames"] = [frames[0], frames[-1], len(frames)]

    # tube (the anim's rig mesh) per lock, and the rest rig mesh for item 10
    rig_rest = node.node("RIG_MESH").geometry()
    TR0 = floats(rig_rest) * U
    t_lock = np.array(rig_rest.pointIntAttribValues("lock_id"))
    tris = qc.triangulate([p.numVertices() for p in rig_rest.prims()],
                          [v.point().number() for p in rig_rest.prims() for v in p.vertices()])
    tri_lock = t_lock[tris[:, 0]]
    TUBE_IX = {k: np.flatnonzero(t_lock == k) for k in locks}

    # fixed per strand: the first 35 % (qc.stretch_first), root-half joints (qc.joint_turn), centre-line strands
    seg0 = np.linalg.norm(np.diff(P0, axis=0), axis=1)
    same = pt_strand[1:] == pt_strand[:-1]
    seg0 = np.where(same, seg0, 0.0)
    cum = np.concatenate([[0], np.cumsum(seg0)])
    end_arc = cum[1:] - cum[starts][pt_strand[:-1]]                    # arc at the end of each segment
    total = (cum[starts + counts - 1] - cum[starts])
    first = same & (end_arc <= LIM["stretch_share"] * total[pt_strand[:-1]] + 1e-9)
    first[starts[counts > 1]] = True
    REST35 = np.bincount(pt_strand[:-1], weights=np.where(first, seg0, 0.0), minlength=NS)
    h = np.maximum(3, (counts * LIM["joint_share"]).astype(int))
    local = np.arange(NP) - starts[pt_strand]
    jmask = np.zeros(NP, bool)
    jmask[1:-1] = same[:-1] & same[1:]
    jmask &= (local >= 1) & (local <= h[pt_strand] - 2)

    def joints(P):
        t = np.diff(P, axis=0)
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-18)
        c = np.ones(NP)
        c[1:-1] = (t[1:] * t[:-1]).sum(1)
        return np.degrees(np.arccos(np.clip(c, -1, 1)))
    J0 = joints(P0)
    LS = {k: np.flatnonzero(s_lock == k) for k in locks}
    LP = {k: np.flatnonzero(s_lock[pt_strand] == k) for k in locks}
    CL = {k: LS[k][::5] for k in locks}

    def centre(P, k):
        return qc.centre_line([P[starts[j]:starts[j] + counts[j]] for j in CL[k]])

    def ring_line(TP, k):
        return qc.ring_centres(TP[TUBE_IX[k]], config_rings, config_sides)
    config_rings, config_sides = 24, 8
    H0 = {k: centre(P0, k) for k in locks}
    T0 = {k: ring_line(TR0, k) for k in locks}

    rows, steps, still, cook_s, tube_rows, lines = [], [], 0, [], [], {}
    prev = prev_t = None
    match_s = None
    import apps.houdini.grooming_shot as gshot
    gshot._MATCH.pop(node.sessionId(), None)          # the setup cooks matched already: time the match on frame 0
    for fi, f in enumerate(frames):
        hou.setFrame(f)
        t0 = time.perf_counter()
        gnode.cook()
        cook_s.append((f, time.perf_counter() - t0))
        sh = node.node("RIG_SHOT").geometry()
        if sh.attribValue("rig_matched_now") and match_s is None:
            match_s = float(sh.attribValue("rig_match_s"))
        if sh.attribValue("rig_line"):
            lines[f] = sh.attribValue("rig_line")
        if fi == 0:
            result["info_first_frame"] = list(sh.attribValue("rig_info"))
            result["moving_first_frame"] = int(sh.attribValue("rig_moving"))
        P = floats(gnode.geometry()) * U
        fnode.cook()
        TP = floats(fnode.geometry()) * U
        roots.cook(force=True)
        rd = np.asarray(roots.geometry().primFloatAttribValues("rd")) * U
        rd_near = np.asarray(roots.geometry().primFloatAttribValues("rd_near")) * U
        near_i = int(rd_near.argmax())
        result.setdefault("roots_nearest_surface", []).append(
            {"frame": int(f), "max_cm": float(rd_near[near_i]), "lock": int(s_lock[near_i])})
        seg = np.where(same, np.linalg.norm(np.diff(P, axis=0), axis=1), 0.0)
        st = np.bincount(pt_strand[:-1], weights=np.where(first, seg, 0.0), minlength=NS) / np.maximum(REST35, 1e-12)
        jd = np.where(jmask, joints(P) - J0, -1e9)
        jmax = np.maximum.reduceat(jd, starts)
        for k in locks:
            ls = LS[k]
            jl = jmax[ls]
            jl = jl[jl > -1e8]
            gap = qc.root_gap(rd[ls], np.zeros(len(ls), int))[0]
            fold = qc.is_fold(H0[k], centre(P, k), T0[k], ring_line(TP, k))
            rows.append({"lock": int(k), "frame": int(f), "strands": int(len(ls)), "unpaired": 0,
                         "roots_p95_cm": gap["p95_cm"], "roots_max_cm": gap["max_cm"], "roots": gap["roots"],
                         "stretch_max": float(st[ls].max()), "stretch_p95": float(np.percentile(st[ls], 95)),
                         "joint_p95_deg": float(np.percentile(jl, 95)) if len(jl) else 0.0, "fold": bool(fold)})
            if prev is not None:
                hm = float(np.linalg.norm(P[LP[k]] - prev[LP[k]], axis=1).max())
                tm = float(np.linalg.norm(TP[TUBE_IX[k]] - prev_t[TUBE_IX[k]], axis=1).max())
                if tm < STILL_TUBE_CM:
                    still += 1
                else:
                    steps.append({"lock": int(k), "frame": int(f), "hair_max_cm": hm, "tube_max_cm": tm,
                                  "ratio": hm / tm})
        if fi % TUBE_EVERY == 0 or f == frames[-1]:
            t = time.perf_counter()
            tj = qc.judge_tube(P0, TR0, P, TP, tris, s_lock[pt_strand], tri_lock)
            tube_rows.append({"frame": int(f), "diff_cm": tj["diff_cm"], "own_diff_cm": tj["own_diff_cm"],
                              "pass": tj["pass"], "seconds": time.perf_counter() - t,
                              "locks_over": sorted([[name.get(k, str(k)), round(r["own_diff_cm"], 4)]
                                                    for k, r in tj["by_lock"].items() if not r["pass"]],
                                                   key=lambda x: -abs(x[1]))[:8],
                              "own_by_lock": {str(k): r["own_diff_cm"] for k, r in tj["by_lock"].items()}})
        prev, prev_t = P, TP
        if fi % 10 == 0:
            print(SHOT, "frame", f, "%.1f s" % (time.perf_counter() - t_all), flush=True)
            result["rows_so_far"] = len(rows)
            write()

    judged = qc.judge_shot(rows, steps, grade_joint=SHOT == "sh025")
    by_kind = {}
    for kd in (shot.KIND_BACK, shot.KIND_BASE, shot.KIND_BANG):
        ks = {k for k in locks if kind.get(k) == kd}
        rk = [r for r in rows if r["lock"] in ks]
        sk = [s for s in steps if s["lock"] in ks]
        if not rk:
            continue
        by_kind[kd] = {"locks": len(ks), "zone": shot.zone_text(kd),
                       "judged": qc.judge_shot(rk, sk, grade_joint=SHOT == "sh025"),
                       "roots_p95_worst_cm": max(r["roots_p95_cm"] for r in rk),
                       "stretch_p95_worst": max(r["stretch_p95"] for r in rk),
                       "joint_over_30": sum(1 for r in rk if r["joint_p95_deg"] > LIM["joint_turn_deg"]),
                       "steps_over_1.4": sum(1 for s in sk if s["ratio"] > LIM["frame_step"]),
                       "tube_own_diff_worst_cm": max((abs(v) for t in tube_rows for k2, v in t["own_by_lock"].items()
                                                      if int(k2) in ks), default=None)}
    def worst(items, key, n=6):
        return [[name.get(r["lock"], r["lock"]), r["frame"], round(r[key], 4)]
                for r in sorted(items, key=lambda r: -r[key])[:n]]
    cooks = [c for f, c in cook_s[1:]]
    result.update({
        "judged": judged, "by_kind": by_kind, "steps_left_out_still_tube": still, "steps": len(steps),
        "lock_frames": len(rows), "tube": tube_rows, "lines": {str(k): v for k, v in lines.items()},
        "worst_roots": worst(rows, "roots_max_cm"), "worst_stretch": worst(rows, "stretch_max"),
        "worst_joint": worst(rows, "joint_p95_deg"), "worst_steps": worst(steps, "ratio"),
        "folds": [[name.get(r["lock"]), r["frame"]] for r in rows if r["fold"]][:12],
        "match_s": match_s, "frame_cook_s": {"median": float(np.median(cooks)), "max": float(np.max(cooks)),
                                             "first": float(cook_s[0][1])},
        "errors": lib.node_errors(node), "seconds": time.perf_counter() - t_all, "done": True})
    result.pop("rows_so_far", None)
    write()
    print(json.dumps({k: result[k] for k in ("judged", "control", "match_s", "frame_cook_s", "steps",
                                             "steps_left_out_still_tube")}, indent=1, default=float), flush=True)


try:
    main()
except Exception as e:                                   # the JSON says why; hython's exit code is not reliable
    import traceback
    result["errors"].append(traceback.format_exc()[-3000:])
    write()
    print(traceback.format_exc(), flush=True)
os._exit(0)
