"""t98 (B6', t97 should-fix 8): grooming-check on a groom whose hair is wrong on purpose, to show a real fault still
fails after the check learnt to discount the asked tilt.

    hython qc_fault.py <suite> <hip> <out_dir> --fault cross|narrow --lock <name> [--ref <v006.usd>]

While the groom cooks, the named lock's strands are changed right before they are stored in the cache:
- cross: every third strand is pushed sideways across the lock between 0.45 and 0.55 of it (a 5 cm spike):
  strands crossing the lock, what `lock_turned_worst` exists to catch. Gentler faults tried first (2 cm over the
  middle third, 3 cm over 0.4-0.6, 2 cm over 0.45-0.55) stay under the check's 30 deg on the long back lock (a strand
  has ~32 points: two of them in a tenth): the untilted control read 0.011 / 0.0, so they test nothing;
- narrow: the strands' offsets from their own mean are scaled by 0.6 across (a drawn lock 40 % narrower than set),
  what `drawn_width_off_worst` exists to catch.
Runs the skill's qc_metrics.py unchanged. Writes qc_fault.json beside qc_report.json. Needs Houdini."""
import json
import math
import os
import runpy
import sys

SUITE, HIP, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
FAULT = sys.argv[sys.argv.index("--fault") + 1]
LOCK = sys.argv[sys.argv.index("--lock") + 1]
sys.path.insert(0, SUITE)
os.makedirs(OUT, exist_ok=True)

import hou  # noqa: E402
import numpy as np  # noqa: E402

from apps.houdini import grooming_adapter as ga  # noqa: E402

INFO = {"fault": FAULT, "lock": LOCK, "done": []}
_store = ga.store_lock_hair     # W3: the one store of a lock's strands (loop_store)


def _lock_id(top):
    for lk in ga.read_data(top).locks:
        if lk.name == LOCK:
            return lk.id
    return -2


def faulty(sop, spine, hair):
    if spine.intAttribValue("lock_id") == _lock_id(sop.parent()):
        geo = hou.Geometry()
        geo.merge(hair)
        unit = float(sop.parent().evalParm("unit_cm"))
        P = np.array(geo.pointFloatAttribValues("P")).reshape(-1, 3)
        prims = geo.prims()
        moved = 0
        if FAULT == "cross":
            for j, pr in enumerate(prims):
                if j % 3:
                    continue
                idx = [v.point().number() for v in pr.vertices()]
                n = len(idx)
                Q = P[idx]
                t = Q[-1] - Q[0]
                t /= max(np.linalg.norm(t), 1e-12)
                side = np.cross(t, [0.0, 1.0, 0.0])
                if np.linalg.norm(side) < 1e-6:
                    side = np.cross(t, [1.0, 0.0, 0.0])
                side /= np.linalg.norm(side)
                for i in range(n):
                    v = i / max(n - 1, 1)
                    if 0.45 < v < 0.55:
                        P[idx[i]] += side * (5.0 / unit) * math.sin((v - 0.45) / 0.1 * math.pi)
                moved += 1
        elif FAULT == "narrow":
            c = P.mean(0)
            d = P - c
            ax = np.linalg.eigh(np.cov(d.T))[1]
            along = ax[:, 2]                                  # the lock's longest axis
            d_along = np.outer(d @ along, along)
            P = c + d_along + 0.6 * (d - d_along)
            moved = len(prims)
        geo.setPointFloatAttribValues("P", P.reshape(-1).tolist())
        INFO["done"].append({"strands": len(prims), "changed": moved,
                             "mode": spine.stringAttribValue("cache_mode")})
        json.dump(INFO, open(OUT + "/qc_fault.json", "w"), indent=1, default=str)
        hair = geo
    _store(sop, spine, hair)


ga.store_lock_hair = faulty
qc = SUITE + "/.claude/skills/grooming-check/scripts/qc_metrics.py"
skip = {"--fault", FAULT, "--lock", LOCK}
sys.argv = [qc, SUITE, HIP, OUT] + [a for a in sys.argv[4:] if a not in skip]
try:
    runpy.run_path(qc, run_name="__main__")
except SystemExit:
    pass
finally:
    json.dump(INFO, open(OUT + "/qc_fault.json", "w"), indent=1, default=str)
    os._exit(0)
