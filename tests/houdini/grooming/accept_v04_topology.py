"""One process of accept_v04.py's item 4 (the rig mesh's topology stays), in hython:

    hython accept_v04_topology.py <suite> <scene> <out.json>             every edit, save and reopen, add / delete
    hython accept_v04_topology.py <suite> <saved.hiplc> <out.json> --second   only the hash, in a new process

<scene> is a Helen copy. The first run saves the edited scene beside <out.json> (same name, .hiplc) before it adds or
deletes a lock: the second process reads that file. Per step the JSON holds the rig mesh's (output 3) topology hash
(face counts, vertex lists, `groom_id` UVs, lock id per vertex), each lock's UV cell, whether the step changed the
data, and any error. The step list and W8's script (sandbox t214_w8/w8_topology.py) are the plan's section 7 item 4.
Judged by accept_v04.judge_topology."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import traceback

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
SECOND = "--second" in sys.argv[4:]
sys.path.insert(0, SUITE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402
from tools.fx.grooming import config, rig  # noqa: E402

result = {"scene": SCENE, "done": False, "steps": {}, "errors": []}


def write():
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=1, default=str)


def main():
    ga, node = alib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_effects as gfx
    node.parm("shot_deform").set(0)
    unit = float(node.evalParm("unit_cm"))

    def mesh():
        g = node.geometry(3)
        verts = np.fromiter((v.point().number() for p in g.prims() for v in p.vertices()), dtype=np.int64)
        counts = np.asarray([p.numVertices() for p in g.prims()], dtype=np.int64)
        gid = np.asarray(g.vertexFloatAttribValues("groom_id"), dtype=np.float32).reshape(len(verts), -1)
        if g.findPointAttrib("lock_id"):
            lid = np.asarray(g.pointIntAttribValues("lock_id"))[verts]
        else:
            lid = np.repeat(np.asarray(g.primIntAttribValues("lock_id")), counts)
        h = hashlib.sha1()
        for a in (counts, verts, np.round(gid, 6), lid.astype(np.int64)):
            h.update(a.tobytes())
        cells = {str(int(k)): [int(float(gid[lid == k, 0].min()) * 8), int(float(gid[lid == k, 1].min()) * 8)]
                 for k in np.unique(lid)}
        return {"points": int(g.intrinsicValue("pointcount")), "topo": h.hexdigest()[:16], "cells": cells,
                "errors": [e[:200] for e in node.errors()]}

    def step(name, fn=None):
        try:
            before = ga.read_data(node).to_json()
            if fn:
                fn()
            row = mesh()
            row["changed"] = ga.read_data(node).to_json() != before
        except Exception:
            row = {"raised": traceback.format_exc()[-600:]}
        result["steps"][name] = row
        write()
        print(name, row.get("topo"), row.get("raised", ""), flush=True)

    step("open")
    if SECOND:
        result["done"] = True
        return

    data = ga.read_data(node)
    ids = [lk.id for lk in data.locks if not lk.excluded and not lk.drawn]
    a, b, c = ids[0], ids[len(ids) // 2], ids[-1]

    def edit(change, label):
        def run():
            d = ga.read_data(node)
            change(d)
            ga.write_data(node, d, label)
        return run

    def move():
        pts = [list(map(float, p)) for p in ga.lock_handles(node, [a])[a]["points"]]
        pts[len(pts) // 2][0] += 1.0 / unit
        ga.set_points(node, {a: pts})

    step("handle_move", move)
    step("handle_insert", lambda: ga.insert_handle(node, b, share=0.45))
    step("handle_delete", lambda: ga.remove_handles(node, {b: [2]}))
    step("width_depth_twist", edit(lambda d: d.lock(c).overrides.update(width_mult=1.4, depth_mult=0.7, twist_add=0.5),
                                   "v04 width"))
    step("section_edit", edit(lambda d: d.lock(c).overrides.update(
        section={"keys": [{"u": 0.0, "shape": "box"}], "override_mesh": True}), "v04 section"))
    for kind in config.EFFECT_ADDABLE:
        made = []
        step(f"effect_add_{kind}", lambda kind=kind: made.append(gfx.effects_add(node, kind, scope="locks",
                                                                                   locks=[a])))
        step(f"effect_edit_{kind}", lambda: gfx.effects_set(node, made[0], opacity=0.5))
        step(f"effect_remove_{kind}", lambda: gfx.effects_remove(node, made[0]))
    step("influence", edit(lambda d: d.lock(a).overrides.update(root_spread_cm=4.0, overlap_strength=2.0),
                           "v04 influence"))
    step("density_layer", lambda: ga.mask_add(node, "v04", density=300.0))
    # a mask layer is stored beside groom_data: its own test of having happened
    result["steps"]["density_layer"]["changed"] = "raised" not in result["steps"]["density_layer"]
    step("rename", edit(lambda d: setattr(d.lock(a), "name", "v04_renamed"), "v04 rename"))
    step("regroup", edit(lambda d: setattr(d.lock(a), "group", next(g.id for g in d.groups
                                                                    if g.id != d.lock(a).group)), "v04 regroup"))
    step("update_regions", lambda: ga.split_regions(node))
    saved = os.path.splitext(OUT)[0] + ".hiplc"
    hou.hipFile.save(saved)
    result["saved"] = saved
    ga, node = alib.open_scene(SUITE, saved)
    step("save_reopen")

    # ---- add / delete: two drawn locks, the hair rig record frozen, the first deleted, a third drawn ----------------
    stroke = [list(map(float, p)) for p in ga.lock_handles(node, [b])[b]["points"]]
    drawn = []

    def draw(shift):
        def run():
            s = [[p[0] + shift / unit, p[1], p[2]] for p in stroke]
            s[0] = list(stroke[0])
            drawn.append(ga.draw_lock(node, s)["id"])
        return run

    def freeze():
        skel = node.node("RIG_SKEL")
        skel.cook(force=True)
        d = ga.read_data(node)
        d.rig = rig.from_json(skel.geometry().attribValue("rig_record"))
        ga.write_data(node, d, "v04 freeze")

    step("draw_a", draw(1.0))
    step("draw_b", draw(-1.0))
    step("freeze_record", freeze)
    step("drawn_ramps", edit(lambda d: (setattr(d.lock(drawn[1]), "width_ramp", [[0.0, 1.0], [0.5, 1.4], [1.0, 0.6]]),
                                        setattr(d.lock(drawn[1]), "depth_ramp", [[0.0, 1.0], [0.5, 0.7], [1.0, 1.0]])),
                             "v04 ramps"))
    step("delete_a", lambda: ga.delete_drawn_locks(node, [drawn[0]]))
    step("draw_c", draw(1.5))
    result["drawn"] = drawn
    result["done"] = True


try:
    main()
except Exception:                                        # the JSON says why; hython's exit code is not reliable
    result["errors"].append(traceback.format_exc()[-3000:])
    print(traceback.format_exc(), flush=True)
write()
os._exit(0)
