"""Root areas: handles and the local split against the full one (t160, 077's speed round items 2 and 4), one scene in
its own process (accept_v03.py step `territory`):

    hython accept_territory_handles.py <suite> <scene.hiplc> <out.json>

The scene's older split is baked (as the first edit after opening does), then split in full by the rule, so the split
the edits start from is the rule's own. On a lock that keeps its old skin (Root spread no limit, a frozen skin):
1. A middle or tip handle moved 0.3 cm: the lock's Root area key (root, oval, group, Spread, Take, Strength, mask) is
   what it was, no prim is decided again (`update_regions.last` points 0) and every point array of the split is as
   before. `_root_frame` took the root frame from the whole cooked spine, so such a handle turned the root oval ~0.1 deg
   and split the lock again (Goat's lock 63).
2. The root handle moved 0.3 cm, Exclusive on, Root spread 1 cm: the local split (`logic.territory_update` with the
   lock's inputs before, only where it grew before or grows now) gives every point array of the split exactly as a full
   split of the same edit (owners, their order, weights, divisors, reach, distances), and decides far fewer prims.
"""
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

R: dict = {"suite": SUITE, "scene": SCENE, "cases": {}}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


try:
    ga, node = alib.open_scene(SUITE, SCENE)
    from apps.houdini import grooming_territory as gt
    from tools.fx.grooming import model
    U = float(node.evalParm("unit_cm"))

    def arrays() -> dict:
        f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        out = {}
        for a in f.pointAttribs():
            n = a.name()
            kind = {hou.attribData.Int: "Int", hou.attribData.Float: "Float",
                    hou.attribData.String: "String"}[a.dataType()]
            if a.isArrayType():
                out[n] = getattr(f, f"point{kind}ListAttribValues")(n)
            elif kind == "String":
                out[n] = f.pointStringAttribValues(n)
            else:
                out[n] = getattr(f, f"point{kind}AttribValuesAsString")(n)
        return out

    def differ(a: dict, b: dict) -> dict:
        names = sorted(set(a) | set(b))
        out = {}
        for n in names:
            x, y = a.get(n), b.get(n)
            if x == y:
                continue
            if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)) and len(x) == len(y):
                out[n] = sum(1 for p, q in zip(x, y) if p != q)
            else:
                out[n] = "whole"
        return out

    def key(lid):
        node.cook()
        p = gt.parts(node, ga.read_data(node))
        return p["keys"].get(lid)

    def full():
        with hou.undos.group("accept full split"):
            ga.update_regions(node, ga.read_data(node), model.ALL_LOCKS, full=True)

    with hou.undos.group("accept bake"):
        ga.update_regions(node, ga.read_data(node), set())
    R["bake"] = dict(gt.bake.last)
    full()
    d = ga.read_data(node)
    baked = [lk for lk in d.locks if not lk.excluded and lk.overrides.get("spread_cm") == -1 and not lk.drawn]
    names = {lk.name: lk for lk in baked}
    lock = names.get("hair_back_08") or names.get("hair_top_35") or baked[len(baked) // 2]
    lid = lock.id
    R["lock"] = lock.name
    R["baked_locks"] = len(baked)
    R["prims"] = len(arrays().get(ga.ATTR_LOCK_OWNERS, []))
    save()

    def move(j, cm):
        h = ga.lock_handles(node, [lid])[lid]
        pts = [list(map(float, p)) for p in h["points"]]
        ax = h["axes"][1]
        j = j if j >= 0 else len(pts) + j
        pts[j] = [pts[j][i] + ax[i] * cm / U for i in range(3)]
        ga.set_points(node, {lid: pts})

    def setting(k, v):
        dd = ga.read_data(node)
        dd.lock(lid).overrides[k] = v
        ga.write_data(node, dd, "accept " + k)

    n_handles = len(ga.lock_handles(node, [lid])[lid]["points"])
    # 1. non-root handles: nothing about the split changes
    for name, j in (("mid", n_handles // 2), ("tip", -1)):
        k0, a0 = key(lid), arrays()
        ga.update_regions.last = {}
        move(j, 0.3)
        node.cook()
        last = dict(ga.update_regions.last or {})
        R["cases"][name] = {"key_same": key(lid) == k0, "arrays_differ": differ(a0, arrays()),
                            "regions": {k: last.get(k) for k in ("mode", "points", "locks", "s")}}
        hou.undos.performUndo()
        save()
    # 2. the root handle, Exclusive, Root spread: local == full, every array
    for name, fn in (("root", lambda: move(0, 0.3)), ("exclusive", lambda: setting("territory_take", 1.0)),
                     ("spread_1cm", lambda: setting("spread_cm", 1.0))):
        ga.update_regions.last = {}
        t = time.perf_counter()
        fn()
        s = time.perf_counter() - t
        last = dict(ga.update_regions.last or {})
        local = arrays()
        full()
        R["cases"][name] = {"local_vs_full": differ(local, arrays()), "edit_s": round(s, 3),
                            "regions": {k: last.get(k) for k in ("mode", "points", "locks", "s")}}
        hou.undos.performUndo()
        hou.undos.performUndo()
        save()
    R["done"] = True
except Exception:
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "suite"}, indent=1, default=str))
