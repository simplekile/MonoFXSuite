"""v0.3 acceptance (accept_v03.py), done-when items 2 and 7 in hython: effects through the adapter's calls, each one undo
step, undo / redo back to the same data and bytes; save and reopen; solo (a view state) cleared on reopen and never in
the groom or the publish; Detect and Update regions with effects; Publish with the stack baked and recorded, output 2 on
disk. Single-threaded (HOUDINI_MAXTHREADS=1), so output 1's bytes compare run for run.

usage: hython accept_v03_persist.py <suite> <scene.hiplc> <out.json> <work dir>
<scene> is a Helen copy (made fresh here); it is saved as <work dir>/char_Helen/04_grooming/houdini/work/helen_b5.hiplc
(the publish needs a 04_grooming folder) and publishes there. Nothing is written outside <work dir> and <out.json>.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import traceback

SUITE, SCENE, OUT, WORK = (a.replace("\\", "/") for a in sys.argv[1:5])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402

R: dict = {"suite": SUITE, "scene": SCENE, "work": WORK, "threads": os.environ.get("HOUDINI_MAXTHREADS", "all")}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


def log(*a):
    print(*a, flush=True)


ga, node = alib.open_scene(SUITE, SCENE)
from apps.houdini import grooming_effects as gfx  # noqa: E402

alib.fresh(ga, node)
HIP_DIR = f"{WORK}/char_Helen/04_grooming/houdini/work"
os.makedirs(HIP_DIR, exist_ok=True)
HIP = f"{HIP_DIR}/helen_b5.hiplc"
hou.hipFile.save(HIP)
NAMES = {lk.name: lk.id for lk in ga.read_data(node).locks}
L5, L11, L7 = NAMES["hair_back_05"], NAMES["hair_bang_11"], NAMES["hair_base_07"]


def groom_digest() -> dict:
    """Output 1 (GROOM_REST): sha1 of P and its strand topology, and one per lock."""
    g = node.node("GROOM_REST").geometry()
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
    nv = np.array([p.numVertices() for p in g.prims()], np.int32)
    lid = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
    p0 = np.concatenate([[0], np.cumsum(nv)[:-1]]).astype(np.int64)
    per = {}
    for k in np.unique(lid):
        h = hashlib.sha1()
        for i in np.flatnonzero(lid == k):
            h.update(P[p0[i]:p0[i] + nv[i]].tobytes())
        per[int(k)] = h.hexdigest()[:12]
    return {"sha1": hashlib.sha1(P.tobytes() + nv.tobytes()).hexdigest()[:16], "strands": int(len(nv)),
            "points": int(len(P)), "per_lock": per}


def data_text() -> str:
    return ga.read_data(node).to_json()


def labels_after(fn):
    n0 = len(hou.undos.undoLabels())
    out = fn()
    labels = hou.undos.undoLabels()
    return out, len(labels) - n0, (labels[0] if labels else "")


def step(name, fn, want_steps=1):
    """One adapter call: its undo steps, then undo (data and groom as before) and redo (as after)."""
    before_d, before_g = data_text(), groom_digest()
    out, n, label = labels_after(fn)
    after_d, after_g = data_text(), groom_digest()
    row = {"undo_steps": n, "want": want_steps, "label": label, "data_changed": after_d != before_d,
           "groom_changed": after_g["sha1"] != before_g["sha1"],
           "locks_changed": sorted(k for k in after_g["per_lock"] if after_g["per_lock"][k] != before_g["per_lock"].get(k))}
    if n:
        hou.undos.performUndo()
        u_d, u_g = data_text(), groom_digest()
        row["undo_data_back"] = u_d == before_d
        row["undo_groom_back"] = u_g["sha1"] == before_g["sha1"]
        hou.undos.performRedo()
        r_d, r_g = data_text(), groom_digest()
        row["redo_data_again"] = r_d == after_d
        row["redo_groom_again"] = r_g["sha1"] == after_g["sha1"]
    R.setdefault("steps", {})[name] = row
    save()
    log(name, row)
    return out


try:
    R["fresh"] = groom_digest()
    # ---- item 2: every edit through the panel's adapter calls (grooming_effects), each one undo step ----
    kink = step("add_kink", lambda: gfx.effects_add(node, "kink", scope="locks", locks=[L5]))
    curl = step("add_curl", lambda: gfx.effects_add(node, "curl", scope="locks", locks=[L11],
                                                    params={"radius_cm": 0.5, "turns_per_cm": 0.16}))
    bend = step("add_bend", lambda: gfx.effects_add(node, "bend", scope="locks", locks=[L7],
                                                    params={"angle_deg": 30.0, "start": 0.3}))
    step("set_kink_amplitude", lambda: gfx.effects_set(node, kink, params={"amplitude_cm": 0.3}))
    step("rename_kink", lambda: gfx.effects_set(node, kink, name="Kink b5"))
    step("toggle_curl_off", lambda: gfx.effects_set(node, curl, on=False))
    step("toggle_curl_on", lambda: gfx.effects_set(node, curl, on=True))
    tilt_at = [e.kind for e in ga.read_data(node).effects].index("tilt")
    step("move_kink_below_tilt", lambda: gfx.effects_move(node, kink, tilt_at))
    step("add_fill_mask_on_bend", lambda: gfx.effects_mask_add(node, bend, "fill", value=0.5))
    step("remove_bend", lambda: gfx.effects_remove(node, bend))
    # solo: a view state, no undo step, never in groom_data nor in output 1
    step("solo_kink", lambda: gfx.effects_solo(node, [kink]), want_steps=0)
    R["solo_ids_after_solo"] = list(gfx.effects_solo_ids(node))
    stack_d, stack_g = data_text(), groom_digest()
    R["stack"] = {"effects": [(e.id, e.kind, e.on) for e in ga.read_data(node).effects], "groom": stack_g["sha1"]}

    # ---- publish while soloed: the whole stack is written (item 7), v001 ----
    def published(version):
        res = ga.publish(node, version)
        row = {"ok": bool(res.ok), "message": res.message, "usd": res.path}
        if res.ok:
            from pxr import Usd, UsdGeom
            from tools.fx.grooming import logic
            stage = Usd.Stage.Open(res.path)
            pts = [np.asarray(UsdGeom.PointBased(p).GetPointsAttr().Get(), np.float32)
                   for p in stage.Traverse() if p.IsA(UsdGeom.BasisCurves)]
            P = np.concatenate(pts) if pts else np.zeros((0, 3), np.float32)
            g = node.node("GROOM_REST").geometry()
            G = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
            # the same points as output 1, in any order of prims: compare sorted rows
            row["usd_points"] = int(len(P))
            row["groom_points"] = int(len(G))
            row["usd_equals_groom"] = bool(len(P) == len(G) and np.array_equal(
                P[np.lexsort(P.T[::-1])], G[np.lexsort(G.T[::-1])]))
            folder = os.path.dirname(res.path)
            tool = os.path.join(folder, "_grooming")
            row["files"] = sorted(os.listdir(folder)) + sorted("_grooming/" + f for f in os.listdir(tool))
            gd = json.load(open(os.path.join(tool, "grooming_data.json"), encoding="utf-8"))
            pj = json.load(open(os.path.join(tool, "publish.json"), encoding="utf-8"))
            row["grooming_data_effects"] = [(e["id"], e["kind"], e["on"]) for e in gd.get("effects", [])]
            row["grooming_data_equals_scene"] = json.dumps(gd, sort_keys=True) == json.dumps(
                json.loads(ga.read_data(node).to_json()), sort_keys=True)
            row["publish_json_effects"] = pj.get("effects")
            row["publish_json_mesh_usd"] = pj.get("mesh_usd")
            mesh = logic.publish_mesh_path(res.path, ga.read_data(node).asset or "char_Helen")
            row["mesh_on_disk"] = os.path.isfile(mesh)
            if row["mesh_on_disk"]:
                ms = Usd.Stage.Open(mesh)
                row["mesh_prims"] = sum(1 for p in ms.Traverse() if p.IsA(UsdGeom.Mesh))
                row["mesh_points"] = int(sum(len(UsdGeom.Mesh(p).GetPointsAttr().Get() or [])
                                         for p in ms.Traverse() if p.IsA(UsdGeom.Mesh)))
                out2 = node.node("MESH_OUT").geometry() if node.node("MESH_OUT") is not None else None
                row["output2_points"] = int(out2.intrinsicValue("pointcount")) if out2 is not None else None
        return row
    R["publish_soloed"] = published("v001")
    save()
    log("publish_soloed", R["publish_soloed"])
    gfx.effects_solo(node, [])
    R["publish_unsoloed"] = published("v002")
    R["publish_same_points"] = (R["publish_soloed"].get("usd_equals_groom") and
                                R["publish_unsoloed"].get("usd_equals_groom") and
                                R["publish_soloed"].get("usd_points") == R["publish_unsoloed"].get("usd_points"))
    save()

    # ---- save and reopen (soloed when saved: the solo must not come back) ----
    # what was saved is what comes back: read after the publishes, which write the hair rig record into groom_data
    stack_d, stack_g = data_text(), groom_digest()
    gfx.effects_solo(node, [kink])
    hou.hipFile.save(HIP)
    R["saved_solo"] = list(gfx.effects_solo_ids(node))
    ga, node = alib.open_scene(SUITE, HIP)
    from apps.houdini import grooming_effects as gfx  # noqa: E402,F811
    reo_d, reo_g = data_text(), groom_digest()
    R["reopen"] = {"data_equal": reo_d == stack_d, "groom_equal": reo_g["sha1"] == stack_g["sha1"],
                   "solo_after_reopen": list(gfx.effects_solo_ids(node)),
                   "errors": alib.node_errors(node)[:6]}
    save()
    log("reopen", R["reopen"])
    # undo after a reopen: a new edit, then its undo, back to the reopened state
    step("after_reopen_set_curl", lambda: gfx.effects_set(node, curl, params={"radius_cm": 0.6}))

    # ---- Detect and Update regions with effects: the stack stays, and still acts ----
    before = ga.read_data(node)
    eff_before = [(e.id, e.kind, e.on, json.dumps(e.params, sort_keys=True)) for e in before.effects]

    def acts(lock_id, eff_id):
        """Does the effect still change its lock: output 1's lock with the effect against with it off."""
        on = groom_digest()["per_lock"].get(lock_id)
        d = ga.read_data(node)
        d.set_effect(eff_id, on=False)
        with hou.undos.disabler():
            ga.write_data(node, d, "b5 probe off")
        off = groom_digest()["per_lock"].get(lock_id)
        d.set_effect(eff_id, on=True)
        with hou.undos.disabler():
            ga.write_data(node, d, "b5 probe on")
        return on is not None and off is not None and on != off

    t = time.perf_counter()
    rep = ga.detect(node)
    det_s = time.perf_counter() - t
    after = ga.read_data(node)
    R["detect"] = {"s": round(det_s, 2), "message": getattr(rep, "message", str(rep))[:300],
                   "effects_kept": [(e.id, e.kind, e.on, json.dumps(e.params, sort_keys=True))
                                    for e in after.effects] == eff_before,
                   "kink_acts": acts(L5, kink), "curl_acts": acts(L11, curl),
                   "masks_kept": [(m.id, m.kind, m.parent) for m in after.masks] ==
                                 [(m.id, m.kind, m.parent) for m in before.masks],
                   "errors": alib.node_errors(node)[:6]}
    save()
    log("detect", R["detect"])
    t = time.perf_counter()
    ga.split_regions(node)
    reg_s = time.perf_counter() - t
    after = ga.read_data(node)
    R["update_regions"] = {"s": round(reg_s, 2),
                           "effects_kept": [(e.id, e.kind, e.on, json.dumps(e.params, sort_keys=True))
                                            for e in after.effects] == eff_before,
                           "kink_acts": acts(L5, kink), "curl_acts": acts(L11, curl),
                           "regions_stale": bool(after.regions_stale), "errors": alib.node_errors(node)[:6]}
    save()
    log("update_regions", R["update_regions"])
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
    log(R["error"])
save()
