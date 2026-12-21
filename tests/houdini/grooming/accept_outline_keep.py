"""MONO Grooming v0.3 W4 item 1: made_outline_keep (the out-of-focus outlines kept by what the made mesh reads).

usage: hython accept_outline_keep.py <suite> <scene> <out_dir>
Helen fresh, display hair, one lock in focus. A frizz edit must not cook MADE_MESH and must leave the outlines as a
fresh cook of made_outline_pack makes them; a width edit must cook it and change the outlines (equal to a fresh
pack); its undo must give the earlier outlines back without a cook; with nothing in focus the keep is not read.
"""
from __future__ import annotations

import hashlib
import sys

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402

LOCK = "hair_back_05"

ga, node = lib.open_scene(SUITE, SCENE)
lib.fresh(ga, node)
ga.set_display(node, "hair", "lock")
hou.setFrame(0)
C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE, "library": node.type().definition().libraryFilePath()})
NAMES = {lk.name: lk.id for lk in ga.read_data(node).locks}
KEEP, PACK, MESH = node.node("made_outline_keep"), node.node("made_outline_pack"), node.node("made_mesh")


def outlines(geo) -> dict:
    """{lock name: sha1 of its outline's points and colour}."""
    out = {}
    names = geo.primStringAttribValues("name") if geo.findPrimAttrib("name") is not None else []
    for pr, nm in zip(geo.prims(), names):
        g = pr.getEmbeddedGeometry()
        P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), dtype=np.float32)
        cd = g.primFloatAttribValuesAsString("Cd") if g.findPrimAttrib("Cd") is not None else b""
        out[nm] = hashlib.sha1(P.tobytes() + cd).hexdigest()
    return out


def fresh_pack() -> dict:
    PACK.cook(force=True)
    return outlines(PACK.geometry())


def edit(key, value, label):
    d = ga.read_data(node)
    if key == "frizz":         # an effect since schema 20
        d.put_effect("frizz", ("locks", (NAMES[LOCK],)), params={"value": value})
    else:
        d.lock(NAMES[LOCK]).overrides[key] = value
    ga.write_data(node, d, label)


def cooked_mesh(action) -> bool:
    """Whether MADE_MESH cooked while the display cooked after `action` (perfMon)."""
    action()
    prof = hou.perfMon.startProfile("outline_keep")
    node.cook(force=False)
    prof.stop()
    path = OUT + "/prof.csv"
    prof.exportAsCSV(path)
    with open(path, encoding="utf-8") as fh:
        return any(ln.split(",")[0].strip() == MESH.path() and ln.split(",")[3].strip() not in ("", "0")
                   for ln in fh)


ga.set_focus(node, [NAMES[LOCK]])
node.cook(force=False)
before = outlines(KEEP.geometry())
C.add("k0_focus_reads_the_keep", bool(before) and before == fresh_pack(), {"outlines": len(before)}, None,
      "one lock in focus: made_outline_keep gives every lock's outline, as a fresh cook of made_outline_pack")

mesh_cooked = cooked_mesh(lambda: edit("frizz", 0.17, "outline keep frizz"))
after_frizz = outlines(KEEP.geometry())
C.add("k1_frizz_keeps_the_outline", not mesh_cooked and after_frizz == before == fresh_pack(),
      {"made_mesh_cooked": mesh_cooked, "same": after_frizz == before}, None,
      "a frizz edit: MADE_MESH not cooked, the outlines unchanged and equal to a fresh pack")

mesh_cooked = cooked_mesh(lambda: edit("width_mult", 1.4, "outline keep width"))
after_width = outlines(KEEP.geometry())
changed = sorted(n for n in after_width if after_width.get(n) != before.get(n))
C.add("k2_width_updates_the_outline", mesh_cooked and changed == [LOCK] and after_width == fresh_pack(),
      {"made_mesh_cooked": mesh_cooked, "changed": changed}, None,
      "a width edit of the lock: MADE_MESH cooked, its outline (and only its) changed, equal to a fresh pack")

label = ga.undo(node)
mesh_cooked = cooked_mesh(lambda: None)
after_undo = outlines(KEEP.geometry())
C.add("k3_undo_takes_the_kept_outline", not mesh_cooked and after_undo == before == fresh_pack(),
      {"undo": label, "made_mesh_cooked": mesh_cooked}, None,
      "Ctrl + Z of the width edit: the kept outline back without a MADE_MESH cook, equal to a fresh pack")

ga.set_focus(node, None)
KEEP_COOKS = KEEP.cookCount()
edit("width_mult", 1.2, "outline keep width, no focus")
node.cook(force=False)
C.add("k4_no_focus_no_keep", KEEP.cookCount() == KEEP_COOKS, {"keep_cooks": KEEP.cookCount() - KEEP_COOKS}, None,
      "nothing in focus: the switch reads no_outline, made_outline_keep is not cooked")

C.write(done=True)
print("passed", all(i["pass"] is not False for i in C.items))
