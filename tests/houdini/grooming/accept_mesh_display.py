"""Mesh display cooks no strand node (t163, the user's test 2026-12-09: "with Mesh display on, it still cooks
something"), one scene in its own process (accept_v03.py step `mesh_display`):

    hython accept_mesh_display.py <suite> <scene.hiplc> <out.json>

The panel's path (GroomController with a no-op view), every lock shown as its mesh: a handle written as the state's
release writes it, Width, density, Exclusive and a lock picked in the panel, each followed by the viewport's cook
(output 0) and the panel's poll. Per edit, the cook count of every node of the hair branch (`STRAND_NODES`, and the
per-lock loop's nodes) must not move; the made mesh (MADE_MESH) must, for the shape edits. Back in Hair display the
hair is drawn again (the switch reads the hair branch once more)."""
from __future__ import annotations

import json
import sys
import time
import traceback

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as alib  # noqa: E402

# the hair branch the viewport read through display_fast before `hair_in_use`; loop_* / foreach_* are the per-lock loop
STRAND_NODES = ("hair_packed", "hair_packed_color", "lock_keys", "PREVIEW", "to_cook", "hair_color")
R: dict = {"suite": SUITE, "scene": SCENE, "edits": {}}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


try:
    ga, node = alib.open_scene(SUITE, SCENE)
    node.cook(force=True)
    from tools.fx.grooming import controller as ctl

    class View:
        def __getattr__(self, name):
            if name in ("window", "is_alive"):
                raise AttributeError(name)
            return lambda *a, **k: None

    c = ctl.GroomController(ga, View(), node)
    c.refresh()
    c.set_display(mode="mesh")
    node.cook()
    c.poll()
    strand = [node.node(n) for n in STRAND_NODES if node.node(n) is not None]
    strand += [n for n in node.children() if n.name().startswith(("loop_", "foreach_"))]
    R["strand_nodes"] = sorted(n.name() for n in strand)
    made = node.node("MADE_MESH")
    d = ga.read_data(node)
    names = {lk.name: lk.id for lk in d.locks}
    lid = names.get("hair_back_08") or names.get("hair_top_35") or d.locks[len(d.locks) // 2].id
    other = next(lk.id for lk in d.locks if lk.id != lid and not lk.drawn)
    U = float(node.evalParm("unit_cm"))

    def handle():
        h = ga.lock_handles(node, [lid])[lid]
        pts = [list(map(float, p)) for p in h["points"]]
        j, ax = len(pts) // 2, h["axes"][1]
        pts[j] = [pts[j][i] + ax[i] * 0.3 / U for i in range(3)]
        c._on_state_write(node, ga.set_points(node, {lid: pts}))
        ga.lock_spines(node, [lid]); ga.lock_shapes(node, [lid]); ga.lock_handles(node, [lid])   # the state's reads

    def setv(key, v):
        def fn():
            c.select_locks([lid])
            c.set_value(key, v)
        return fn

    for name, fn, shape in (("handle", handle, True), ("width", setv("width_mult", 1.2), True),
                            ("density", setv("density", 0.8), False),
                            ("exclusive", setv("territory_take", 1.0), False),
                            ("select_lock", lambda: c.select_locks([other]), False)):
        before = {n.name(): n.cookCount() for n in strand}
        m0 = made.cookCount()
        t = time.perf_counter()
        fn()
        node.cook()
        c.poll()
        R["edits"][name] = {"s": round(time.perf_counter() - t, 3),
                            "strand_cooked": {n.name(): n.cookCount() - before[n.name()] for n in strand
                                              if n.cookCount() != before[n.name()]},
                            "made_mesh_cooked": made.cookCount() - m0, "shape": shape}
        save()
    # back in Hair display the hair is drawn again
    c.set_display(mode="hair")
    node.cook()
    g = node.geometry()
    R["hair_back"] = {"packed": sum(1 for p in g.prims() if p.type() == hou.primType.PackedGeometry),
                      "prims": len(g.prims())}
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "suite"}, indent=1, default=str))
