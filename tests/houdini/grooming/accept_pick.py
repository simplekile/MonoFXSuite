"""A pick draws the same picture as before, for less (159's findings on the pick stall), everything but the viewport's draw:

    hython accept_pick.py <suite> <groom scene> <out_dir> <folder with old_grooming_adapter.py, old_grooming_rig.py>

The scene is read, never saved. One walk of views and edits (every others_mode, X on and off, picks, hide, isolate, undo,
a drag's hide and release) runs twice in this process on the same cached strands: with this suite's `cook_hair_packed`
and with the old one's. Each state must hold the same bytes per lock (the order of the locks' strands may differ).
Times and memory of both go in the record."""
from __future__ import annotations

import ctypes
import hashlib
import importlib
import os
import statistics
import sys
import time

SUITE, SCENE, OUT, OLD = (a.replace("\\", "/") for a in sys.argv[1:5])
sys.path[:0] = [SUITE, SUITE + "/packages/monofx_pipeline_common/src", SUITE + "/tests/houdini/grooming", OLD]

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402

ga, node = lib.open_scene(SUITE, SCENE)
from apps.houdini import grooming_masks as gm, grooming_rig as rig  # noqa: E402

old, old_rig = importlib.import_module("old_grooming_adapter"), importlib.import_module("old_grooming_rig")
os.makedirs(OUT, exist_ok=True)
C = lib.Checks(OUT, meta={"suite": SUITE, "scene": SCENE})
clock = time.perf_counter
node.parm("shot_deform").set(0)
node.parm("shade").set(0)
ga.set_display(node, "hair", "lock")
data = ga.read_data(node)
shown = [lk.id for lk in data.locks if data.shown(lk.id) and not lk.excluded]
A, B, D = shown[3], shown[len(shown) // 2], shown[-4]
ALL, COUNT = ga.STRANDS_ALL, "X on: A denser"


class _Mem(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [(n, ctypes.c_size_t) for n in (
        "peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile")]


def memory() -> float:
    """This process's committed memory, MB."""
    m = _Mem()
    m.cb = ctypes.sizeof(m)
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.K32GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(m), m.cb)
    return round(m.pagefile / 2 ** 20)


def sha(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p)
    return h.hexdigest()[:16]


def numbers(g, cls):
    """{attribute: rows}, the numeric attributes of points or prims (an Alpha, a Cd, a width by its value)."""
    out = {}
    attribs = g.pointAttribs() if cls == "pt" else g.primAttribs()
    for a in attribs:
        if a.dataType() == hou.attribData.Float and not a.isArrayType():
            raw = (g.pointFloatAttribValuesAsString if cls == "pt" else g.primFloatAttribValuesAsString)(a.name())
            out[a.name()] = np.frombuffer(raw, np.float32).reshape(-1, a.size())
    return out


EMBEDDED: dict = {}


def picture() -> dict:
    """{lock: what is drawn of it}: its packed prim's content and its open strands, as bytes."""
    g = node.geometry(0)
    out: dict = {}
    lids = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
    packed = np.zeros(len(lids), bool)
    place = 0
    for p in g.iterPrims():
        if p.type() != hou.primType.PackedGeometry:
            break                                           # the packed prims come first
        packed[p.number()] = True
        e = p.getEmbeddedGeometry()
        n = e.intrinsicValue("pointcount")
        out[int(lids[p.number()])] = [place, n, sha(*(v.tobytes() for v in numbers(e, "pt").values()),
                                                    *(v.tobytes() for v in numbers(e, "prim").values())) if n else ""]
        place += 1
    vprim, vpoint = gm._vertex_tables(g)
    vprim, vpoint = np.asarray(vprim), np.asarray(vpoint)
    vlock = lids[vprim]
    vlock = np.where(packed[vprim], -9, vlock)
    order = np.argsort(vlock, kind="stable")
    cuts = np.flatnonzero(np.diff(vlock[order])) + 1
    pt, prim = numbers(g, "pt"), numbers(g, "prim")
    for part in np.split(order, cuts):
        lid = int(vlock[part[0]]) if len(part) else -9
        if lid == -9:
            continue
        P = pt["P"][vpoint[part]]
        if len(np.unique(vprim[part])) and np.ptp(P, axis=0).max() < 1e-6:
            out.setdefault(lid, []).append("folded")        # a carried lock: nothing to see
            continue
        out.setdefault(lid, []).append(sha(*(k.encode() + v[vpoint[part]].tobytes() for k, v in sorted(pt.items())),
                                           *(k.encode() + v[vprim[part]].tobytes() for k, v in sorted(prim.items()))))
    return out


def schema():
    """What the viewport picks its drawing by: output 0's attributes, its prim types."""
    g = node.geometry(0)
    names = sorted((w, a.name(), a.size()) for w, of in (("pt", g.pointAttribs), ("prim", g.primAttribs),
                                                         ("vtx", g.vertexAttribs)) for a in of())
    return names, sorted({str(p.type()) for p in g.iterPrims()})


def view(locks, strands=None):
    ga.set_focus(node, locks)
    ga.set_strands(node, strands if strands is not None else (locks or ALL))


def move(lid, cm):
    """A handle of the lock moved `cm` up and the hair grown: one undo step (a drag's release)."""
    pts = [list(p) for p in ga.lock_handles(node, [lid])[lid]["points"]]
    pts[-1][1] += cm / float(node.evalParm("unit_cm"))
    ga.set_points(node, {lid: pts})


def hide(lid, on):
    d = ga.read_data(node)
    d.lock(lid).visible = not on
    ga.write_data(node, d, "hide")


def denser(lid, factor):
    """The lock's strand count changes: its part no longer fits the kept merge."""
    d = ga.read_data(node)
    d.lock(lid).overrides["density"] = round(d.resolve(lid)["density"] * factor, 1)
    ga.write_data(node, d, "density")


def carry(ids):
    ga.set_carried(node, ids)


def walk():
    """(name, what it does). Every state is cooked, timed and looked at."""
    for mode in ga.config.OTHERS_MODES:
        yield f"{mode}: nothing picked", lambda m=mode: (ga.set_others_mode(node, m), view(None))
        yield f"{mode}: none -> A", lambda: view([A])
        yield f"{mode}: A -> B", lambda: view([B])
        yield f"{mode}: B -> B and D", lambda: view([B, D])
        yield f"{mode}: X on, B and D", lambda: view([B, D], ALL)
        yield f"{mode}: X on, -> A", lambda: view([A], ALL)
        yield f"{mode}: X on, A -> B", lambda: view([B], ALL)
        yield f"{mode}: X on, -> none", lambda: view(None)
    ga.set_others_mode(node, "As displayed")
    yield "X on: A", lambda: view([A], ALL)
    yield "X on: hide D", lambda: hide(D, True)
    yield "X on: undo the hide", lambda: hou.undos.performUndo()
    yield "X on: isolate A and B", lambda: ga.set_isolate(node, [A, B])
    yield "X on: isolate off", lambda: ga.set_isolate(node, None)
    for k in range(3):
        yield f"X on: drag {k + 1} starts", lambda: carry([A])
        yield f"X on: drag {k + 1} ends", lambda k=k: (move(A, 0.5 + 0.25 * k), carry(None))
    yield "X on: after the edits, A -> B", lambda: view([B], ALL)
    yield "X on: B -> none", lambda: view(None)
    yield "X on: none -> A", lambda: view([A], ALL)
    for k in range(3):
        yield f"X on: undo move {3 - k}", lambda: hou.undos.performUndo()
    yield "X on: redo a move", lambda: hou.undos.performRedo()
    yield "X on: undo it", lambda: hou.undos.performUndo()
    yield "X on: A denser", lambda: denser(A, 1.2)
    yield "X on: A denser again", lambda: denser(A, 1.2)
    yield "X on: undo a density", lambda: hou.undos.performUndo()
    yield "X on: undo both", lambda: hou.undos.performUndo()
    yield "X off: A", lambda: view([A])
    yield "X off: drag starts", lambda: carry([A])
    yield "X off: drag ends", lambda: (move(A, 0.4), carry(None))
    yield "X off: undo the move", lambda: hou.undos.performUndo()
    yield "all again", lambda: view(None)
    # with X off the whole groom's merge is kept: edits of the picked lock, then the pick cleared
    for name, edit in (("moved 0.5 cm", lambda: move(A, 0.5)), ("moved 3 cm", lambda: move(A, 3)),
                       ("denser", lambda: denser(A, 1.2)), ("D hidden", lambda: hide(D, True)),
                       ("A and B denser", lambda: (denser(A, 1.1), denser(B, 1.1)))):
        yield f"X off, {name}: pick", lambda: view([A])
        yield f"X off, {name}: edit", edit
        yield f"X off, {name}: clear", lambda: view(None)
        yield f"X off, {name}: pick again", lambda: view([B])
        yield f"X off, {name}: undone", lambda n=1 + (name == "A and B denser"): [hou.undos.performUndo() for _ in range(n)]
        yield f"X off, {name}: clear after the undo", lambda: view(None)
    yield "X off: isolate A and B", lambda: (view([A]), ga.set_isolate(node, [A, B]))
    yield "X off: isolate off", lambda: ga.set_isolate(node, None)
    yield "X off: clear after the isolate", lambda: view(None)


def run(fn, look=True):
    ga.cook_hair_packed = fn
    cache = ga.hair_cache()
    for layout in (ga._MERGE_LAYOUT, old._MERGE_LAYOUT):
        layout.pop((node.sessionId(), ga.OTHERS_MODE), None)
    cache.drop(node.sessionId(), ga.MERGED_LOCK, ga.OTHERS_MODE)
    view([D])
    node.cook()
    got = {}
    for name, act in walk():
        act()
        t = clock()
        node.cook()
        ms = 1000 * (clock() - t)
        got[name] = {"ms": ms, "mem": memory(), "held": len(cache.values(node.sessionId(), ga.OTHERS_MODE))}
        if look:
            got[name].update(picture=picture(), schema=schema())
    return got


NEW = ga.cook_hair_packed
run(NEW, look=False)                                        # every state's strands grown and kept, for both
seen = {"new": run(NEW), "old": run(old.cook_hair_packed)}
off, order = {}, {}
for name, n in seen["new"].items():
    o = seen["old"][name]
    bad = [lid for lid in set(n["picture"]) | set(o["picture"]) if n["picture"].get(lid) != o["picture"].get(lid)]
    if bad:
        off[name] = {i: (o["picture"].get(i), n["picture"].get(i)) for i in bad[:3]}
    if n["schema"] != o["schema"]:
        order[name] = (o["schema"], n["schema"])
C.add("every state draws the same bytes per lock", not off, {"states": len(seen["new"]), "differ": off}, {})
C.add("output 0 keeps its attributes and prim types", not order, order, {})

times = {"new": [], "old": []}
for _ in range(3):                                          # in turn: the machine's load falls on both
    for which, fn in (("new", NEW), ("old", old.cook_hair_packed)):
        times[which].append(run(fn, look=False))
table, slow = {}, {}
for name in seen["new"]:
    n, o = ([r[name]["ms"] for r in times[w]] for w in ("new", "old"))
    table[name] = {"old ms": round(statistics.median(o), 1), "new ms": round(statistics.median(n), 1)}
    if min(n) > 1.1 * min(o) + 5 and name != COUNT:
        slow[name] = (round(min(o), 1), round(min(n), 1))
C.add("no state cooks slower", not slow, slow, "1.1 x + 5 ms, best of 3", note="old, new")
pair = {w: round(min(r["X on: none -> A"]["ms"] + r[COUNT]["ms"] for r in times[w]), 1) for w in times}
C.add("a pick and its first edit of the strand count cost no more together", pair["new"] <= 1.1 * pair["old"], pair, "1.1 x",
      note="that edit merges the other locks again, which the pick did before")
C.add("cook of each state", None, table, note="medians of 3, for the record")
C.add("memory, MB committed", None, {w: {"most": max(v["mem"] for r in times[w] for v in r.values()),
                                         "at the end": [r["all again"]["mem"] for r in times[w]],
                                         "X on, one picked": [r["X on: A"]["mem"] for r in times[w]],
                                         "nothing picked": [r["Ghost: nothing picked"]["mem"] for r in times[w]],
                                         "X off, picked after a clear": [r["X off, moved 0.5 cm: pick"]["mem"] for r in times[w]],
                                         "X off, one picked": [r["X off: A"]["mem"] for r in times[w]]} for w in times})

side = {"new": [], "old": []}
for _ in range(5):
    for which, fn in (("new", rig.auto_sides), ("old", old_rig.auto_sides)):
        t = clock()
        answer = fn(node)
        side[which].append(1000 * (clock() - t))
        side[which + " answers"] = answer
C.add("the Side row reads the same", side["new answers"] == side["old answers"] and len(side["new answers"]) > 0,
      {"locks": len(side["new answers"]), "new ms": round(statistics.median(side["new"]), 1),
       "old ms": round(statistics.median(side["old"]), 1)})
most = max(v["held"] for r in [seen["new"], *times["new"]] for v in r.values())
C.add("one merge of the groom is held at most", most == 1, most, 1)
ga.cook_hair_packed = NEW
for locks in ([A], None, [A]):
    view(locks)
    node.cook()
sid, kept = node.sessionId(), len(ga.hair_cache().values(node.sessionId(), ga.OTHERS_MODE))
node.destroy()
left = len(ga.hair_cache().values(sid, ga.OTHERS_MODE)) + len([k for k in ga._MERGE_LAYOUT if k == (sid, ga.OTHERS_MODE)])
C.add("it is kept with X off and goes with its node", (kept, left) == (1, 0), {"picked, X off": kept, "node deleted": left})
C.write(done=True)
for i in C.items:
    if i["item"] != "cook of each state":
        print("KNOWN" if i["pass"] is None else "PASS" if i["pass"] else "FAIL", i["item"], str(i["value"])[:1500], flush=True)
for name, r in table.items():
    print(f"{name:44s} {r['old ms']:8.1f} {r['new ms']:8.1f}")
