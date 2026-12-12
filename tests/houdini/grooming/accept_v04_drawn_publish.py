"""v0.4 acceptance item 15, the publish part (W4): a groom of drawn locks only, from a new node, publishes the groom
and the hair rig (rig USD, FBX, rig_map.json) the same way as a groom of a hair mesh. accept_v04.py step i15 runs it.

    hython accept_v04_drawn_publish.py <helen scene> <project folder (new)> <out.json> [--unwired]

A new MONO Grooming node beside Helen's, the same scalp and (unless --unwired) the same hair mesh wired, never
Detected, so it holds no mesh lock; four locks drawn along four of Helen's guides (Draw lock); Helen's own node is
deleted. Then Publish v001, read back: the files, the rig USD (joint names, end joints, meshes, skinned rest), the
FBX's joints, rig_map.json's chains and point-order table. The scene is saved as `<project>/.../work/
char_Helen_grooming_v001.hiplc` as it published (accept_w4_truth.py reads it). --unwired: input 1 never wired (needs
W1's `hair_wired`; until it is in, the run says what failed).
"""
import json
import os
import sys
import time

SUITE = os.environ.get("SUITE") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path[:0] = [SUITE, os.path.join(SUITE, "tests", "houdini", "grooming")]

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402
from tools.fx.grooming import rig, rig_usd  # noqa: E402

SCENE, PROJ, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
UNWIRED = "--unwired" in sys.argv
R = {"scene": SCENE, "unwired": UNWIRED, "steps": []}


def step(name, fn):
    try:
        out = fn()
        R["steps"].append({"step": name, "ok": True})
        return out
    except Exception as exc:  # noqa: BLE001 - the run reports what failed and where
        R["steps"].append({"step": name, "ok": False, "error": f"{type(exc).__name__}: {exc}"[:600]})
        raise


def done():
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(R, fh, indent=1, default=str)
    print(json.dumps(R, indent=1, default=str)[:4000])


try:
    ga, old = alib.open_scene(SUITE, SCENE)
    work = f"{PROJ}/01_assets/_characters/char_Helen/04_grooming/work"
    os.makedirs(work, exist_ok=True)
    data = ga.read_data(old)
    picks = [lk for lk in data.locks if not lk.drawn][::15][:4]
    strokes = {lk.name: ga.lock_handles(old, [lk.id])[lk.id]["spine"] for lk in picks}
    scalp, hair = old.inputs()[0], old.inputs()[1]
    unit = old.evalParm("unit_cm")

    def make():
        node = old.parent().createNode(old.type().name(), "mono_grooming_drawn")
        node.setInput(0, scalp)
        if not UNWIRED:
            node.setInput(1, hair)
        node.parm("unit_cm").set(unit)
        old.destroy()
        node.setDisplayFlag(True)
        node.setRenderFlag(True)
        d = ga.read_data(node)
        d.asset = "char_Helen"
        ga.write_data(node, d, "asset")
        return node
    node = step("new node", make)
    R["errors_new"], R["warnings_new"] = alib.node_errors(node), alib.node_warnings(node)
    R["mesh_locks_before"] = len(ga.read_data(node).locks)
    drawn = []
    for name, stroke in strokes.items():
        res = step(f"draw {name}", lambda s=stroke, n=name: ga.draw_lock(node, np.asarray(s).tolist(),
                                                                          name=n.replace("hair_", "drawn_")))
        drawn.append({k: res[k] for k in ("id", "name", "message")})
    R["drawn"] = drawn
    d = ga.read_data(node)
    R["locks"] = [(lk.id, lk.name, lk.drawn) for lk in d.locks]
    hou.hipFile.save(f"{work}/char_Helen_grooming_v001.hiplc")
    t = time.perf_counter()
    res = step("publish", lambda: ga.publish(node, "v001"))
    R["publish"] = {"ok": res.ok, "message": res.message, "s": round(time.perf_counter() - t, 2)}
    hou.hipFile.save(f"{work}/char_Helen_grooming_v001.hiplc")       # as it published (the record in the copy)
    pub = f"{PROJ}/01_assets/_characters/char_Helen/04_grooming/publish/v001"
    R["files"] = sorted(os.path.relpath(os.path.join(r, f), pub).replace("\\", "/")
                        for r, _d, fs in os.walk(pub) for f in fs) if os.path.isdir(pub) else []
    if res.ok:
        text = open(f"{pub}/_grooming/rig_map.json", encoding="utf-8").read()
        rec = rig.from_json(text)
        table = rig.point_table_of(text) or {}
        bones = rig.hierarchy(rec)
        from pxr import Usd, UsdGeom, UsdSkel
        st = Usd.Stage.Open(f"{pub}/char_Helen_grooming_rig.usd")
        sk = UsdSkel.Skeleton.Get(st, rig_usd.SKELETON)
        names = list(sk.GetPrim().GetAttribute("jointNames").Get())
        meshes = [p for p in st.Traverse() if p.IsA(UsdGeom.Mesh)]
        groom = Usd.Stage.Open(f"{pub}/char_Helen_grooming_publish.usd")
        R["rig"] = {"chains": [(e.lock_id, e.name, e.side, e.joints, e.slot) for e in rec.locks],
                    "chains_of_drawn": sorted(e.lock_id for e in rec.locks) == sorted(x["id"] for x in drawn),
                    "usd_joint_names_equal": names == [b.name for b in bones], "usd_joints": len(names),
                    "end_joints": sum(n.split(".")[0].endswith("_end") for n in names),
                    "usd_meshes": sorted(p.GetName() for p in meshes), "table_meshes": sorted(table),
                    "scene_copy_equals": ga.read_data(node).rig == rec,
                    "groom_curves": sum(1 for p in groom.Traverse() if p.GetTypeName() == "BasisCurves")}
        R["outputs"] = {i: node.geometry(i).intrinsicValue("pointcount") for i in range(4)}
        R["rig_mesh_tubes"] = len(set(node.geometry(3).pointIntAttribValues("lock_id")))
    R["errors"], R["warnings"] = alib.node_errors(node), alib.node_warnings(node)
finally:
    done()
