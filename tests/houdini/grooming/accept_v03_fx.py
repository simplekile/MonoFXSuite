"""v0.3 acceptance (accept_v03.py), from B2's sandbox t109_fx.py: the effects stack on a real groom, in hython
(multithreaded unless the caller sets HOUDINI_MAXTHREADS).

usage: hython accept_v03_fx.py <suite> <scene.hiplc> <out.json> <step> [--fresh] [--frame F]
steps:
  recook   effects added / edited / moved / removed / soloed on a few locks: locks grown per step, locks whose output-1
           bytes changed, seconds (limit 0.2 s a lock grown + 0.1 s)
  mask     a Curl with a painted mask (a hard disc on the scalp): the locks under it grow; strands rooted off it do not
           move (leak 0, 0.01 cm)
  cost     cold cooks of output 1 (medians of --rounds), base stack against Curl 0.16 turns/cm r 0.5 cm + Kink on every
           lock (Q16 B: at most 2x the cook, 3x the points); also 0.25 turns/cm, recorded
  section  Section shape on a drawn lock and on mesh locks with Override mesh, full and partial (amount 0.5): hair
           outside the made mesh (points past 0.2 of a strand, 3-ray vote, 0.2 cm margin)
  shot     (a shot scene, --frame F) the t56 measure: every 20th strand point's distance to the animated hair mesh at F
           against the same groom's distance to the rest mesh at rest, p95; the base stack and Curl + Kink on every lock
  fullcook cold cooks of output 1 with the scene's own stack (medians of --rounds): run by the v0.2b suite and this one
  look     writes bgeo of output 1 for flipbooks (base, curl, kink, bend, clump3, section)
"""
from __future__ import annotations

import json
import statistics
import sys
import time
import traceback

SUITE, SCENE, OUT, STEP = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
ARGS = sys.argv[5:]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402

R: dict = {"suite": SUITE, "scene": SCENE, "step": STEP, "args": ARGS}


def opt(name, default=None, cast=str):
    return cast(ARGS[ARGS.index(name) + 1]) if name in ARGS else default


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


def log(*a):
    print(*a, flush=True)


ga, node = alib.open_scene(SUITE, SCENE)
try:
    from apps.houdini import grooming_fx  # noqa: E402
except ImportError:      # the v0.2b suite (regrow only)
    grooming_fx = None
from apps.houdini import grooming_masks as gm  # noqa: E402
from tools.fx.grooming import config  # noqa: E402

if "--fresh" in ARGS:
    alib.fresh(ga, node)
FRAME = opt("--frame", None, float)
NET = node.parent()
SID = node.sessionId()
CACHE = ga.hair_cache()
UNIT = float(node.evalParm("unit_cm"))


def reader(path, name):
    m = NET.createNode("object_merge", name + "_merge")
    m.parm("objpath1").set(path)
    w = NET.createNode("attribwrangle", name + "_topo")
    w.setInput(0, m)
    w.parm("class").set(1)
    w.parm("snippet").set('i@t_p0 = primpoint(0, @primnum, 0); i@t_nv = primvertexcount(0, @primnum);')
    return w


REST = reader(node.node("GROOM_REST").path(), "t_rest")


class Puts:
    def __init__(self):
        self.n = []
        orig = CACHE.put

        def put(node_id, lock_id, mode, key, value, *a, **kw):
            if lock_id >= 0:
                self.n.append(int(lock_id))
            return orig(node_id, lock_id, mode, key, value, *a, **kw)
        CACHE.put = put

    def take(self):
        out, self.n = self.n, []
        return out


PUTS = Puts()


def strands(rd=REST):
    g = rd.geometry()
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    p0 = np.frombuffer(g.primIntAttribValuesAsString("t_p0"), np.int32)
    nv = np.frombuffer(g.primIntAttribValuesAsString("t_nv"), np.int32)
    lid = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
    return P, p0, nv, lid


def per_lock(rd=REST):
    P, p0, nv, lid = strands(rd)
    out = {}
    order = np.argsort(lid, kind="stable")
    for grp in np.split(order, np.flatnonzero(np.diff(lid[order])) + 1):
        if not len(grp):
            continue
        h = __import__("hashlib").sha1()
        for i in grp:
            h.update(P[p0[i]:p0[i] + nv[i]].tobytes())
        out[int(lid[grp[0]])] = h.hexdigest()[:12]
    return out


def cook(rd=REST, cold=False):
    if cold:
        CACHE.drop_node(SID)
    PUTS.take()
    t = time.perf_counter()
    if cold:
        for n in node.allSubChildren():
            if n.type().name() == "python" and n.name().endswith("keys"):
                n.cook(force=True)
    rd.cook(force=True)
    s = time.perf_counter() - t
    errs = alib.node_errors(node)
    if errs:
        raise RuntimeError(errs[:4])
    return round(s, 3), sorted(set(PUTS.take()))


def data():
    return ga.read_data(node)


def write(d, label):
    ga.write_data(node, d, "t109 " + label)


def ids_by_name():
    return {lk.name: lk.id for lk in data().locks}


SEEN: dict = {}     # lock -> every output-1 hash it has had in this run (a lock going back comes from the cache)


def step(label, before, fn):
    """Apply fn (a groom_data edit), cook output 1, record locks grown, changed and the time against the limit; a changed
    lock that did not grow is listed in `changed_to_seen` when its bytes are a state it had before (the cache's)."""
    for k, v in before.items():
        SEEN.setdefault(k, set()).add(v)
    fn()
    # the display (output 0, Hair): what the artist waits for, the stroke target's measure (v0.2, S3)
    PUTS.take()
    t = time.perf_counter()
    node.cook(force=False)
    s_disp = round(time.perf_counter() - t, 3)
    grown_disp = sorted(set(PUTS.take()))
    # output 1: its bytes per lock (it shares the display's cached strands: grows nothing more at full hair)
    s, grown = cook()
    now = per_lock()
    changed = sorted(k for k in now if now[k] != before.get(k))
    row = {"display_s": s_disp, "display_grown": grown_disp, "groom_s": s, "groom_grown": grown, "changed": changed,
           "changed_to_seen": sorted(k for k in changed if now[k] in SEEN.get(k, ())),
           "limit_s": round(0.2 * len(grown_disp) + 0.1, 3), "within": s_disp <= 0.2 * len(grown_disp) + 0.1}
    for k, v in now.items():
        SEEN.setdefault(k, set()).add(v)
    R.setdefault("steps", {})[label] = row
    save()
    log(label, row)
    return now


# ---------------------------------------------------------------------------
def run_recook():
    names = ids_by_name()
    pick = [names[n] for n in ("hair_back_05", "hair_bang_11", "hair_base_07")]
    R["pick"] = pick
    d = data()
    if hasattr(d, "put_effect") and not d.added_effects():     # --fresh, schema 20: what a new groom had before
        for kind in ("clump", "length", "frizz"):
            d.put_effect(kind, ("all",))
        write(d, "the three old base effects")
    cook(cold=True)
    node.cook(force=True)
    base = per_lock()

    def add(kind, **kw):
        def f():
            d = data()
            e = d.add_effect(kind, **kw)
            write(d, "add " + kind)
            R.setdefault("ids", {})[kind + str(len(R.get("ids", {})))] = e.id
        return f

    def setp(eid, **kw):
        def f():
            d = data()
            d.set_effect(eid, **kw)
            write(d, "set")
        return f

    # one effect alone on hair_back_05 (no curl there): kink, then length, each taken off again
    now = step("kink_alone_1lock", base, add("kink", scope="locks", locks=pick[:1]))
    def drop_last():
        d = data()
        d.remove_effect(d.effects[-1].id)
        write(d, "remove")
    now = step("kink_alone_removed", now, drop_last)
    had = {e.id for e in data().effects}       # the scene's own (schema 20: its Clump, Length and Frizz too)
    now = step("length_alone_1lock", now, add("length", scope="locks", locks=pick[:1], params={"value": 0.7}))
    now = step("length_alone_removed", now, drop_last)
    now = step("curl_add_3locks", now, add("curl", scope="locks", locks=pick))
    curl_id = data().effects[-1].id
    now = step("curl_edit_radius", now, setp(curl_id, params={"radius_cm": 0.8}))
    now = step("kink_add_1lock", now, add("kink", scope="locks", locks=pick[:1]))
    kink_id = data().effects[-1].id

    def move_below_tilt():
        d = data()
        at = [e.kind for e in d.effects].index("tilt")
        d.move_effect(kink_id, at)
        write(d, "move")
    now = step("kink_move_below_tilt", now, move_below_tilt)
    now = step("bend_add_1lock", now, add("bend", scope="locks", locks=pick[1:2], params={"angle_deg": 40.0}))
    now = step("clump3_add_1lock", now, add("clump", scope="locks", locks=pick[2:3],
                                            params={"levels": [{"size": 0.012, "tightness": 0.5},
                                                               {"size": 0.006, "tightness": 0.6},
                                                               {"size": 0.003, "tightness": 0.7}], "blend": 0.8}))
    now = step("length_set_1lock", now, add("length", scope="locks", locks=pick[:1],
                                            params={"mode": "multiply", "value": 0.7}))
    now = step("frizz_add_1lock", now, add("frizz", scope="locks", locks=pick[1:2], params={"amplitude": 0.004,
                                                                                         "value": 1.0}))
    now = step("curl_off", now, setp(curl_id, on=False))
    now = step("curl_on", now, setp(curl_id, on=True))
    # solo is a view state: output 1 (the groom) must not change
    grooming_fx.set_solo(node, [kink_id])
    now = step("solo_kink_groom_unchanged", now, lambda: None)
    grooming_fx.set_solo(node, [curl_id])
    now = step("solo_curl", now, lambda: None)
    grooming_fx.set_solo(node, [])
    now = step("solo_off", now, lambda: None)

    def remove_all():
        d = data()
        for e in list(d.effects):
            if e.id not in had:
                d.remove_effect(e.id)
        write(d, "remove")
    now = step("remove_all", now, remove_all)
    R["back_to_base"] = {"changed_vs_base": sorted(k for k in now if now[k] != base.get(k))}
    # a base effect's number: a scope "all" edit recooks every lock
    fz = next(e.id for e in data().effects if e.kind == "frizz" and e.scope == "all")
    now = step("base_frizz_amplitude_all", now, setp(fz, params={"amplitude": 0.005}))
    step("base_frizz_back", now, setp(fz, params={"amplitude": config.LEGACY_EFFECT_PARMS["frizz_amp"]}))
    R["back_to_base_2"] = {"changed_vs_base": sorted(k for k, v in per_lock().items() if v != base.get(k))}
    save()


# ---------------------------------------------------------------------------
def run_mask():
    names = ids_by_name()
    infos = {i.id: i for i in ga.lock_infos(node)}
    centre_lock = names[opt("--centre", "hair_base_07")]
    cook(cold=True)
    node.cook(force=True)
    base = per_lock()
    Pb, p0b, nvb, lidb = strands()
    d = data()
    e = d.add_effect("curl", params={"radius_cm": 0.6, "turns_per_cm": 0.2})
    m = d.add_effect_mask(e.id, kind="paint", name="disc")
    write(d, "curl + mask")
    mid = m.id if hasattr(m, "id") else int(m)
    # a hard disc of radius rad round the lock's root, painted white
    md = gm.read_masks(node)
    md.ensure(mid, 1.0)
    root = np.asarray(infos[centre_lock].root, float)
    rad = 1.5 / UNIT
    inside = np.linalg.norm(md.P - root, axis=1) < rad
    md.a[mid][:] = 0.0
    md.a[mid][inside] = 1.0
    md.v[mid][:] = 1.0
    t = time.perf_counter()
    gm._write(node, "t109 paint", None, md)
    PUTS.take()
    t1 = time.perf_counter()
    node.cook(force=False)
    s_disp = round(time.perf_counter() - t1, 3)
    grown_disp = sorted(set(PUTS.take()))
    s, grown = cook()
    s_total = time.perf_counter() - t
    P, p0, nv, lid = strands()
    # strands whose root lies farther than rad + 0.5 cm from the centre must not move (by strand order in each lock)
    moved_far, moved, far_n = 0, 0, 0
    same_topo = len(p0) == len(p0b)
    for i in range(len(p0)):
        r0 = P[p0[i]]
        dist_cm = float(np.linalg.norm(r0 - root)) * UNIT
        if same_topo and nv[i] == nvb[i]:
            dmax = float(np.abs(P[p0[i]:p0[i] + nv[i]] - Pb[p0b[i]:p0b[i] + nvb[i]]).max()) * UNIT
        else:
            dmax = float("inf")
        mv = dmax > 0.01
        moved += mv
        if dist_cm > 1.5 + 0.5:
            far_n += 1
            moved_far += mv
    # the layer at each strand's root, read as the loop reads it (xyzdist on the scalp + primuv of fx_w_<id>)
    w = NET.createNode("attribwrangle", "t_rootw")
    w.setInput(0, REST)
    rg = NET.createNode("object_merge", "t_regions")
    rg.parm("objpath1").set(node.node("SCALP_REGIONS").path())
    w.setInput(1, rg)
    w.parm("class").set(1)
    w.parm("snippet").set('int sp; vector uv; xyzdist(1, point(0, "P", primpoint(0, @primnum, 0)), sp, uv);\n'
                          'f@t_rw = primuv(1, "fx_w_%d", sp, uv);\n' % e.id)
    w.cook(force=True)
    rw = np.array(w.geometry().primFloatAttribValues("t_rw"))
    leak_by_layer, moved_ids = 0, []
    for i in range(len(p0)):
        if not (same_topo and nv[i] == nvb[i]) or float(np.abs(P[p0[i]:p0[i] + nv[i]] - Pb[p0b[i]:p0b[i] + nvb[i]]).max()) * UNIT > 0.01:
            moved_ids.append(i)
            if rw[i] <= 0.0:
                leak_by_layer += 1
    # the loop's own read: xyzdist + primuv of fx_w_<id> on the lock's REGION prims only (region_cut), in VEX
    regions = node.node("SCALP_REGIONS").geometry()
    owners = regions.primIntListAttribValues("lock_owners")
    rg2 = hou.Geometry(regions)
    for k in sorted(set(int(x) for x in lid)):
        grp = rg2.createPrimGroup("own_%d" % k)
        grp.add([rg2.prim(i) for i, own in enumerate(owners) if k in own])
    sop_rg = NET.createNode("python", "t_owned")
    sop_rg.parm("python").set("import hou; hou.pwd().geometry().merge(hou.session.T109_RG)")
    hou.session.T109_RG = rg2
    wl = NET.createNode("attribwrangle", "t_loopw")
    wl.setInput(0, REST)
    wl.setInput(1, sop_rg)
    wl.parm("class").set(1)
    wl.parm("snippet").set('string g = "own_" + itoa(i@lock_id); int sp; vector uv; '
                           'xyzdist(1, g, point(0, "P", primpoint(0, @primnum, 0)), sp, uv); '
                           'f@t_lw = sp >= 0 ? primuv(1, "fx_w_%d", sp, uv) : -1.0;' % e.id)
    wl.cook(force=True)
    loop_w = np.array(wl.geometry().primFloatAttribValues("t_lw"))
    mv = np.zeros(len(p0), bool)
    mv[moved_ids] = True
    judged = loop_w >= 0
    bad = np.flatnonzero(mv & judged & (loop_w <= 0))
    detail = []
    for i in bad[:20]:
        k = int(lid[i])
        dmax = float(np.abs(P[p0[i]:p0[i] + nv[i]] - Pb[p0b[i]:p0b[i] + nvb[i]]).max()) * UNIT if nv[i] == nvb[i] else -1
        detail.append({"strand": int(i), "lock": k, "loop_w": float(loop_w[i]),
                       "move_cm": round(dmax, 4), "nv": [int(nv[i]), int(nvb[i])], "whole_scalp_w": float(rw[i])})
    R["mask_leak_strands"] = detail
    R["mask_loop_read"] = {"strands_judged": int(judged.sum()),
                           "moved_with_loop_layer_0 (leak)": int((mv & judged & (loop_w <= 0)).sum()),
                           "unmoved_with_loop_layer_over_1e-3": int((~mv & judged & (loop_w > 1e-3)).sum())}
    painted = md.P[md.a[mid] > 0]
    dists = []
    for i in moved_ids:
        if rw[i] <= 0.0:
            dists.append(float(np.min(np.linalg.norm(painted - P[p0[i]], axis=1))) * UNIT)
    small = [float(rw[i]) for i in range(len(p0)) if rw[i] > 0 and i not in set(moved_ids)]
    R["mask_leak_detail"] = {"moved_layer0_root_to_painted_cm_max": max(dists) if dists else None,
                             "moved_layer0_root_to_painted_cm": sorted(round(x, 3) for x in dists)[:40],
                             "unmoved_layer_over_0_values_max": max(small) if small else None}
    unmoved_with_layer = int(sum(1 for i in range(len(p0)) if rw[i] > 0.0) - sum(1 for i in moved_ids if rw[i] > 0.0))
    R["mask_layer_at_root"] = {"moved_with_layer_0": leak_by_layer, "strands_with_layer_over_0": int((rw > 0).sum()),
                               "unmoved_with_layer_over_0": unmoved_with_layer,
                               "note": "the loop reads the layer on the lock's region cut; this reads it on the whole "
                                       "scalp, so a root on a prim shared with another lock may read another value"}
    now = per_lock()
    R["mask"] = {"painted_points": int(inside.sum()), "display_s": s_disp, "display_grown": grown_disp,
                 "display_limit_s": round(0.2 * len(grown_disp) + 0.1, 3), "s_cook": s, "s_with_write": round(s_total, 3),
                 "grown": grown, "changed": sorted(k for k in now if now[k] != base.get(k)),
                 "limit_s": round(0.2 * len(grown) + 0.1, 3), "strands_moved": int(moved),
                 "strands_rooted_off_disc": far_n, "moved_off_disc_leak": int(moved_far), "same_topology": same_topo}
    save()
    log("mask", R["mask"])


# ---------------------------------------------------------------------------
def run_cost():
    rounds = opt("--rounds", 3, int)
    turns = opt("--turns", 0.16, float)
    d0 = data()

    def stacked():
        d = data()
        d.add_effect("curl", params={"radius_cm": 0.5, "turns_per_cm": turns})
        d.add_effect("kink")
        return d
    d1 = stacked()
    times = {"base": [], "curl_kink": []}
    pts = {}
    for _ in range(rounds):
        for label, d in (("base", d0), ("curl_kink", d1)):
            write(d, label)
            s, grown = cook(cold=True)
            times[label].append(s)
            pts[label] = int(REST.geometry().intrinsicValue("pointcount"))
            log(label, s, len(grown), pts[label])
    med = {k: statistics.median(v) for k, v in times.items()}
    R["cost"] = {"turns_per_cm": turns, "times": times, "median": med, "cook_x": round(med["curl_kink"] / med["base"], 3),
                 "points": pts, "points_x": round(pts["curl_kink"] / pts["base"], 3),
                 "limits": {"cook_x": config.CURL_TARGET_COOK_X, "points_x": config.CURL_TARGET_POINTS_X}}
    save()
    log("cost", R["cost"])


# ---------------------------------------------------------------------------
VEX_INSIDE = r'''// hair point inside the closed made mesh of its lock (input 1, MADE_MESH): odd ray crossings in 3 directions
// (majority), else its distance to the mesh; past 0.2 of its strand only
int pr = pointprims(0, @ptnum)[0];
int lid = prim(0, "lock_id", pr);
int nv = primvertexcount(0, pr), iv = vertexprimindex(0, pointvertex(0, @ptnum));
i@t_judged = nv > 1 && float(iv) / (nv - 1) > 0.2;
if (!i@t_judged) return;
string grp = sprintf("@card_lock=%d", lid);
int votes = 0;
vector dirs[] = array({0.577, 0.577, 0.577}, {-0.31, 0.83, -0.46}, {0.71, -0.2, 0.67});
foreach (vector d; dirs) {
    vector hp[]; int hpr[]; vector huv[];
    int nh = intersect_all(1, grp, @P, d * 10.0, hp, hpr, huv, 1e-6, 1e-6);
    if (nh % 2 == 1) votes++;
}
int ip; vector iuv;
float dd = xyzdist(1, grp, @P, ip, iuv);
i@t_out = votes < 2 && dd > chf("margin");
'''


def outside(lock_ids):
    """Share of judged hair points of each lock outside its made mesh."""
    m = NET.createNode("object_merge", "t_made")
    m.parm("objpath1").set(node.node("MADE_MESH").path())
    blast = NET.createNode("blast", "t_pick")
    blast.setInput(0, REST)
    blast.parm("group").set("@lock_id=" + " @lock_id=".join(str(i) for i in lock_ids))
    blast.parm("grouptype").set(4)
    blast.parm("negate").set(1)
    w = NET.createNode("attribwrangle", "t_inside")
    w.setInput(0, blast)
    w.setInput(1, m)
    w.parm("snippet").set(VEX_INSIDE)
    tg = w.parmTemplateGroup()
    tg.append(hou.FloatParmTemplate("margin", "margin", 1, default_value=(0.2 / UNIT,)))
    w.setParmTemplateGroup(tg)
    w.cook(force=True)
    g = w.geometry()
    out = np.array(g.pointIntAttribValues("t_out"))
    judged = np.array(g.pointIntAttribValues("t_judged"))
    pl = np.array([g.prim(0) and 0] * 0)
    lid = np.array(g.primIntAttribValues("lock_id"))
    nvs = np.array([p.numVertices() for p in g.prims()])
    lid_pt = np.repeat(lid, nvs)
    res = {}
    for k in lock_ids:
        sel = (lid_pt == k) & (judged == 1)
        res[k] = round(float(out[sel].mean()) if sel.any() else -1.0, 5)
    for n in (m, blast, w):
        n.destroy()
    _ = pl
    return res


def run_section():
    names = ids_by_name()
    d = data()
    drawn = [lk.id for lk in d.locks if lk.drawn]
    mesh = [names[n] for n in ("hair_back_05", "hair_bang_11") if n in names]
    R["drawn"], R["mesh"] = drawn, mesh
    # t119: the scene's stored split predates note 49 (10,010 of 24,320 points differ from this build's), so the first
    # write split it all again and every lock changed: today's section and the way back are on this build's own split
    ga.split_regions(node)
    cook(cold=True)
    base = per_lock()
    R["today_outside"] = outside(drawn + mesh)
    log("today", R["today_outside"])
    shapes = {"star": {"u": 0.0, "shape": "star", "points": 5, "inner": 0.45},
              "ellipse": {"u": 0.0, "shape": "ellipse"},
              "box": {"u": 0.0, "shape": "box", "roundness": 0.2},
              "diamond": {"u": 0.0, "shape": "diamond"}}
    cases = [(k, {"keys": [v], "override_mesh": True}, 1.0) for k, v in shapes.items()]
    cases.append(("keys_ellipse_to_flat_box", {"keys": [{"u": 0.0, "shape": "ellipse"},
                                                       {"u": 1.0, "shape": "box", "roundness": 0.2, "aspect": 0.3}],
                                              "override_mesh": True}, 1.0))
    cases.append(("star_amount_half", {"keys": [shapes["star"]], "override_mesh": True}, 0.5))
    for label, spec, amount in cases:
        d = data()
        for lid in drawn + mesh:
            d.lock(lid).overrides["section"] = spec
        d.set_effect(d.base_effect("section").id, amount=amount)
        write(d, label)
        s, grown = cook()
        now = per_lock()
        changed = sorted(k for k in now if now[k] != base.get(k))
        made = node.node("MADE_MESH").geometry()
        rings = {}
        for k in drawn + mesh:
            nprim = sum(1 for p in made.prims() if p.attribValue("card_lock") == k)
            rings[k] = nprim
        row = {"s": s, "grown": grown, "changed": changed, "outside": outside(drawn + mesh), "made_prims": rings}
        R.setdefault("section", {})[label] = row
        save()
        log(label, row)
    # back to auto: the groom is the base's
    d = data()
    for lid in drawn + mesh:
        d.lock(lid).overrides.pop("section", None)
    d.set_effect(d.base_effect("section").id, amount=1.0)
    write(d, "auto")
    cook()
    R["section_back"] = sorted(k for k, v in per_lock().items() if v != base.get(k))
    save()


# ---------------------------------------------------------------------------
VEX_DIST = r'''// every 20th point: its distance to the mesh (input 1)
if (@ptnum % 20 != 0) { removepoint(0, @ptnum); return; }
int ip; vector iuv;
f@t_d = xyzdist(1, @P, ip, iuv);
'''


VEX_DIST_LOCK = r'''// every 20th point: its distance to the mesh (input 1), with its lock
if (@ptnum % 20 != 0) { removepoint(0, @ptnum); return; }
int ip; vector iuv;
f@t_d = xyzdist(1, @P, ip, iuv);
i@t_lock = prim(0, "lock_id", pointprims(0, @ptnum)[0]);
'''


def dist_by_lock(src_path, mesh_path):
    a = NET.createNode("object_merge", "t_da")
    a.parm("objpath1").set(src_path)
    b = NET.createNode("object_merge", "t_db")
    b.parm("objpath1").set(mesh_path)
    w = NET.createNode("attribwrangle", "t_dist")
    w.setInput(0, a)
    w.setInput(1, b)
    w.parm("snippet").set(VEX_DIST_LOCK)
    w.cook(force=True)
    g = w.geometry()
    d = np.array(g.pointFloatAttribValues("t_d")) * UNIT
    lk = np.array(g.pointIntAttribValues("t_lock"))
    for n in (a, b, w):
        n.destroy()
    return d, lk


def dist_p95(src_path, mesh_path):
    a = NET.createNode("object_merge", "t_da")
    a.parm("objpath1").set(src_path)
    b = NET.createNode("object_merge", "t_db")
    b.parm("objpath1").set(mesh_path)
    w = NET.createNode("attribwrangle", "t_dist")
    w.setInput(0, a)
    w.setInput(1, b)
    w.parm("snippet").set(VEX_DIST)
    w.cook(force=True)
    d = np.array(w.geometry().pointFloatAttribValues("t_d")) * UNIT
    for n in (a, b, w):
        n.destroy()
    return round(float(np.percentile(d, 95)), 4), int(len(d))


def run_shot():
    f = FRAME if FRAME is not None else 30.0
    out, per = {}, {}
    names = {lk.id: lk.name for lk in data().locks}
    cases = {"base": [], "curl_kink": [("curl", {"radius_cm": 0.5, "turns_per_cm": 0.16}), ("kink", {})],
             "curl": [("curl", {"radius_cm": 0.5, "turns_per_cm": 0.16})], "kink": [("kink", {})]}
    d0 = data()
    for label, effs in cases.items():
        d = data()
        for kind, params in effs:
            d.add_effect(kind, params=params)
        write(d, label)
        hou.setFrame(0)
        dr, lr = dist_by_lock(node.node("GROOM_REST").path(), node.node("IN_HAIR").path())
        hou.setFrame(f)
        t = time.perf_counter()
        node.node("GROOM").cook(force=True)
        s = time.perf_counter() - t
        dfm, lf = dist_by_lock(node.node("GROOM").path(), node.node("ANIM_HAIR").path())
        rest, frame = float(np.percentile(dr, 95)), float(np.percentile(dfm, 95))
        out[label] = {"rest_p95_cm": round(rest, 4), "frame_p95_cm": round(frame, 4), "points": int(len(dfm)),
                      "groom_s": round(s, 3), "diff_cm": round(frame - rest, 4), "within_0.1": abs(frame - rest) <= 0.1}
        per[label] = {int(k): (float(np.percentile(dr[lr == k], 95)), float(np.percentile(dfm[lf == k], 95)))
                      for k in np.unique(lr) if (lf == k).any()}
        log(label, out[label])
        write(d0, "base")
    # the locks whose p95 moves most under the curl, beside the same lock without it
    rows = []
    for k, (r, fr) in per["curl_kink"].items():
        br, bf = per["base"].get(k, (0, 0))
        rows.append((round(fr - r, 4), names.get(k, str(k)), round(r, 3), round(fr, 3), round(bf - br, 4)))
    rows.sort(reverse=True)
    R["shot"] = {"frame": f, **out, "locks_by_curl_kink_diff (diff, lock, rest, frame, base diff)": rows[:15]}
    save()


# ---------------------------------------------------------------------------
def run_look():
    folder = opt("--dir")
    names = ids_by_name()
    cases = {"base": None,
             "curl": ("curl", {"params": {"radius_cm": 0.5, "turns_per_cm": 0.16}}),
             "curl_dense": ("curl", {"params": {"radius_cm": 0.4, "turns_per_cm": 0.5}}),
             "kink": ("kink", {}),
             "bend": ("bend", {"params": {"angle_deg": 45.0}}),
             "clump3": ("clump", {"params": {"levels": [{"size": 0.012, "tightness": 0.5},
                                                        {"size": 0.006, "tightness": 0.6},
                                                        {"size": 0.003, "tightness": 0.7}], "blend": 0.8}})}
    d0 = data()
    for label, eff in cases.items():
        d = data()
        if eff:
            d.add_effect(eff[0], **eff[1])
        write(d, label)
        s, grown = cook()
        REST.geometry().saveToFile(f"{folder}/{label}.bgeo.sc")
        R.setdefault("look", {})[label] = {"s": s, "points": REST.geometry().intrinsicValue("pointcount")}
        log(label, R["look"][label])
        write(d0, "base")
    _ = names
    save()


def run_regrow():
    """A plain setting edit of one lock (its own frizz override, 3 values), display cook: what regrowing that lock
    costs in this build, to set the effect edits' times beside (run on the v0.2b suite too)."""
    names = ids_by_name()
    cook(cold=True)
    node.cook(force=True)
    for name in ("hair_back_05", "hair_bang_11", "hair_base_07"):
        lid = names[name]
        for v in (0.11, 0.12, 0.13):
            d = data()
            mine = [e for e in d.effects if e.kind == "frizz" and e.locks == [lid]]
            if not hasattr(d, "put_effect"):          # a suite from before schema 20
                d.lock(lid).overrides["frizz"] = v
            elif mine:
                d.set_effect(mine[0].id, params={"value": v})
            else:
                d.put_effect("frizz", ("locks", (lid,)), params={"value": v})
            write(d, "frizz")
            PUTS.take()
            t = time.perf_counter()
            node.cook(force=False)
            s = round(time.perf_counter() - t, 3)
            R.setdefault("regrow", {}).setdefault(name, []).append((s, sorted(set(PUTS.take()))))
        log(name, R["regrow"][name])
    save()


def run_fullcook():
    """Cold cooks of output 1, the scene's stack as it is (a migrated scene: the base stack), --rounds of them."""
    times = []
    for _ in range(opt("--rounds", 5, int)):
        s, _grown = cook(cold=True)
        times.append(s)
    R["fullcook"] = {"times": times, "median": statistics.median(times),
                     "points": int(REST.geometry().intrinsicValue("pointcount")),
                     "strands": int(REST.geometry().intrinsicValue("primitivecount"))}
    save()
    log("fullcook", R["fullcook"])


def run_mask_detail():
    """After run_mask: for strands that moved while the whole-scalp lookup reads layer 0 at their root, the distance
    from the root to the nearest painted scalp point (cm)."""


try:
    {"regrow": run_regrow, "recook": run_recook, "mask": run_mask, "cost": run_cost, "section": run_section, "shot": run_shot,
     "look": run_look, "fullcook": run_fullcook}[STEP]()
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
    log(R["error"])
save()
