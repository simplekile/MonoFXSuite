"""Root areas: the first edit after opening a scene is a drawn lock (083's GUI check on goat_try, 2026-12-08).

    hython accept_root_area_first_draw.py <suite> <scene.hiplc> <out.json>

The new lock has its own Root spread (nothing carried from an older split), owns skin and grows hair. On a split made
by an older rule (helen_edited) it becomes a co-owner of its footprint and every other lock keeps its skin and strands
(W8 F5: the message said "skin from ..." and the lock had none). Once it got Root spread no limit and an empty layer from the old-scene bake (gone, 2026-12-10), owned no skin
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

    def skin_and_strands(skip=None):
        f = node.parm(ga.PARM_REGIONS).evalAsGeometry()
        faces: dict = {}
        for own in f.pointIntListAttribValues(ga.ATTR_LOCK_OWNERS):
            for lid in own:
                faces[lid] = faces.get(lid, 0) + 1
        strands = np.unique(np.array(node.geometry(1).primIntAttribValues("lock_id")), return_counts=True)
        return ({k: v for k, v in faces.items() if k != skip},
                {int(k): int(v) for k, v in zip(*strands) if k != skip})

    R["older_rule"] = ga.root_area_rule(node.parm(ga.PARM_REGIONS).evalAsGeometry()) < ga.config.ROOT_AREA_RULE
    faces0, strands0 = skin_and_strands()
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
    faces1, strands1 = skin_and_strands(skip=lk.id)
    R["others_skin_same"], R["others_strands_same"] = faces1 == faces0, strands1 == strands0
    R["done"] = True
except Exception:  # noqa: BLE001 - recorded for the step
    R["error"] = traceback.format_exc()
save()
print(json.dumps(R))
