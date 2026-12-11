"""Root areas: the first edit after opening a scene is a drawn lock (083's GUI check on goat_try, 2026-12-08).

    hython accept_root_area_first_draw.py <suite> <scene.hiplc> <out.json>

The new lock is split by the rule (its own Root spread, nothing carried from an older split): it owns skin and grows
hair. Once it got Root spread no limit and an empty layer from the old-scene bake (gone, 2026-12-10), owned no skin
and grew 0 strands.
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
    R["old_locks"] = len(before.locks)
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
    R.update(new_lock=lk.name, new_overrides=dict(lk.overrides),
             new_owned_prims=sum(1 for o in owners if lk.id in o), new_strands=int((ids == lk.id).sum()),
             message=r.get("message"))
    R["done"] = True
except Exception:  # noqa: BLE001 - recorded for the step
    R["error"] = traceback.format_exc()
save()
print(json.dumps(R))
