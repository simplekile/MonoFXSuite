"""Territory W2 acceptance (docs/plans/grooming_territory.md), one older scene in its own process (accept_v03.py step
`territory`, single-threaded for the byte compares):

    hython accept_territory.py <suite> <scene.hiplc> <out.json>

1. The bake (`grooming_territory.bake`, what the first region edit after opening an older scene runs first): outputs 0
   and 1 byte-equal (P, every attribute, topology) to the scene as saved, owner sets 0 prims different, each lock a
   Territory layer, Spread no limit; `differ` = prims whose owners the full rule would give otherwise (an older split's).
2. Edits after the bake (Width, a handle, Spread 1 cm, Take): each local split equals the full rule (owner lists) on
   every prim the full rule agrees with the baked split, so prims whose owner SET is off the rule after an edit <= the
   bake's `differ` (the owners' order may stay the saved split's where nothing was decided again: `order_off_rule`).
3. A stroke (value 1, 1 cm) on lock c's baked paint layer (no edit before touched c: Spread no limit, Share), 4 cm at
   most from its root where it has no skin: only prims near the stroke change and only by gaining lock c, only a few prims are decided again, and prims off the full rule
   stay at most the bake's `differ` (an older split's prims are not moved to the rule by a stroke far from them).
4. A stroke (value 0, 1 cm) on a new Territory layer of lock c's group, on skin c holds outside its oval: no prim within 3 cm
   of it off the full rule (t154: the group layer was missing from the locks' signatures on a scalp without groups).
5. Undo of the seven edits: outputs and owners back to the baked scene's.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import traceback

import numpy as np

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as alib  # noqa: E402

R: dict = {"suite": SUITE, "scene": SCENE, "steps": []}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


def content_hash(g) -> str:
    """P, every attribute's values and the topology, in bulk (t152's geohash)."""
    h = hashlib.sha1()
    h.update(g.pointFloatAttribValuesAsString("P"))
    for cls, attrs in (("pt", g.pointAttribs()), ("pr", g.primAttribs()), ("vx", g.vertexAttribs()),
                       ("d", g.globalAttribs())):
        for a in sorted(attrs, key=lambda a: a.name()):
            n = a.name()
            h.update(f"{cls}:{n}".encode())
            if cls == "d":
                h.update(repr(g.attribValue(n)).encode())
                continue
            f = {"pt": "point", "pr": "prim", "vx": "vertex"}[cls]
            kind = {hou.attribData.Int: "Int", hou.attribData.Float: "Float", hou.attribData.String: "String"}[a.dataType()]
            if a.isArrayType():
                h.update(repr(getattr(g, f"{f}{kind}ListAttribValues")(n)).encode())
            elif kind == "String":
                h.update(repr(getattr(g, f"{f}StringAttribValues")(n)).encode())
            else:
                h.update(getattr(g, f"{f}{kind}AttribValuesAsString")(n))
    h.update(str(g.intrinsicValue("vertexcount")).encode())
    return h.hexdigest()[:16]


try:
    ga, node = alib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_territory as gt
    from tools.fx.grooming import logic
    nul = node.parent().createNode("null", "accept_territory_out1")
    nul.setInput(0, node, 1)
    U = float(node.evalParm("unit_cm"))

    def owner_lists():
        f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        return [list(o) for o in f.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS)] if f is not None else []

    def full_rule():
        p = gt.parts(node, ga.read_data(node), node.parm(ga.PARM_REGIONS).evalAsGeometry())
        reach = logic.territory_reach(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                      p["spread"], p["adjacency"])
        return logic.territory_owners(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                      reach, p["take"], p["strength"], p["mask"])[0]

    def snap(label):
        node.cook(force=True)
        nul.cook(force=True)
        f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        return {"step": label, "out0": content_hash(node.geometry(0)), "out1": content_hash(nul.geometry()),
                "rule": ga.region_rule(f) if f is not None else None, "owners": owner_lists()}

    def short(s):
        return {k: v for k, v in s.items() if k != "owners"}

    def compare(a, b):
        oa, ob = a["owners"], b["owners"]
        return {"out0_same": a["out0"] == b["out0"], "out1_same": a["out1"] == b["out1"],
                "owner_sets_differ": sum(1 for x, y in zip(oa, ob) if set(x) != set(y)) + abs(len(oa) - len(ob))}

    def setting(lid, key, val):
        d = ga.read_data(node)
        d.lock(lid).overrides[key] = val
        ga.write_data(node, d, "accept " + key)

    def handle(lid, dy):
        pts = [list(map(float, p)) for p in ga.lock_handles(node, [lid])[lid]["points"]]
        pts[len(pts) // 2][1] += dy / U
        ga.set_points(node, {lid: pts})

    data = ga.read_data(node)
    R["schema_bake_flag"] = data.territory_bake
    saved = snap("saved")
    R["steps"].append(short(saved))
    t = time.perf_counter()
    with hou.undos.group("accept bake"):
        ga.update_regions(node, data, set())
    R["bake_call_s"] = round(time.perf_counter() - t, 3)
    R["bake"] = dict(gt.bake.last)
    baked = snap("baked")
    R["steps"].append(short(baked))
    R["baked_vs_saved"] = compare(saved, baked)
    d2 = ga.read_data(node)
    R["after_bake"] = {"flag": d2.territory_bake, "territory_layers": len(d2.territory_layers()),
                       "spread_unlimited": sum(1 for lk in d2.locks if lk.overrides.get("spread_cm") == -1),
                       "locks": len(d2.locks)}
    R["baked_vs_full_rule"] = sum(1 for a, b in zip(baked["owners"], full_rule()) if set(a) != set(b))
    save()
    locks = [lk for lk in d2.locks if not lk.excluded]
    a, b = locks[len(locks) // 3], locks[2 * len(locks) // 3]
    c = next(lk for lk in (locks[len(locks) // 2], *locks) if lk.id not in (a.id, b.id))
    R["lock_a"], R["lock_b"], R["lock_c"] = a.name, b.name, c.name
    for label, fn in (("width a", lambda: setting(a.id, "width_mult", 1.1)),
                      ("handle b", lambda: handle(b.id, 0.4)),
                      ("spread a 1cm", lambda: setting(a.id, "spread_cm", 1.0)),
                      ("take b", lambda: setting(b.id, "territory_take", 1.0))):
        t = time.perf_counter()
        fn()
        s = snap(label)
        s["s"] = round(time.perf_counter() - t, 3)
        s["regions"] = {k: v for k, v in dict(ga.update_regions.last).items() if k in ("mode", "points", "locks", "s")}
        full = full_rule()
        s["off_rule"] = sum(1 for x, y in zip(s["owners"], full) if set(x) != set(y))
        s["order_off_rule"] = sum(1 for x, y in zip(s["owners"], full) if list(x) != list(y))
        R["steps"].append(short(s))
        save()
    from apps.houdini import grooming_masks as gm
    d3 = ga.read_data(node)
    _l, paint = gt.pick_layer(d3, [c.id])
    s0 = snap("before stroke")
    P = np.frombuffer(node.parm(ga.PARM_REGIONS).evalAsGeometry().pointFloatAttribValuesAsString("P"),
                      np.float32).reshape(-1, 3)
    root = np.asarray(gt.parts(node, d3)["roots"][c.id], np.float32)
    free = np.nonzero(np.array([c.id not in o for o in s0["owners"]])
                      & (np.linalg.norm(P - root, axis=1) * U < 4.0))[0]
    centre = P[free[0]] if len(free) else root
    t = time.perf_counter()
    gm.mask_stroke(node, paint.id, [list(map(float, centre))], radius_cm=1.0, value=1.0)
    s = snap("stroke c")
    s["s"] = round(time.perf_counter() - t, 3)
    s["regions"] = {k: v for k, v in dict(ga.update_regions.last).items() if k in ("mode", "points", "locks", "s")}
    ch = [i for i, (x, y) in enumerate(zip(s0["owners"], s["owners"])) if set(x) != set(y)]
    s["changed"] = len(ch)
    s["changed_far_cm"] = round(float((np.linalg.norm(P[ch] - centre, axis=1) * U).max()), 3) if ch else 0.0
    s["only_gain_c"] = all(set(s["owners"][i]) - set(s0["owners"][i]) <= {c.id}
                           and set(s0["owners"][i]) <= set(s["owners"][i]) for i in ch)
    s["off_rule"] = sum(1 for x, y in zip(s["owners"], full_rule()) if set(x) != set(y))
    R["steps"].append(short(s))
    R["stroke"] = short(s)
    save()
    # 5. a stroke (value 0, 1 cm) on a NEW Territory layer of lock c's group, on skin c holds outside its oval (t154 W4:
    # on a scalp without a group attribute the group layer was missing from the locks' signatures, the stroke was taken
    # for one on baked layers only, and prims under it kept c where its mask was 0)
    d4 = ga.read_data(node)
    s0 = snap("before group stroke")
    p4 = gt.parts(node, d4)
    fp = p4["radii"][c.id]
    own_c = np.nonzero(np.array([c.id in o for o in s0["owners"]])
                       & np.array([logic.oval_distance(tuple(x), p4["roots"][c.id], fp) > 1.6 for x in P]))[0]
    gcentre = P[own_c[np.argmin(np.linalg.norm(P[own_c] - root, axis=1))]] if len(own_c) else root
    t = time.perf_counter()
    with hou.undos.group("accept group layer"):
        _gl, gpaint = gm.territory_layer(node, "group", c.group)
    gm.mask_stroke(node, gpaint, [list(map(float, gcentre))], radius_cm=1.0, value=0.0)
    s = snap("group stroke c")
    s["s"] = round(time.perf_counter() - t, 3)
    s["regions"] = {k: v for k, v in dict(ga.update_regions.last).items() if k in ("mode", "points", "locks", "s")}
    full = full_rule()
    off = [i for i, (x, y) in enumerate(zip(s["owners"], full)) if set(x) != set(y)]
    s["off_rule"] = len(off)
    s["off_rule_near_cm3"] = int((np.linalg.norm(P[off] - gcentre, axis=1) * U < 3.0).sum()) if off else 0
    s["changed"] = sum(1 for x, y in zip(s0["owners"], s["owners"]) if set(x) != set(y))
    s["c_lost"] = sum(1 for x, y in zip(s0["owners"], s["owners"]) if c.id in x and c.id not in y)
    R["steps"].append(short(s))
    R["group_stroke"] = short(s)
    save()
    for _ in range(7):
        hou.undos.performUndo()
    back = snap("undo x7")
    R["steps"].append(short(back))
    R["undo_vs_baked"] = compare(baked, back)
    R["errors"] = alib.node_errors(node)[:6]
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "steps"}, indent=1, default=str))
