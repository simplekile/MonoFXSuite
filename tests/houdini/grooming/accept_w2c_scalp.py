"""v0.3 W2C note 37 (sandbox t121 m37): the swap-scalp workflow on Helen, frame 0. Update regions (records the scalp), a mask painted, one lock
drawn; then the scalp input swapped for (a) a remeshed scalp, (b) the scalp scaled 1.1 and (c) 0.9 about its centre.
Per case: the panel's line, regions and masks carried (against what they were, mapped by the known change), roots to the
new skin (groom output 1, the drawn lock's root), Fit to the new scalp (one undo step) and the same after it, Update
regions after; then (d) an animated scalp of the new count and one of the old count in input 4.
usage: hython accept_w2c_scalp.py <suite> <scene> <out.json>  (scene: a Helen grooming scene; nothing is saved)
Exits 1 when a check fails."""
import sys, json, time
SUITE, SCENE, OUT = sys.argv[1:4]
sys.path.insert(0, SUITE); sys.path.insert(0, SUITE + "/tests/houdini/grooming")
import numpy as np
import hou
import accept_lib as alib
ga, node = alib.open_scene(SUITE, SCENE)
node.parm("shot_deform").set(0)
hou.setFrame(0)
from apps.houdini import grooming_masks as gm, grooming_scalp as gs
unit = float(node.evalParm("unit_cm"))
obj = node.parent()
out_scalp = obj.node("OUT_SCALP")
src_scalp = out_scalp.inputs()[0]
R = {"suite": SUITE, "scene": SCENE, "unit_cm": unit, "cases": []}


def arr(g, name="P", cls="point"):
    if cls == "point":
        return np.frombuffer(g.pointFloatAttribValuesAsString(name), np.float32).reshape(-1, 3).astype(np.float64)
    return None


def to_skin(P, k=20000):
    scalp = node.node("IN_SCALP").geometry()
    idx = np.linspace(0, len(P) - 1, min(k, len(P))).astype(int)
    d = np.array([scalp.nearestPrim(hou.Vector3(*map(float, P[i])))[3] for i in idx]) * unit
    return {"p50": round(float(np.median(d)), 6), "p99": round(float(np.percentile(d, 99)), 6), "max": round(float(d.max()), 6)}


def pattern(P):
    cm = P * unit
    smooth = 0.5 + 0.5 * np.sin(2 * np.pi * cm[:, 0] / 4.0) * np.cos(2 * np.pi * cm[:, 2] / 4.0)
    disc = (np.linalg.norm(cm - C0, axis=1) < 5.0).astype(np.float32)
    return smooth.astype(np.float32), disc


def regions():
    g = node.node("SCALP_REGIONS").geometry()
    own = g.primIntListAttribValues("lock_owners")
    area = np.frombuffer(g.primFloatAttribValuesAsString("area_cm2"), np.float32)
    P = arr(g)
    vp, vpt = gm._vertex_tables(g)
    cnt = np.bincount(vp, minlength=len(own))
    cen = np.stack([np.bincount(vp, weights=P[vpt, k], minlength=len(own)) for k in range(3)], 1) / np.maximum(cnt, 1)[:, None]
    out = {}
    for i, o in enumerate(own):
        for lid in o:
            r = out.setdefault(lid, [0.0, np.zeros(3)]); w = float(area[i]) / len(o); r[0] += w; r[1] = r[1] + cen[i] * w
    tot = sum(a for a, _ in out.values())
    return {lid: (a / tot, c / max(a, 1e-12)) for lid, (a, c) in out.items()}


def cmp_regions(a, b, back):
    """b's centres mapped back to the old scalp by `back`; areas as shares of the scalp."""
    rel = [abs(b.get(l, (0, 0))[0] - a[l][0]) / max(a[l][0], 1e-9) for l in a]
    mv = [float(np.linalg.norm(a[l][1] - back(b[l][1][None])[0]) * unit) for l in a if l in b and b[l][0] > 0]
    return {"share_rel_mean": round(float(np.mean(rel)), 4), "share_rel_p90": round(float(np.percentile(rel, 90)), 4),
            "share_rel_max": round(float(np.max(rel)), 4), "centre_cm_max": round(float(np.max(mv)), 4),
            "locks_lost": [l for l in a if l not in b or b[l][0] == 0]}


def masks_vs(back):
    m = gm.read_masks(node)
    s, d = pattern(back(m.P.astype(np.float64)))
    es = np.abs(m.v[pl] - s); ed = m.v[pd] != d
    return {"moved": m.moved, "by": m.moved_by, "far": round(m.far, 4), "text": m.moved_text(),
            "smooth_err_mean": round(float(es.mean()), 4), "smooth_err_p99": round(float(np.percentile(es, 99)), 4),
            "disc_wrong_share": round(float(ed.mean()), 5)}


def groom_roots():
    t = time.perf_counter()
    g = node.node("GROOM_REST").geometry()
    dt = time.perf_counter() - t
    P = arr(g)
    counts = np.array([p.numVertices() for p in g.prims()])
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    lid = np.array(g.primIntAttribValues("lock_id"))
    return dt, P[starts], lid


def drawn_root():
    g = node.node("SPINES").geometry()
    for p in g.prims():
        if p.attribValue("lock_id") == DRAWN:
            v = p.vertices()[0].point().position()
            return np.array([v[0], v[1], v[2]])
    return None


def undo_labels():
    try:
        return list(hou.undos.undoLabels())
    except Exception:
        return []


# --- the groom as made on the scalp as wired ---------------------------------------------------------------------
node.parm("region_subdiv").set(2)
dens = gm.mask_add(node, name="n37_d"); pl = gm.mask_add(node, name="n37_s", parent=dens); pd = gm.mask_add(node, name="n37_c", parent=dens)
md = gm.read_masks(node); C0 = (md.P * unit).mean(0)
sm, dc = pattern(md.P)
md.v[pl], md.a[pl], md.v[pd], md.a[pd] = sm, np.ones(md.n, np.float32), dc, np.ones(md.n, np.float32)
gm._write(node, "n37 paint", md=md)
# a lock drawn from a scalp point near the top, along its normal then back
sc_geo = node.node("IN_SCALP").geometry()
SP = arr(sc_geo)
top = SP[np.argmax(SP[:, 1])]
pr = sc_geo.nearestPrim(hou.Vector3(*map(float, top)))
root = np.array(top)
nrm = pr[0].normal(); n = np.array([nrm[0], nrm[1], nrm[2]])
side = np.cross(n, [1.0, 0, 0]); side /= np.linalg.norm(side)
step = 1.0 / unit
stroke = [list(root + n * 0.2 * step + side * k * 1.5 * step + n * k * 0.6 * step) for k in range(8)]
got = ga.draw_lock(node, stroke, width_cm=1.0, thick_cm=0.4, taper=0.3)
DRAWN = got["id"]
ga.split_regions(node)
reg0 = regions()
t0, roots0, _ = groom_roots()
R["before"] = {"drawn": got.get("message"), "groom_cook_s": round(t0, 2), "roots_to_skin_cm": to_skin(roots0),
               "drawn_root_to_skin_cm": to_skin(drawn_root()[None])["max"], "regions_locks": len(reg0)}
print(json.dumps(R["before"]), flush=True)
ga_data0 = node.parm("groom_data").unexpandedString()
centre = (SP.min(0) + SP.max(0)) / 2


def case(name, make):
    tail, s = make()
    out_scalp.setInput(0, tail)
    new_P = arr(node.node("IN_SCALP").geometry())
    back = (lambda P: P) if s == 1.0 else (lambda P, s=s: centre + (P - centre) / s)
    row = {"case": name, "scalp_points": [len(SP), len(new_P)]}
    t = time.perf_counter(); row["line"] = ga.scalp_change(node); row["line_s"] = round(time.perf_counter() - t, 2)
    t = time.perf_counter(); node.node("SCALP_REGIONS").geometry(); row["regions_cook_s"] = round(time.perf_counter() - t, 2)
    row["regions_carried"] = cmp_regions(reg0, regions(), back)
    row["masks_carried"] = masks_vs(back)
    tg, roots, _ = groom_roots()
    row["groom_cook_s"] = round(tg, 2)
    row["roots_to_skin_cm"] = to_skin(roots)
    row["drawn_root_to_skin_cm"] = to_skin(drawn_root()[None])["max"]
    # Fit to the new scalp, one undo step
    n_before = len(undo_labels())
    t = time.perf_counter(); fit = ga.fit_to_new_scalp(node); row["fit_s"] = round(time.perf_counter() - t, 2)
    labels = undo_labels()
    row["fit"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in fit.items()}
    row["fit_undo_steps"] = len(labels) - n_before
    row["fit_undo_labels"] = labels[:2]
    row["line_after_fit"] = ga.scalp_change(node)
    row["regions_after_fit"] = cmp_regions(reg0, regions(), back)
    row["masks_after_fit"] = masks_vs(back)
    tg, roots, _ = groom_roots()
    row["roots_to_skin_after_fit_cm"] = to_skin(roots)
    dr = drawn_root()
    row["drawn_root_to_skin_after_fit_cm"] = to_skin(dr[None])["max"]
    lk = next(l for l in ga.read_data(node).locks if l.id == DRAWN)
    row["drawn_curve_root_to_skin_after_fit_cm"] = to_skin(np.array([lk.curve[0]]))["max"]
    t = time.perf_counter(); ga.split_regions(node); row["update_regions_s"] = round(time.perf_counter() - t, 2)
    row["regions_after_update"] = cmp_regions(reg0, regions(), back)
    row["line_after_update"] = ga.scalp_change(node)
    # one undo puts the fit back (data, masks, split), after undoing Update regions
    hou.undos.performUndo(); hou.undos.performUndo()
    row["undo_restores_data"] = node.parm("groom_data").unexpandedString() == data_before_fit
    R["cases"].append(row); print(json.dumps(row), flush=True)


def _remesh():
    rm = obj.node("t121_remesh") or obj.createNode("remesh", "t121_remesh")
    rm.setInput(0, src_scalp)
    diag = float(np.linalg.norm(SP.max(0) - SP.min(0)))
    rm.parm("targetsize").set(diag / 45.0)
    return rm


def _scale(s):
    xf = obj.node("t121_scale") or obj.createNode("xform", "t121_scale")
    xf.setInput(0, src_scalp)
    xf.parm("scale").set(s)
    xf.parmTuple("p").set(tuple(float(v) for v in centre))
    return xf


saved = {
    "data": node.parm("groom_data").unexpandedString(),
    "regions": hou.Geometry(node.parm("regions").evalAsGeometry()),
    "masks": hou.Geometry(node.parm("mask_layers").evalAsGeometry()),
}
for name, mk, s in (("remesh", _remesh, 1.0), ("scale_1.1", lambda: _scale(1.1), 1.1), ("scale_0.9", lambda: _scale(0.9), 0.9)):
    # each case starts from the groom made on the original scalp
    out_scalp.setInput(0, src_scalp)
    with hou.undos.disabler():
        node.parm("groom_data").set(saved["data"]); node.parm("regions").set(saved["regions"]); node.parm("mask_layers").set(saved["masks"])
    data_before_fit = saved["data"]
    try:
        case(name, lambda mk=mk, s=s: (mk(), s))
    except Exception as e:
        import traceback; traceback.print_exc()
        R["cases"].append({"case": name, "error": repr(e)})

# --- (d) animated scalp: the new count (remeshed, moving) and the old count -----------------------------------------
out_scalp.setInput(0, obj.node("t121_remesh"))
with hou.undos.disabler():
    node.parm("groom_data").set(saved["data"]); node.parm("regions").set(saved["regions"]); node.parm("mask_layers").set(saved["masks"])
ga.fit_to_new_scalp(node)
anim = obj.node("t121_anim") or obj.createNode("xform", "t121_anim")
anim.parm("tx").setExpression("$F * 0.1")
res = {}
for label, feed in (("new_count", obj.node("t121_remesh")), ("old_count", src_scalp)):
    anim.setInput(0, feed)
    node.setInput(3, anim)
    hou.setFrame(10)
    a = ga.animated_scalp(node)
    res[label] = {k: a.get(k) for k in ("wired", "ok", "anim_points", "rest_points", "drawn", "message")}
    print(label, json.dumps(res[label]), flush=True)
R["animated_scalp"] = res
hou.setFrame(0)
checks = {}
for c in R["cases"]:
    k = c["case"]
    if "error" in c:
        checks[k + "_ran"] = False
        continue
    checks[k + "_line_says_it"] = bool(c["line"])
    checks[k + "_no_lock_lost_carried"] = not c["regions_carried"]["locks_lost"]
    checks[k + "_roots_on_new_skin"] = c["roots_to_skin_cm"]["max"] < 0.001 and c["drawn_root_to_skin_after_fit_cm"] < 0.001
    checks[k + "_fit_one_undo_step"] = c["fit_undo_steps"] == 1 and c["undo_restores_data"]
    checks[k + "_line_gone_after_fit"] = c["line_after_fit"] == ""
    if k.startswith("scale"):
        checks[k + "_regions_exact"] = c["regions_carried"]["share_rel_max"] < 1e-3
        checks[k + "_masks_exact"] = c["masks_carried"]["by"] == "uv" and c["masks_carried"]["smooth_err_p99"] < 1e-3
        checks[k + "_fit_scale"] = abs(c["fit"]["s"] - float(k.split("_")[1])) < 1e-3
    else:
        checks[k + "_regions_close"] = c["regions_carried"]["share_rel_p90"] < 0.1
        checks[k + "_masks_close"] = c["masks_carried"]["disc_wrong_share"] < 0.01 and c["masks_carried"]["smooth_err_mean"] < 0.05
checks["animated_new_count_follows"] = bool(R["animated_scalp"]["new_count"]["ok"])
checks["animated_old_count_says_so"] = (not R["animated_scalp"]["old_count"]["ok"]) and bool(R["animated_scalp"]["old_count"]["message"])
R["checks"] = checks
json.dump(R, open(OUT, "w"), indent=1, default=str)
for k, v in checks.items():
    print("PASS" if v else "FAIL", k)
print("saved", OUT)
sys.exit(0 if all(checks.values()) else 1)
