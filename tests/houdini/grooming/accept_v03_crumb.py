"""A crumb in the hair mesh is not a lock (t139: the Goat's 0.02 cm piece grew 53,988 strands).

    hython accept_v03_crumb.py <suite> <helen scene> <out json>

Adds a crumb (3 faces, 7 points, 0.02 cm) 1 cm off the face to the scene's hair mesh input and compares each lock's
strand count with the mesh as it was. The control switches the rule off in this process: the crumb is then a lock and
grows hair, which is what a scene detected before the rule holds."""
from __future__ import annotations

import json
import sys

SUITE, SCENE, OUT = (a.replace("\\", "/") for a in sys.argv[1:4])
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402

import accept_lib as lib  # noqa: E402
from tools.fx.grooming import config  # noqa: E402

CRUMB_VEX = """// 3 triangles in a chain, 7 points, 0.02 cm across, 1 cm in front of the skin's frontmost point
vector front = {0, 0, -1e9};
for (int i = 0; i < npoints(1); i++) { vector p = point(1, "P", i); if (p.z > front.z) front = p; }
float s = 0.01 / chf("unit_cm");
vector at = front + set(0, 0, 1.0 / chf("unit_cm"));
int pt[];
for (int i = 0; i < 7; i++) append(pt, addpoint(0, at + set(i / 6.0 * 2 * s, (i % 2) * s, 0)));
for (int f = 0; f < 3; f++) {
    int pr = addprim(0, "poly", pt[2 * f], pt[2 * f + 1], pt[2 * f + 2]);
    setprimattrib(0, "name", pr, "Geo_Crumb");
}"""

ga, node = lib.open_scene(SUITE, SCENE)
unit = float(node.evalParm("unit_cm"))
res: dict = {"done": False}
net = node.parent()
rest = net.createNode("object_merge", "accept_crumb_rest")
rest.parm("objpath1").set(node.node("GROOM_REST").path())


def state() -> dict:
    ids = rest.geometry().primIntAttribValues("lock_id")
    by: dict = {}
    for i in ids:
        by[str(i)] = by.get(str(i), 0) + 1
    data = ga.read_data(node)
    pre = ga.preflight(node)
    return {"by_lock": by, "locks": sorted(lk.id for lk in data.locks), "orphans": len(data.orphans),
            "undetected": pre["undetected"], "all_warnings": pre["warnings"], "warnings": [w for w in pre["warnings"] if "too small" in w],
            "errors": lib.node_errors(node)}


def detect() -> dict:
    node.node("assign_locks").cook(force=True)
    counts = ga.detect(node).counts
    ga.split_regions(node)
    return dict(state(), counts=counts)


res["plain"] = detect()
lengths = ga._prim_values(node.node("SPINES_RAW").geometry(), "length", "f")
res["plain"]["shortest_cm"] = min(lengths) * unit
res["plain"]["pieces"] = len(lengths)

crumb = net.createNode("attribwrangle", "accept_crumb")
crumb.setInput(1, node.inputs()[0])
crumb.parm("class").set(0)
crumb.parm("snippet").set(CRUMB_VEX)
crumb.addSpareParmTuple(hou.FloatParmTemplate("unit_cm", "unit_cm", 1))
crumb.parm("unit_cm").set(unit)
merge = net.createNode("merge", "accept_crumb_merge")
merge.setInput(0, node.inputs()[1])
merge.setInput(1, crumb)
node.setInput(1, merge)

res["crumb_detect"] = detect()

rule = config.CRUMB_CM
config.CRUMB_CM = 0.0
res["rule_off"] = detect()
config.CRUMB_CM = rule

node.node("assign_locks").cook(force=True)
res["old_scene_opened"] = state()
res["old_scene_detected"] = detect()
res["done"] = True
json.dump(res, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
