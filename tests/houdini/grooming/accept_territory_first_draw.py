"""Root areas: the first edit after opening an older scene is a drawn lock (083's GUI check on goat_try, 2026-12-08).

    hython accept_territory_first_draw.py <suite> <scene.hiplc> <out.json>

The bake (`grooming_territory.bake`) runs inside the drawn lock's own write, after the lock was added. It must bake
only the locks the old split holds (every old lock but the excluded ones): the new lock keeps the rule (no frozen
skin, its own Root spread), owns skin and grows hair. Before the fix it got an empty Territory layer and Root spread
no limit, owned no skin and grew 0 strands; with the bake fixed but its inputs record still naming the new lock, the
local update after the bake took it as split already (0 prims, strands only from its oval).
"""
from __future__ import annotations

import json
import sys
import traceback

import numpy as np

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as alib  # noqa: E402

R: dict = {"suite": SUITE, "scene": SCENE, "done": False}


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, default=str)


try:
    ga, node = alib.open_scene(SUITE, SCENE)
    node.cook(force=True)
    before = ga.read_data(node)
    R["bake_before"] = before.territory_bake
    old_ids = sorted(lk.id for lk in before.locks)
    R["old_locks"] = len(old_ids)
    f0 = node.parm(ga.PARM_REGIONS).evalAsGeometry()
    held = sorted({lid for o in f0.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS) for lid in o}) if f0 is not None else []
    R["old_held"] = len(held)
    # an old lock the old split does not hold is an excluded one (it owns nothing, so nothing is baked for it)
    R["unheld_not_excluded"] = [lk.name for lk in before.locks if lk.id not in held and not lk.excluded]
    P = np.array(node.node("IN_SCALP").geometry().pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    centre, unit = P.mean(0), float(node.evalParm("unit_cm"))
    root = P[np.argsort(-P[:, 1])[60]]
    out = (root - centre) / np.linalg.norm(root - centre)
    stroke = [(root + out * (s * 0.4 / unit) + np.array([0.0, -1.0 / unit, 0.0]) * s).tolist()
              for s in np.arange(8) / 7.0 * 6.0]
    r = ga.draw_lock(node, stroke)
    node.cook(force=True)
    d = ga.read_data(node)
    lk = d.lock(r["id"])
    f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
    owners = f.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS) if f is not None else []
    ids = np.array(node.geometry(1).primIntAttribValues("lock_id"))
    baked = sorted(lid for m in d.territory_layers() for lid in m.locks)
    R.update(bake_after=d.territory_bake, new_lock=lk.name, new_overrides=dict(lk.overrides),
             new_owned_prims=sum(1 for o in owners if lk.id in o), new_strands=int((ids == lk.id).sum()),
             baked_locks=baked, baked_are_the_held_locks=baked == held,
             old_spread_unlimited=sum(1 for x in d.locks if x.id in old_ids and x.overrides.get("spread_cm") == -1),
             message=r.get("message"))
    R["done"] = True
except Exception:  # noqa: BLE001 - recorded for the step
    R["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in R.items() if k != "baked_locks"}))
