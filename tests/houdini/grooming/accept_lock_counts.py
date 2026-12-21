"""The strand count the panel shows (`lock_infos`) against the strands that grow, per lock, on a scene as it is saved:

    hython accept_lock_counts.py <suite> <scene.hiplc> <out.json>

Output 1's strands per lock (`GROOM_REST`) against `LockInfo.strands`, within max(5 %, 2 strands). A lock held to its root
oval (Spread 0) grows on the oval, not on the prims it owns: counted by its prims it was off by up to a third and more. A
lock at a whorl grows extra strands the count leaves out (as before): listed, not judged. Nothing is saved."""
from __future__ import annotations

import json
import sys
import time

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)

import hou  # noqa: E402
import numpy as np  # noqa: E402

hou.hipFile.load(SCENE, suppress_save_prompt=True, ignore_load_warnings=True)
hou.hda.installFile(SUITE + "/otls/mono_grooming.hdalc", force_use_assets=True)
from apps.houdini import grooming_adapter as ga  # noqa: E402

node = next(n for n in hou.node("/").allSubChildren(True, False) if n.type().name() == "mono::grooming::0.1")
geo = node.node(ga.NODE_GROOM_REST).geometry()
ids, counts = np.unique(np.asarray(geo.primIntAttribValues("lock_id")), return_counts=True)
grown = dict(zip(ids.tolist(), counts.tolist()))
t = time.perf_counter()
infos = ga.lock_infos(node)
first_s = time.perf_counter() - t
t = time.perf_counter()
ga.lock_infos(node)
again_s = time.perf_counter() - t
tags = node.node("whorl_tag").geometry()
whorl = {p.attribValue("lock_id") for p in tags.iterPrims() if p.attribValue("whorl")}
oval = ({p.attribValue("lock_id") for p in tags.iterPrims() if p.attribValue("oval_only")}
        if tags.findPrimAttrib("oval_only") else set())
data = ga.read_data(node)
rows = []
for i in infos:
    n = grown.get(i.id, 0)
    judged = i.id not in whorl and not data.lock(i.id).excluded
    rows.append({"lock": i.name, "grown": n, "said": i.strands, "oval": i.id in oval, "judged": judged,
                 "ok": abs(i.strands - n) <= max(0.05 * n, 2)})
bad = [r for r in rows if r["judged"] and not r["ok"]]
out = {"scene": SCENE, "locks": len(rows), "oval_locks": len(oval), "whorl_locks": len(whorl), "bad": bad,
       "grown": sum(grown.values()), "said": sum(i.strands for i in infos),
       "lock_infos_s": [round(first_s, 3), round(again_s, 3)], "rows": rows, "done": True}
json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1)
print({k: v for k, v in out.items() if k not in ("rows", "bad")})
print("not within the limit:", len(bad), [(r["lock"], r["grown"], r["said"], r["oval"]) for r in bad][:20])
