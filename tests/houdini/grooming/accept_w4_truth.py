"""v0.4 W4, acceptance item 6: what Blender must match after importing a rig W4 published, read from the scene that
published it (Houdini's own rig, posed by Houdini's Joint Deform).

hython accept_w4_truth.py <scene .hiplc> <out truth.json>

The scene must be as it was when it published (its RIG_SKEL / rig_weights give the published rig). Truth per joint:
name, parent, P (scene units, Y up); per mesh (the export's names and point order, `grooming_rig.export_meshes`): rest
points, weights {joint: w}, and the points posed with `c_hair_root.x` and one control (the 3rd control of the first live
chain) turned 30 deg about their own X, by Joint Deform. The numpy LBS of the same pose is written beside it as a check of
the pose itself. `tests/blender/accept_hair_rig_export.py` reads it.
"""

from __future__ import annotations

import json
import os
import sys

SUITE = os.environ.get("SUITE") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path[:0] = [SUITE, os.path.join(SUITE, "tests", "houdini", "grooming")]

import hou  # noqa: E402,F401
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402
from apps.houdini import grooming_rig as gr  # noqa: E402

POSE_DEG = 30.0
SCENE, OUT = sys.argv[1], sys.argv[2]


def rot_x(deg):
    a = np.radians(deg)
    M = np.eye(4)
    M[1, 1], M[1, 2], M[2, 1], M[2, 2] = np.cos(a), np.sin(a), -np.sin(a), np.cos(a)
    return M


def main():
    ga, node = alib.open_scene(SUITE, SCENE)
    unit = float(node.evalParm("unit_cm"))
    skel = gr._cooked(node, gr.NODE_RIG_SKEL)
    names = list(skel.pointStringAttribValues("name"))
    P = np.asarray(skel.pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    X = np.asarray(skel.pointFloatAttribValues("transform"), dtype=float).reshape(-1, 3, 3)
    kinds = list(skel.pointStringAttribValues("kind"))
    gone = list(skel.pointIntAttribValues("gone"))
    parent = {}
    for prim in skel.prims():
        a, b = [v.point().number() for v in prim.vertices()]
        parent[names[b]] = names[a]
    rest = {}
    for i, n in enumerate(names):
        M = np.eye(4)
        M[:3, :3], M[3, :3] = X[i], P[i]
        rest[n] = M
    ctrl = [n for n, k, g in zip(names, kinds, gone) if k == "control" and not g][2]
    rot = {"c_hair_root.x": POSE_DEG, ctrl: POSE_DEG}
    posed = {}
    for n in names:                                          # parents first (rig.hierarchy)
        p = parent.get(n)
        local = rest[n] @ np.linalg.inv(rest[p]) if p else rest[n]
        if n in rot:
            local = rot_x(rot[n]) @ local
        posed[n] = local @ posed[p] if p else local
    # the posed skeleton as KineFX joints, then Joint Deform of RIG_SKIN (rest RIG_SKEL)
    net = node.parent()
    om = net.createNode("object_merge", "w4_truth_skel")
    om.parm("objpath1").set(skel_node_path(node))
    pose = net.createNode("python", "w4_truth_pose")
    pose.setInput(0, om)
    pose.parm("python").set(
        "import json\ngeo = hou.pwd().geometry()\nd = json.loads(%r)\n" % json.dumps(
            {n: posed[n].tolist() for n in names}) +
        "for pt, n in zip(geo.points(), geo.pointStringAttribValues('name')):\n"
        "    M = d[n]\n"
        "    pt.setPosition(M[3][:3])\n"
        "    pt.setAttribValue('transform', [M[r][c] for r in range(3) for c in range(3)])\n")
    sk = net.createNode("object_merge", "w4_truth_skin")
    sk.parm("objpath1").set(node.node(gr.NODE_RIG_SKIN).path())
    deform = net.createNode("kinefx::jointdeform", "w4_truth_deform")
    deform.setInput(0, sk)
    deform.setInput(1, om)
    deform.setInput(2, pose)
    posed_pts = np.asarray(deform.geometry().pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    if deform.errors():
        raise RuntimeError(deform.errors())
    # per mesh as the export writes it
    geo = gr._cooked(node, "rig_weights")
    by_name = {}
    for prim, nm in zip(geo.prims(), geo.primStringAttribValues("name")):
        by_name.setdefault(nm, []).append(prim)
    meshes, worst_lbs = {}, 0.0
    paths = list(geo.attribValue("boneCapture_pCaptPath"))
    Pall = np.asarray(geo.pointFloatAttribValues("P"), dtype=float).reshape(-1, 3)
    for nm, prims in by_name.items():
        order = sorted({v.point().number() for prim in prims for v in prim.vertices()})
        weights = []
        for i in order:
            pt = geo.point(i)
            weights.append({paths[j]: float(w) for j, w in zip(pt.intListAttribValue("boneCapture_index"),
                                                                pt.floatListAttribValue("boneCapture_data"))})
        lbs = []
        for i, w in zip(order, weights):
            h = np.append(Pall[i], 1.0)
            lbs.append(sum(wt * (h @ np.linalg.inv(rest[j]) @ posed[j]) for j, wt in w.items())[:3])
        worst_lbs = max(worst_lbs, float(np.abs(np.asarray(lbs) - posed_pts[order]).max()) * unit)
        meshes[nm] = {"rest_points": Pall[order].tolist(), "weights": weights,
                      "posed_points_houdini": posed_pts[order].tolist()}
    truth = {"unit_cm": unit, "pose": rot, "joints": [{"name": n, "parent": parent.get(n), "P": P[i].tolist()}
                                                      for i, n in enumerate(names)],
             "meshes": meshes, "jointdeform_vs_numpy_lbs_cm": worst_lbs, "scene": SCENE}
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(truth, fh)
    print(json.dumps({"joints": len(names), "meshes": len(meshes), "pose": rot,
                      "jointdeform_vs_numpy_lbs_cm": worst_lbs}))


def skel_node_path(node):
    return node.node(gr.NODE_RIG_SKEL).path()


main()
