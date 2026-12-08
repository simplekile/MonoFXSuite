"""Root areas ("Territory" in the code) W2 acceptance (docs/plans/grooming_territory.md), one older scene in its own
process (accept_v03.py step `territory`, single-threaded for the byte compares):

    hython accept_territory.py <suite> <scene.hiplc> <out.json>

1. The bake (`grooming_territory.bake`, what the first region edit after opening an older scene runs first): outputs 0
   and 1 byte-equal (P, every attribute, topology) to the scene as saved, owner sets 0 prims different, each lock its
   hidden frozen skin, Root spread no limit; `differ` = prims whose owners the full rule would give otherwise (an
   older split's).
2. Edits after the bake (Width, a handle, Root spread 1 cm, Exclusive): each local split equals the full rule (owner
   lists) on every prim the full rule agrees with the baked split, so prims whose owner SET is off the rule after an edit <= the
   bake's `differ` (the owners' order may stay the saved split's where nothing was decided again: `order_off_rule`).
3. Lock c's frozen skin (no edit before touched c: Root spread no limit, Exclusive off): a brush on it is refused and
   changes nothing (the user dropped Territory layers, 2026-12-08); a Width edit of c keeps every prim c held (its
   old skin stays, its new root area is added).
4. Root spread 0 on c trims its old skin to its root area: every prim c holds is in its reach (`territory_reach`), it
   holds fewer prims, and prims off the full rule stay at most the bake's `differ`.
5. Undo of the six edits: outputs and owners back to the baked scene's.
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
    frozen = [m for m in d3.masks if m.parent is not None and (d3.mask(m.parent) or m).kind == "territory"
              and c.id in (d3.mask(m.parent).locks or ())]
    s0 = snap("before c")
    P = np.frombuffer(node.parm(ga.PARM_REGIONS).evalAsGeometry().pointFloatAttribValuesAsString("P"),
                      np.float32).reshape(-1, 3)
    root = np.asarray(gt.parts(node, d3)["roots"][c.id], np.float32)
    refused = None
    if frozen:
        try:
            gm.mask_stroke(node, frozen[0].id, [list(map(float, root))], radius_cm=1.0, value=0.0)
            refused = False
        except ValueError as exc:
            refused = str(exc)
    s = snap("brush on c's frozen skin")
    R["frozen_skin"] = {"layers": len(frozen), "refused": refused, "unchanged": compare(s0, s)}
    save()

    def held(own):
        return {i for i, o in enumerate(own) if c.id in o}

    for label, key, val in (("width c", "width_mult", 1.15), ("root spread c 0", "spread_cm", 0.0)):
        before = snap("before " + label)
        t = time.perf_counter()
        setting(c.id, key, val)
        s = snap(label)
        s["s"] = round(time.perf_counter() - t, 3)
        s["regions"] = {k: v for k, v in dict(ga.update_regions.last).items() if k in ("mode", "points", "locks", "s")}
        hb, ha = held(before["owners"]), held(s["owners"])
        s["c_prims"] = [len(hb), len(ha)]
        s["c_lost"] = len(hb - ha)
        s["c_gained"] = len(ha - hb)
        s["off_rule"] = sum(1 for x, y in zip(s["owners"], full_rule()) if set(x) != set(y))
        if key == "spread_cm":
            p = gt.parts(node, ga.read_data(node), node.parm(ga.PARM_REGIONS).evalAsGeometry())
            reach = logic.territory_reach(p["centroids"], p["prim_groups"], p["roots"], p["radii"], p["groups_of"],
                                          p["spread"], p["adjacency"], only=[c.id])[c.id]
            s["c_outside_root_area"] = len(ha - set(int(i) for i in reach))
            R["spread_zero"] = short(s)
        else:
            R["shape_edit"] = short(s)
        R["steps"].append(short(s))
        save()
    for _ in range(6):
        hou.undos.performUndo()
    back = snap("undo x6")
    R["steps"].append(short(back))
    R["undo_vs_baked"] = compare(baked, back)
    R["errors"] = alib.node_errors(node)[:6]
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "steps"}, indent=1, default=str))
