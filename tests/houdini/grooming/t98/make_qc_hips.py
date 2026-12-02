"""t98: the two scenes of t97's should-fix 8, saved for grooming-check runs (never over the source scene).
    hython make_qc_hips.py <suite> <scene> <out_dir>
qc_tilted.hiplc: a drawn lock (width 2.0, thickness 0.6, taper 0.3) and tilts hair_bang_11 90 deg mid, hair_back_05
90 deg mid, hair_bang_05 -60 deg at the tip, the drawn lock 45 deg mid (t97's probe_hython p_qc_tilted, the same
stroke). qc_control.hiplc: the same groom with no tilt. Writes hips.json (the drawn lock's name)."""
import json
import math
import os
import sys

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")
os.makedirs(OUT, exist_ok=True)

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as lib  # noqa: E402

ga, node = lib.open_scene(SUITE, SCENE)
lib.fresh(ga, node)
names = {lk.name: lk.id for lk in ga.read_data(node).locks}
sk = node.node("IN_SCALP").geometry()
spot = hou.Vector3(0.02807, 1.51098, 0.00315)
nrm = np.array(sk.nearestPrim(spot)[0].normal())
s = np.array(tuple(spot))
stroke = [list(map(float, s + nrm * 0.03 * f + np.array([0.0, -0.08 * f, 0.0]))) for f in np.linspace(0, 1, 20)]
res = ga.draw_lock(node, stroke, 2.0, 0.6, 0.3)
drawn = res["id"]
node.cook()
hou.hipFile.save(OUT + "/qc_control.hiplc")
for name, k_share, deg in (("hair_bang_11", 0.5, 90.0), ("hair_back_05", 0.5, 90.0), ("hair_bang_05", 1.0, -60.0)):
    lid = names[name]
    K = ga.lock_handles(node, [lid])[lid]["count"]
    ga.set_tilt(node, {lid: {int(round(k_share * (K - 1))): math.radians(deg)}})
K = ga.lock_handles(node, [drawn])[drawn]["count"]
ga.set_tilt(node, {drawn: {K // 2: math.radians(45.0)}})
node.cook()
hou.hipFile.save(OUT + "/qc_tilted.hiplc")
json.dump({"drawn": res["name"], "drawn_id": drawn,
           "tilts": {lk.name: lk.tilt for lk in ga.read_data(node).locks if lk.tilt}},
          open(OUT + "/hips.json", "w"), indent=1)
print("DONE", flush=True)
