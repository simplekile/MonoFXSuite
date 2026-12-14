"""Motion "Modelled mesh" per lock (plan docs/plans/grooming_v0_4.md, block "Modelled mesh per lock"; the user's ask
2026-12-14), one shot in a process of its own (hython), and the comparison of runs (plain python):

    hython accept_v04_modelled.py run <suite> <scene> <anim dir> <out dir> --mode mixed|cards [--back] [--frames a,b,c]
                                  [--no-ref]   (no roots / v0.2b reference: the frame cook alone)
                                  [--panel]    (with --back, mixed: the line under the Motion row through the
                                                controller, with the cards and with the rig mesh alone)
    python accept_v04_modelled.py compare <runs dir> <out.json>

<scene>: t134_s_anim's `<shot>_s_anim.hiplc` copy (input 2 = the shot's animated modelled cards, OUT_HAIR_ANIM).
<anim dir>: the clean rig mesh anim of that shot (t136_clean_anim/out/<shot>, `rig_mesh.$F4.bgeo.sc`). The run freezes
the hair rig record as accept_v04_shot.py does, wires input 4 to the shot's animated scalp, and:
  --mode mixed: input 2 = the rig mesh anim MERGED with the cards (both at once, as a shot will give them);
  --mode cards: input 2 = the cards alone (v0.2b's input);
  --back: every lock of kind back on Modelled mesh (this build only; main's record refuses the value).
Per frame it writes output 1's P (`P_<frame>.npy`, float32, cm) and the strands' lock ids (`lock.npy`, `counts.npy`).
With --back on a mixed input it also measures, per lock and frame, every root against the place of its bound scalp face
on the animated scalp (accept_v04_shot.py's ROOTS_VEX), and the Modelled-mesh locks against v0.2b's piece deform of the
same frame (input 2 switched to the cards alone, `ref_<frame>.npy`) beyond W5's root zone of the lock's kind.

`compare` reads every run of a shot (`<runs dir>/<tag>/run.json`) and grades: roots 0 lock-frames over 0.1 cm; the
Modelled-mesh locks within 0.1 cm p95 of v0.2b beyond the zone; the rig-mesh locks of the --back run equal to main's
all-rig run; this build's all-rig and cards runs equal to main's. "Equal" allows main's own run-to-run spread (two
main runs of each kind): no build is byte-stable from run to run (CLAUDE.md, t79 s5).
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import time

import numpy as np

ROOTS_VEX = """
vector r = point(0, "P", primpoint(0, @primnum, 0));
vector r0 = point(3, "P", primpoint(3, @primnum, 0));
int sp; vector suv;
xyzdist(2, r0, sp, suv);
f@rd = sp >= 0 ? distance(r, primuv(1, "P", sp, suv)) : xyzdist(1, r);
"""
ROOT_LIMIT_CM, MM_P95_CM = 0.1, 0.1


def floats(geo, name="P"):
    return np.frombuffer(geo.pointFloatAttribValuesAsString(name), np.float32).astype(float).reshape(-1, 3)


def run(argv):
    suite, hip, anim, out = (a.replace("\\", "/") for a in argv[:4])
    args = argv[4:]
    mode = args[args.index("--mode") + 1]
    back = "--back" in args
    os.makedirs(out, exist_ok=True)
    sys.path.insert(0, suite)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import hou
    import accept_lib as lib
    from tools.fx.grooming import rig, shot
    res = {"suite": suite, "hip": hip, "mode": mode, "back": back, "done": False, "frames": {}}

    def write():
        with open(out + "/run.json", "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, default=float)

    ga, node = lib.open_scene(suite, hip)
    net = node.parent()
    U = float(node.evalParm("unit_cm"))
    REST = node.evalParm("rest_frame")
    hou.setFrame(REST)
    data = ga.read_data(node)
    skel = node.node("RIG_SKEL")
    skel.cook(force=True)
    data.rig = rig.from_json(skel.geometry().attribValue("rig_record"))
    groups = {g.id: g.name for g in data.groups}
    kind = {lk.id: shot.lock_kind(lk.name, groups.get(lk.group, "")) for lk in data.locks}
    if back:
        from tools.fx.grooming import config
        for lk in data.locks:
            if kind[lk.id] == shot.KIND_BACK:
                lk.motion = config.MOTION_MODELLED_MESH
    ga.write_data(node, data, "accept_v04_modelled: rig record, motions")
    res["kind"] = {str(k): v for k, v in kind.items()}
    res["modelled"] = sorted(k for k, v in kind.items() if back and v == shot.KIND_BACK)

    rest_node = node.node("GROOM_REST")
    rest_node.cook()
    G = rest_node.geometry()
    P0 = floats(G) * U
    counts = np.array([p.numVertices() for p in G.prims()])
    s_lock = np.array(G.primIntAttribValues("lock_id"))
    np.save(out + "/lock.npy", s_lock)
    np.save(out + "/counts.npy", counts)
    np.save(out + "/rest.npy", P0.astype(np.float32))

    cards = node.inputs()[2]
    fnode = net.createNode("file", "accept_mm_rig_anim")
    fnode.parm("file").set(anim + "/rig_mesh.$F4.bgeo.sc")
    mixed = net.createNode("merge", "accept_mm_mixed")
    mixed.setInput(0, fnode)
    mixed.setInput(1, cards)
    a_head, a_scalp = hou.copyNodesTo([net.node("head"), net.node("scalp")], net)
    a_head.setInput(0, net.node("shot_keep_P_name"))
    a_scalp.setInput(0, a_head)
    a_head.parm("group").set("@name=Geo_Head @name=Geo_Head_LOCDUP")
    node.setInput(2, mixed if mode == "mixed" else cards)
    node.setInput(3, a_scalp)
    gnode = node.node("GROOM")
    roots = None
    if back and mode == "mixed" and "--no-ref" not in args:
        om_g = net.createNode("object_merge", "accept_mm_groom")
        om_g.parm("objpath1").set(gnode.path())
        om_g.parm("xformtype").set(0)
        om_rs = net.createNode("object_merge", "accept_mm_rest_scalp")
        om_rs.parm("objpath1").set(node.node("IN_SCALP").path())
        om_rs.parm("xformtype").set(0)
        om_rg = net.createNode("object_merge", "accept_mm_rest_groom")
        om_rg.parm("objpath1").set(rest_node.path())
        om_rg.parm("xformtype").set(0)
        roots = net.createNode("attribwrangle", "accept_mm_roots")
        for i, src in enumerate((om_g, a_scalp, om_rs, om_rg)):
            roots.setInput(i, src)
        roots.parm("class").set(1)
        roots.parm("snippet").set(ROOTS_VEX)
    all_frames = sorted(int(re.search(r"\.(\d+)\.bgeo", p).group(1)) for p in glob.glob(anim + "/rig_mesh.*.bgeo.sc"))
    if "--frames" in args:
        frames = [int(x) for x in args[args.index("--frames") + 1].split(",")]
    else:
        frames = [all_frames[int(round(k * (len(all_frames) - 1) / 4))] for k in range(5)]
    res["frames_run"] = frames
    write()
    for f in frames:
        hou.setFrame(f)
        t0 = time.perf_counter()
        gnode.cook(force=True)
        cook_s = time.perf_counter() - t0
        P = floats(gnode.geometry()) * U
        np.save(f"{out}/P_{f}.npy", P.astype(np.float32))
        sh = node.node("RIG_SHOT").geometry()
        row = {"cook_s": cook_s, "points": len(P),
               "line": sh.attribValue("rig_line") if sh.findGlobalAttrib("rig_line") else "",
               "info": list(sh.attribValue("rig_info")) if sh.findGlobalAttrib("rig_info") else [],
               "moving": int(sh.attribValue("rig_moving")) if sh.findGlobalAttrib("rig_moving") else -1,
               "mm_following": int(sh.attribValue("mm_following")) if sh.findGlobalAttrib("mm_following") else -1,
               "errors": lib.node_errors(node)[:5]}
        if roots is not None:
            roots.cook(force=True)
            rd = np.asarray(roots.geometry().primFloatAttribValues("rd")) * U
            np.save(f"{out}/roots_{f}.npy", rd.astype(np.float32))
            # v0.2b of the same frame: input 2 = the cards alone (every lock by its piece)
            node.setInput(2, cards)
            t1 = time.perf_counter()
            gnode.cook(force=True)
            row["ref_cook_s"] = time.perf_counter() - t1
            np.save(f"{out}/ref_{f}.npy", (floats(gnode.geometry()) * U).astype(np.float32))
            node.setInput(2, mixed)
        res["frames"][str(f)] = row
        write()
        print("frame", f, round(cook_s, 2), row["line"][:160], flush=True)
    if "--panel" in args and back and mode == "mixed":
        res["panel"] = _panel_lines(ga, node, data, res["modelled"], mixed, fnode)
        print("panel", json.dumps(res["panel"])[:400], flush=True)
    res["done"] = True
    write()


# ---------------------------------------------------------------------------------------------------------------------
# compare (no hou)

def _panel_lines(ga, node, data, modelled_ids, mixed, rig_only):
    """The line under the Motion row (the user's pick B, t210), from a real shot cook through the controller: with the
    cards in input 2 every modelled lock follows; with the rig mesh alone in input 2 each says it has no card (amber).
    The node's state is what the panel reads after the cook: `shot_status` cooks nothing beyond RIG_SHOT."""
    from tools.fx.grooming import controller as ctl

    class _View:
        def __getattr__(self, name):
            return lambda *a, **k: None

    c = ctl.GroomController(ga, _View())
    c.set_node(node)
    one = modelled_ids[:1]
    out = {}
    for tag, src in (("cards", mixed), ("no_cards", rig_only)):
        node.setInput(2, src)
        node.node("GROOM").cook(force=True)
        st = ga.shot_status(node)
        c.select_locks(one)
        p_one = c.properties().get("motion_note")
        c.select_locks(modelled_ids)
        p_all = c.properties().get("motion_note")
        out[tag] = {"codes": sorted({v[0] for v in (st.get("modelled") or {}).values()}),
                    "n": len(st.get("modelled") or {}), "one": p_one, "all": p_all}
    node.setInput(2, mixed)
    return out


def _load(d):
    with open(d + "/run.json", encoding="utf-8") as fh:
        r = json.load(fh)
    r["dir"] = d
    return r


def _lock_points(d):
    lock, counts = np.load(d + "/lock.npy"), np.load(d + "/counts.npy")
    return np.repeat(lock, counts), counts


def _lock_diff(a_dir, b_dir, frame):
    """{lock: largest point move (cm)} between two runs' output 1 at a frame (the same strands: same counts)."""
    la, ca = _lock_points(a_dir)
    lb, cb = _lock_points(b_dir)
    if len(ca) != len(cb) or not (ca == cb).all():
        return None
    d = np.linalg.norm(np.load(f"{a_dir}/P_{frame}.npy").astype(float) - np.load(f"{b_dir}/P_{frame}.npy"), axis=1)
    return {int(k): float(d[la == k].max()) for k in np.unique(la)}


def _zone_mask(d, kinds):
    """Points beyond W5's root zone of their lock's kind (rest arc from the root >= z0 + zb), from the rest groom."""
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
    from tools.fx.grooming import shot
    P0 = np.load(d + "/rest.npy").astype(float)
    lock, counts = np.load(d + "/lock.npy"), np.load(d + "/counts.npy")
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    strand = np.repeat(np.arange(len(counts)), counts)
    seg = np.linalg.norm(np.diff(P0, axis=0), axis=1)
    seg = np.concatenate([[0.0], np.where(strand[1:] == strand[:-1], seg, 0.0)])
    cum = np.cumsum(seg)
    arc = cum - cum[starts][strand]
    total = arc[starts + counts - 1]
    out = np.zeros(len(P0), bool)
    for k in np.unique(lock):
        z0, zb, share = shot.ROOT_ZONES.get(kinds.get(str(int(k)), shot.KIND_BASE), shot.ROOT_ZONES[shot.KIND_BASE])
        at = np.flatnonzero(lock[strand] == k)
        edge = (z0 + zb) * (total[strand[at]] if share else 1.0)
        out[at] = arc[at] >= edge
    return out


def compare(runs_dir, out_json):
    runs = {os.path.basename(d): _load(d) for d in sorted(glob.glob(runs_dir + "/*")) if os.path.isfile(d + "/run.json")}
    rep = {"runs": {t: {"done": r["done"], "mode": r["mode"], "back": r["back"], "suite": r["suite"]}
                    for t, r in runs.items()}, "checks": []}

    def add(name, ok, value, limit, note=""):
        rep["checks"].append({"check": name, "pass": ok, "value": value, "limit": limit, "note": note})

    def spread(tags, frame):
        """{lock: main's own largest run-to-run move} over the pairs of `tags`."""
        out = {}
        for i in range(len(tags)):
            for j in range(i + 1, len(tags)):
                d = _lock_diff(runs[tags[i]]["dir"], runs[tags[j]]["dir"], frame)
                for k, v in (d or {}).items():
                    out[k] = max(out.get(k, 0.0), v)
        return out

    def rest_moved(new, mains):
        """Locks whose REST groom (GROOM_REST, upstream of every shot node) already differs from every main run: the
        cold cook's own variants (main's sh025 gave lock 40 one of two ways, CLAUDE.md W6), not the shot code's."""
        lp, _c = _lock_points(runs[new]["dir"])
        r0 = np.load(runs[new]["dir"] + "/rest.npy").astype(float)
        out = None
        for m in mains:
            d = np.linalg.norm(r0 - np.load(runs[m]["dir"] + "/rest.npy"), axis=1)
            moved = {int(k) for k in np.unique(lp) if d[lp == k].max() > 2e-4}
            out = moved if out is None else out & moved
        return out or set()

    def equal(new, mains, label, locks=None):
        worst, bad = 0.0, []
        at_rest = rest_moved(new, mains)
        if at_rest:
            rep.setdefault("rest_variants", {})[new] = sorted(at_rest)
            locks = (locks if locks is not None else set(range(10 ** 6))) - at_rest
        for f in runs[new]["frames_run"]:
            sp = spread(mains, f)
            best = None
            for m in mains:
                d = _lock_diff(runs[new]["dir"], runs[m]["dir"], f)
                if d is None:
                    add(label, False, "strand counts differ", "equal")
                    return
                best = d if best is None else {k: min(best[k], d[k]) for k in d}
            for k, v in best.items():
                if locks is not None and k not in locks:
                    continue
                over = v - sp.get(k, 0.0)
                worst = max(worst, over)
                if over > 2e-4:
                    bad.append((f, k, round(v, 5), round(sp.get(k, 0.0), 5)))
        add(label, not bad, round(worst, 6), "within main's own run-to-run move (+2e-4 cm)",
            f"{len(bad)} lock-frames over; first {bad[:6]}"
            + (f"; left out, their rest groom already differs from main's (cold-cook variant): {sorted(at_rest)}"
               if at_rest else ""))

    m_rig = [t for t, r in runs.items() if r["mode"] == "mixed" and not r["back"] and "main" in t]
    m_cards = [t for t, r in runs.items() if r["mode"] == "cards" and "main" in t]
    n_rig = [t for t, r in runs.items() if r["mode"] == "mixed" and not r["back"] and "main" not in t]
    n_cards = [t for t, r in runs.items() if r["mode"] == "cards" and "main" not in t]
    n_back = [t for t, r in runs.items() if r["mode"] == "mixed" and r["back"] and "main" not in t]
    for t in n_rig:
        equal(t, m_rig, f"all_rig_mesh_equals_main[{t}]")
    for t in n_cards:
        equal(t, m_cards, f"cards_input_equals_main[{t}]")
    for t in n_back:
        r = runs[t]
        modelled = set(r["modelled"])
        lock_pts, _c = _lock_points(r["dir"])
        lock_s = np.load(r["dir"] + "/lock.npy")
        all_locks = set(int(x) for x in np.unique(lock_s))
        equal(t, m_rig, f"rig_mesh_locks_equal_main[{t}]", all_locks - modelled)
        beyond = _zone_mask(r["dir"], r["kind"])
        over_roots, root_worst, mm_worst, mm_rows, following = 0, 0.0, 0.0, [], []
        for f in r["frames_run"]:
            rd = np.load(f"{r['dir']}/roots_{f}.npy").astype(float)
            for k in all_locks:
                v = float(rd[lock_s == k].max())
                root_worst = max(root_worst, v)
                over_roots += int(v > ROOT_LIMIT_CM)
            d = np.linalg.norm(np.load(f"{r['dir']}/P_{f}.npy").astype(float) - np.load(f"{r['dir']}/ref_{f}.npy"),
                               axis=1)
            for k in sorted(modelled):
                at = (lock_pts == k) & beyond
                p95 = float(np.percentile(d[at], 95)) if at.any() else 0.0
                mm_worst = max(mm_worst, p95)
                mm_rows.append((f, k, round(p95, 4), round(float(d[at].max()) if at.any() else 0.0, 4)))
            following.append(r["frames"][str(f)]["mm_following"])
        add(f"roots_lock_frames_over_0p1cm[{t}]", over_roots == 0, over_roots, 0, f"worst root {root_worst:.4f} cm")
        add(f"modelled_locks_p95_vs_v02b_beyond_zone[{t}]", mm_worst <= MM_P95_CM, round(mm_worst, 5), MM_P95_CM,
            f"worst rows (frame, lock, p95, max): {sorted(mm_rows, key=lambda x: -x[2])[:5]}")
        add(f"modelled_locks_follow[{t}]", all(x == len(modelled) for x in following), following, len(modelled))
    rep["pass"] = all(c["pass"] for c in rep["checks"]) and bool(rep["checks"])
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, default=float)
    for c in rep["checks"]:
        print("PASS" if c["pass"] else "FAIL", c["check"], c["value"], c["note"][:200])
    return rep


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2:])
    elif sys.argv[1] == "compare":
        compare(sys.argv[2].replace("\\", "/"), sys.argv[3])
