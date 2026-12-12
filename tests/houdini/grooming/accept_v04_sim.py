"""One run of accept_v04.py's W6 step (item 12, plan 5.6, P11 (a): the sim fallback hook), in a process of its own:

    hython accept_v04_sim.py <suite> <scene> <anim dir> <out.json> --mode base|nosim|pass|moved|vellum
                             [--shot sh025] [--every 1] [--locks 4]

<scene> and <anim dir> as accept_v04_shot.py: t134_s_anim's `<shot>_s_anim.hiplc` and W2's clean rig mesh anim
(`t136_clean_anim/out/<shot>`). Every mode freezes the rig record, wires input 2 = the clean anim and input 3 = the
animated scalp as the shot step does, then per frame reads output 1 (GROOM) and the others:

- base:   <suite> is main's build (no W6), nothing marked: outputs 1-3 per frame, whole and per lock.
- nosim:  this build, the --locks longest back locks marked Houdini sim, input 4 NOT wired: must equal base.
- pass:   marked, input 4 = an Object Merge of <node>/SIM_GUIDES (output 4 unchanged, the hook wired with nothing
          simmed): the sim locks follow the rig's guide, so their hair is the rig follow's.
- moved:  marked, input 4 = output 4 bent by a known swing (each guide point turned about the root, the angle growing
          along the guide and with the frame, up to SWING_DEG): the sim locks must follow the bent guide.
- vellum: marked, input 4 = a tiny Vellum hair sim of output 4 (root pinned to the animation): a smoke run.

What is measured (cm): per lock and frame the sha1 of its points (other locks byte-equal); per sim lock, every point
of every 5th strand past its root zone (the bind's `rs_w` 1) in the ring frame at its own station (the bind's `rs_r`,
lerped as VEX_SHOT_DEFORM's rig_frame does) of the frames the deform used (`rig_sim_wired`'s lines): (width, depth,
normal) offsets, saved to <out>.npz. A lock carried by its guide like a tube's spine keeps the same offsets whatever
the guide does, so accept_v04.judge_sim compares them run against run (pass / moved / vellum). The frames' centres
against the guide on input 4 (its points past the root), every sim lock's roots against their bound scalp face
(accept_v04_shot's ROOTS_VEX), output 4's roots against their bound place, and how far the hair moved.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys
import time

SUITE, HIP, ANIM, OUT = (a.replace("\\", "/") for a in sys.argv[1:5])
ARGS = sys.argv[5:]


def _opt(name, default):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


MODE = _opt("--mode", "nosim")
SHOT = _opt("--shot", os.path.basename(ANIM.rstrip("/")))
EVERY = int(_opt("--every", "1"))
N_LOCKS = int(_opt("--locks", "4"))
SWING_DEG = 25.0
OTHER_STEP = 200            # every 200th strand point of a lock not simmed, kept per frame (base / nosim)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SUITE)
sys.path.insert(0, HERE)
import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402

NODE = [None]
result = {"mode": MODE, "shot": SHOT, "hip": HIP, "anim": ANIM, "suite": SUITE, "done": False, "errors": []}

# moved: every guide point turned about the guide's root by an angle growing with its arc share (u^1.5) and the frame
SWING_VEX = """
int pts[] = primpoints(0, @primnum);
int np = len(pts);
if (np < 2) return;
vector root = point(0, "P", pts[0]);
float L[]; resize(L, np); L[0] = 0;
for (int i = 1; i < np; i++) L[i] = L[i - 1] + distance(vector(point(0, "P", pts[i])), vector(point(0, "P", pts[i - 1])));
vector axis = normalize(cross(vector(point(0, "P", pts[np - 1])) - root, {0, 1, 0}) + {1e-6, 0, 0});
float amp = radians(chf("swing_deg")) * sin(@Frame / 7.0 + i@lock_id);
for (int i = 1; i < np; i++) {
    float u = L[i] / max(L[np - 1], 1e-9);
    matrix3 m = ident();
    rotate(m, amp * pow(u, 1.5), axis);
    setpointattrib(0, "P", pts[i], root + (vector(point(0, "P", pts[i])) - root) * m);
}
"""
ROOTS_VEX = """
vector r = point(0, "P", primpoint(0, @primnum, 0));
vector r0 = point(3, "P", primpoint(3, @primnum, 0));
int sp; vector suv;
xyzdist(2, r0, sp, suv);
f@rd = sp >= 0 ? distance(r, primuv(1, "P", sp, suv)) : xyzdist(1, r);
"""
GUIDE_ROOTS_VEX = """
vector r = point(0, "P", primpoint(0, @primnum, 0));
vector r0 = point(0, "rest", primpoint(0, @primnum, 0));
int sp; vector suv;
xyzdist(2, r0, sp, suv);
f@rd = sp >= 0 ? distance(r, primuv(1, "P", sp, suv)) : 1e9;
"""


def write():
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=1, default=float)


def floats(geo, name="P"):
    return np.frombuffer(geo.pointFloatAttribValuesAsString(name), np.float32).astype(float).reshape(-1, 3)


def sha(geo):
    h = hashlib.sha1()
    if geo is None:
        return None
    h.update(geo.pointFloatAttribValuesAsString("P"))
    h.update(np.asarray([p.numVertices() for p in geo.prims()], np.int64).tobytes())
    return h.hexdigest()


def frames_of_lines(geo):
    """{lock id: (centres, a, b, n)} of a ring-frame geometry (grooming_shot._write_lines' layout)."""
    out = {}
    if geo is None or geo.findPrimAttrib("lock_id") is None or not len(geo.iterPoints()):
        return out
    P, A, B, N = (floats(geo, k) for k in ("P", "ax", "ay", "an"))
    for prim, lid in zip(geo.iterPrims(), geo.primIntAttribValues("lock_id")):
        ix = [v.point().number() for v in prim.vertices()]
        out[int(lid)] = (P[ix], A[ix], B[ix], N[ix])
    return out


def station_offsets(X, st, fr):
    """Points X (N, 3) at their stations `st` (N) in ring frames `fr` = (C, A, B, Nn), lerped as VEX's rig_frame:
    centre and normal lerped (normal normalised), width axis lerped then made square to it, depth = n x a. (N, 3)."""
    C, A, B, Nn = fr
    R = len(C)
    i0 = np.clip(np.floor(st).astype(int), 0, R - 2)
    t = np.clip(st - i0, 0.0, 1.0)[:, None]
    c = C[i0] * (1 - t) + C[i0 + 1] * t
    n = Nn[i0] * (1 - t) + Nn[i0 + 1] * t
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    a = A[i0] * (1 - t) + A[i0 + 1] * t
    a -= n * np.einsum("rk,rk->r", a, n)[:, None]
    a /= np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-30)
    b = np.cross(n, a)
    d = X - c
    return np.stack([np.einsum("rk,rk->r", d, a), np.einsum("rk,rk->r", d, b), np.einsum("rk,rk->r", d, n)], 1)


def main():
    t_all = time.perf_counter()
    ga, node = lib.open_scene(SUITE, HIP)
    net = node.parent()
    from tools.fx.grooming import config, rig, shot
    U = float(node.evalParm("unit_cm"))
    REST = node.evalParm("rest_frame")
    hou.setFrame(REST)
    data = ga.read_data(node)
    skel = node.node("RIG_SKEL")
    skel.cook(force=True)
    data.rig = rig.from_json(skel.geometry().attribValue("rig_record"))
    ga.write_data(node, data, "accept_v04_sim: freeze the hair rig record")
    data = ga.read_data(node)
    NODE[0] = node
    groups = {g.id: g.name for g in data.groups}
    names = {lk.id: lk.name for lk in data.locks}
    # the sim locks: the --locks longest back locks of the rig record (the long hair W6 is for)
    rest_frames = node.node("rig_rest_frames")
    rest_frames.cook(force=True)
    rf = frames_of_lines(rest_frames.geometry())
    backs = [lk.id for lk in data.locks if shot.lock_kind(lk.name, groups.get(lk.group, "")) == shot.KIND_BACK
             and lk.id in rf]
    length = {i: float(np.linalg.norm(np.diff(rf[i][0], axis=0), axis=1).sum()) * U for i in backs}
    sim_ids = sorted(sorted(backs, key=lambda i: -length[i])[:N_LOCKS])
    result["sim_locks"] = {str(i): {"name": names[i], "length_cm": round(length[i], 2)} for i in sim_ids}
    if MODE != "base":
        for lk in data.locks:
            if lk.id in sim_ids:
                lk.motion = config.MOTION_HOUDINI_SIM
        ga.write_data(node, data, "accept_v04_sim: mark the sim locks Houdini sim")

    fnode = net.createNode("file", "accept_v04_rig_anim")
    fnode.parm("file").set(ANIM + "/rig_mesh.$F4.bgeo.sc")
    a_head, a_scalp = hou.copyNodesTo([net.node("head"), net.node("scalp")], net)
    a_head.setInput(0, net.node("shot_keep_P_name"))
    a_scalp.setInput(0, a_head)
    a_head.parm("group").set("@name=Geo_Head @name=Geo_Head_LOCDUP")
    node.setInput(2, fnode)
    node.setInput(3, a_scalp)
    frames = sorted(int(re.search(r"\.(\d+)\.bgeo", p).group(1)) for p in glob.glob(ANIM + "/rig_mesh.*.bgeo.sc"))
    frames = frames[::EVERY] if MODE != "vellum" else frames        # a sim needs every frame
    result["frames"] = [frames[0], frames[-1], len(frames)]

    sim_in = None
    if MODE in ("pass", "moved", "vellum"):
        om = net.createNode("object_merge", "accept_v04_sim_guides")
        om.parm("objpath1").set(node.path() + "/SIM_GUIDES")
        om.parm("xformtype").set(0)
        sim_in = om
        if MODE == "moved":
            sw = net.createNode("attribwrangle", "accept_v04_swing")
            sw.setInput(0, om)
            sw.parm("class").set(1)
            sw.parm("snippet").set(SWING_VEX)
            sw.addSpareParmTuple(hou.FloatParmTemplate("swing_deg", "Swing", 1, (SWING_DEG,)))
            sim_in = sw
        elif MODE == "vellum":
            cons = net.createNode("vellumconstraints", "accept_v04_vellum_cons")
            cons.setInput(0, om)
            cons.parm("constrainttype").set("hair")
            cons.parm("pingroup").set("@pin==1")
            cons.parm("matchanimation").set(1)
            solver = net.createNode("vellumsolver", "accept_v04_vellum")
            solver.setInput(0, cons, 0)
            solver.setInput(1, cons, 1)
            solver.setInput(2, cons, 2)
            solver.parm("startframe").set(frames[0])
            sim_in = solver
        node.setInput(4, sim_in)

    gnode = node.node("GROOM")
    rest_node = node.node("GROOM_REST")
    rest_node.cook()
    s_lock = np.array(rest_node.geometry().primIntAttribValues("lock_id"))
    counts = np.array([p.numVertices() for p in rest_node.geometry().prims()])
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    pt_lock = np.repeat(s_lock, counts)
    LP = {int(k): np.flatnonzero(pt_lock == k) for k in np.unique(s_lock)}
    # the bind (rest): each strand point's station and root-zone weight, in output 1's point order
    bind = node.node("groom_rig_bind")
    bind.cook(force=True)
    BG = bind.geometry()
    if len(BG.iterPoints()) != len(pt_lock):
        raise RuntimeError(f"groom_rig_bind has {len(BG.iterPoints())} points, GROOM_REST {len(pt_lock)}")
    st_all = np.asarray(BG.pointFloatAttribValues("rs_r"), float)
    w_all = np.asarray(BG.pointFloatAttribValues("rs_w"), float)
    SAMPLE = {}
    for i in sim_ids:
        strands = np.flatnonzero(s_lock == i)[::5]
        ix = np.concatenate([np.arange(starts[j], starts[j] + counts[j]) for j in strands])
        SAMPLE[i] = ix[w_all[ix] >= 1.0 - 1e-6]
    result["sample_points"] = {str(i): int(len(v)) for i, v in SAMPLE.items()}
    local = {i: [] for i in sim_ids}

    # roots of the sim locks against their bound face (accept_v04_shot's measure), and output 4's roots
    om_g = net.createNode("object_merge", "accept_v04_groom")
    om_g.parm("objpath1").set(gnode.path())
    om_g.parm("xformtype").set(0)
    om_rs = net.createNode("object_merge", "accept_v04_rest_scalp_in")
    om_rs.parm("objpath1").set(node.node("IN_SCALP").path())
    om_rs.parm("xformtype").set(0)
    om_rg = net.createNode("object_merge", "accept_v04_rest_groom")
    om_rg.parm("objpath1").set(rest_node.path())
    om_rg.parm("xformtype").set(0)
    roots = net.createNode("attribwrangle", "accept_v04_roots")
    for i, src in enumerate((om_g, a_scalp, om_rs, om_rg)):
        roots.setInput(i, src)
    roots.parm("class").set(1)
    roots.parm("snippet").set(ROOTS_VEX)
    g_roots = None
    if node.node("SIM_GUIDES") is not None:
        om_sg = net.createNode("object_merge", "accept_v04_guides_out")
        om_sg.parm("objpath1").set(node.path() + "/SIM_GUIDES")
        om_sg.parm("xformtype").set(0)
        g_roots = net.createNode("attribwrangle", "accept_v04_guide_roots")
        for i, src in enumerate((om_sg, a_scalp, om_rs)):
            g_roots.setInput(i, src)
        g_roots.parm("class").set(1)
        g_roots.parm("snippet").set(GUIDE_ROOTS_VEX)

    sim_set = set(sim_ids)
    rows, cook_s = [], []
    # base / nosim: every OTHER_STEP-th point of each other lock per frame (cm), so a lock whose SHA-1 differs from
    # main's can be measured (a cold cook is not byte-stable: t198 lock 40)
    keep_other = MODE == "nosim" or MODE.startswith("base")
    other_pts = {k: [] for k in LP if k not in sim_set} if keep_other else {}
    for fi, f in enumerate(frames):
        hou.setFrame(f)
        t0 = time.perf_counter()
        gnode.cook()
        cook_s.append(time.perf_counter() - t0)
        G = gnode.geometry()
        P = floats(G)
        row = {"frame": int(f), "output1": sha(G), "per_lock": {}}
        for k, ix in LP.items():
            row["per_lock"][str(k)] = hashlib.sha1(P[ix].astype(np.float32).tobytes()).hexdigest()[:16]
            if k in other_pts:
                other_pts[k].append((P[ix][::OTHER_STEP] * U).astype(np.float32))
        for out_i, nm in ((2, "output2"), (3, "output3")):
            try:
                row[nm] = sha(node.geometry(out_i))
            except Exception:
                row[nm] = None
        if MODE != "base":
            sw = node.node("rig_sim_wired")
            fr = frames_of_lines(sw.geometry())
            sh = sw.geometry()
            row["line"] = str(sh.attribValue("rig_line")) if sh.findGlobalAttrib("rig_line") else ""
            if sh.findGlobalAttrib("sim_following") is not None:
                row["sim_following"] = int(sh.attribValue("sim_following"))
            row["tips"] = {}
            for i in sim_ids:
                ix = SAMPLE[i]
                row["tips"][str(i)] = (P[ix].mean(axis=0) * U).tolist()      # where the lock's hair is (moved check)
                local[i].append(station_offsets(P[ix], st_all[ix], fr[i]) * U if i in fr
                                else np.full((len(ix), 3), np.nan))
            if sim_in is not None:                       # the frames' centres = the guide on input 4, past its root
                sg = sim_in.geometry()
                gl = {int(l): floats(sg)[[v.point().number() for v in pr.vertices()]]
                      for pr, l in zip(sg.iterPrims(), sg.primIntAttribValues("lock_id"))}
                row["centres_off_guide_cm"] = max(
                    (float(np.abs(fr[i][0] - gl[i][1:]).max()) * U for i in sim_ids if i in fr and i in gl
                     and len(gl[i]) == len(fr[i][0]) + 1), default=None)
            roots.cook(force=True)
            rd = np.asarray(roots.geometry().primFloatAttribValues("rd")) * U
            row["roots"] = {str(i): {"max_cm": float(rd[s_lock == i].max()),
                                     "p95_cm": float(np.percentile(rd[s_lock == i], 95))} for i in sim_ids}
            if g_roots is not None:
                g_roots.cook(force=True)
                gg = g_roots.geometry()
                row["guides"] = {"prims": len(gg.iterPrims()),
                                 "root_max_cm": float(max(gg.primFloatAttribValues("rd"), default=0.0)) * U,
                                 "locks": sorted(int(x) for x in gg.primIntAttribValues("lock_id"))
                                 if gg.findPrimAttrib("lock_id") else []}
        row["others_moved"] = None
        rows.append(row)
        if fi % 10 == 0:
            print(MODE, SHOT, "frame", f, "%.1f s" % (time.perf_counter() - t_all), flush=True)
            result["rows"] = rows
            write()
    if MODE != "base" or other_pts:
        np.savez_compressed(OUT[:-5] + ".npz", **{f"L{i}": np.asarray(v, np.float64) for i, v in local.items()},
                            **{f"O{k}": np.asarray(v) for k, v in other_pts.items()},
                            frames=np.asarray([r["frame"] for r in rows]))
    result.update({"rows": rows, "sim_ids": sim_ids, "other_ids": sorted(set(LP) - sim_set),
                   "frame_cook_s": {"median": float(np.median(cook_s[1:] or cook_s)), "max": float(max(cook_s))},
                   "errors": lib.node_errors(node), "seconds": time.perf_counter() - t_all, "done": True})
    write()
    print(json.dumps({k: result[k] for k in ("mode", "sim_locks", "frames", "frame_cook_s", "errors")}, indent=1,
                     default=float), flush=True)


try:
    main()
except Exception:                                        # the JSON says why; hython's exit code is not reliable
    import traceback
    result["errors"].append(traceback.format_exc()[-3000:])
    if NODE[0] is not None:
        try:
            result["node_errors"] = lib.node_errors(NODE[0])[:12]
        except Exception:
            pass
    write()
    print(traceback.format_exc(), flush=True)
os._exit(0)
