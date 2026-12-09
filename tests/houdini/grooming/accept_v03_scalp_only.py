"""The hair mesh input is optional (t151, the user's report on the Goat: "it still needs input 1").

    hython accept_v03_scalp_only.py <suite> <scene> <out json>

A NEW node next to the scene's, wired to the scalp alone: it cooks without an error, Detect locks is refused and
writes nothing, two locks are drawn (each grows hair; the first one makes the first split, as Detect would), a Width edit regrows its lock, Update regions runs and Publish
writes the groom (the scene saved first into <out dir>/scalp_only/<asset>/04_grooming/houdini/work, a sandbox copy).
Then the scene's own node with its hair mesh unwired: no error, Detect refused, its data unchanged; wired again, its
groom is the one it had (output 1's hash)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as lib  # noqa: E402
from tools.fx.grooming import config  # noqa: E402

ga, old = lib.open_scene(SUITE, SCENE)
res: dict = {"done": False, "scene": SCENE, "steps": {}}


def save() -> None:
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, default=str)


def by_lock(node) -> dict:
    out: dict = {}
    g = node.node("GROOM").geometry()
    if g.findPrimAttrib("lock_id") is None:     # no lock grows hair yet: an empty groom
        return out
    for i in g.primIntAttribValues("lock_id"):
        out[str(i)] = out.get(str(i), 0) + 1
    return out


def groom_hash(node) -> str:
    g = node.node("GROOM").geometry()
    ids = g.primIntAttribValuesAsString("lock_id") if g.findPrimAttrib("lock_id") is not None else b""
    return hashlib.sha1(g.pointFloatAttribValuesAsString("P") + ids).hexdigest()[:16]


def step(name, node, fn):
    rec: dict = {}
    t = time.perf_counter()
    try:
        rec["result"] = fn()
    except Exception as exc:  # noqa: BLE001 - recorded, the step judges it
        rec["raised"] = f"{type(exc).__name__}: {exc}"
    try:
        node.cook(force=True)
        rec["by_lock"] = by_lock(node)
        rec["mesh_out_prims"] = len(node.node("MESH_OUT").geometry().iterPrims())
    except hou.Error as exc:
        rec["cook_error"] = str(exc)[:400]
    rec["errors"] = lib.node_errors(node)
    rec["secs"] = round(time.perf_counter() - t, 2)
    res["steps"][name] = rec
    save()
    return rec


asset = ga.asset_from_scene(hou.hipFile.basename()) or "char_Test"
work = f"{os.path.dirname(OUT)}/scalp_only/{asset}/04_grooming/houdini/work"
os.makedirs(work, exist_ok=True)
hou.hipFile.save(f"{work}/{asset}_grooming_v001.hiplc")

node = old.parent().createNode(config.HDA_TYPE, "accept_scalp_only")
node.setInput(0, old.inputs()[0])
res["hair_wired"] = ga.hair_wired(node)
step("cook", node, lambda: None)
data_before = ga.data_text(node)
step("detect", node, lambda: repr(ga.detect(node)))
res["detect_wrote_nothing"] = ga.data_text(node) == data_before

import numpy as np  # noqa: E402

P = np.array(node.node("IN_SCALP").geometry().pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
centre = P.mean(0)
unit = float(node.evalParm("unit_cm"))
drawn: list = []


def draw(rank):
    def f():
        root = P[np.argsort(-P[:, 1])[rank]]
        out = (root - centre) / np.linalg.norm(root - centre)
        stroke = [(root + out * (k * 0.3 / unit) + np.array([0.0, -1.5 / unit, 0.0]) * k).tolist() for k in range(8)]
        r = ga.draw_lock(node, stroke)
        drawn.append(r["id"])
        return r
    return f


step("draw_1", node, draw(0))
frozen = node.parm(ga.PARM_REGIONS).evalAsGeometry()
res["first_draw"] = {"regions_points": len(frozen.iterPoints()) if frozen is not None else 0,
                     "message": drawn and res["steps"]["draw_1"]["result"]["message"],
                     "stale": ga.read_data(node).regions_stale}
step("draw_2", node, draw(120))
before_width = res["steps"]["draw_2"].get("by_lock", {})
hash_before = groom_hash(node)


def width():
    d = ga.read_data(node)
    d.lock(drawn[0]).overrides["width_mult"] = 1.3
    ga.write_data(node, d, "accept width")


step("width", node, width)
res["width_changed_hair"] = groom_hash(node) != hash_before
step("update_regions", node, lambda: ga.split_regions(node))
pub = step("publish", node, lambda: ga.publish(node))
r = pub.get("result")
res["publish"] = {"ok": getattr(r, "ok", False), "path": getattr(r, "path", ""), "message": getattr(r, "message", ""),
                  "exists": bool(getattr(r, "path", "")) and os.path.isfile(r.path),
                  "mesh_exists": bool(getattr(r, "path", "")) and os.path.isfile(
                      ga.logic.publish_mesh_path(r.path, asset))}

# the scene's own groom, its hair mesh unwired then wired again
hair_in = old.inputs()[1]
old.cook(force=True)
wired_hash = groom_hash(old)
data_before = ga.data_text(old)
old.setInput(1, None)
step("own_unwired", old, lambda: None)
step("own_detect", old, lambda: repr(ga.detect(old)))
res["own_data_unchanged"] = ga.data_text(old) == data_before
old.setInput(1, hair_in)
step("own_rewired", old, lambda: None)
res["own_groom_back"] = groom_hash(old) == wired_hash
res["done"] = True
save()
print("done")
