"""v0.4 acceptance item 15 (plan section 7): a groom with no hair mesh. One hython process a mode, single-threaded
(accept_v04.py runs them and judges with `judge_i15`); the scene given to `build` is any groom scene whose first
MONO Grooming node has a scalp on input 1 and a hair mesh on input 2 (Helen's helen_edited), read through Object
Merges, never changed.

    hython accept_v04_i15.py <suite> <scene> <out.json> build <save.hiplc>   new node, scalp only, Detect, 3 drawn
                                                                               locks, Detect again, save
    hython accept_v04_i15.py <suite> <saved> <out.json> sha                  open it: outputs 1-3 SHA-1, rig, skeleton
    hython accept_v04_i15.py <suite> <saved> <out.json> wire                 open it, wire the hair mesh, Detect"""
import hashlib
import json
import sys
import traceback

suite, scene, out, mode = sys.argv[1:5]
sys.path[:0] = [suite, suite + "/tests/houdini/grooming"]
import hou
import numpy as np
import accept_lib as alib
ga, first = alib.open_scene(suite, scene)
from tools.fx.grooming import config
from apps.houdini import grooming_rig
R = {"mode": mode, "scene": scene}
msgs = []
ga._status = lambda text, error=False: msgs.append(("ERROR " if error else "") + text)


def digest(g):
    h = hashlib.sha1()
    for kind, attrs in (("point", g.pointAttribs()), ("prim", g.primAttribs()), ("vertex", g.vertexAttribs()),
                        ("detail", g.globalAttribs())):
        for a in sorted(attrs, key=lambda a: a.name()):
            name, dt = a.name(), a.dataType()
            h.update(f"{kind}:{name}:{dt}:{a.size()}".encode())
            if kind == "detail":
                h.update(repr(g.attribValue(name)).encode())
                continue
            fn = {"point": "point", "prim": "prim", "vertex": "vertex"}[kind]
            if dt == hou.attribData.Float:
                h.update(getattr(g, f"{fn}FloatAttribValuesAsString")(name))
            elif dt == hou.attribData.Int:
                h.update(getattr(g, f"{fn}IntAttribValuesAsString")(name))
            else:
                h.update("\0".join(map(str, getattr(g, f"{fn}StringAttribValues")(name))).encode())
    h.update(np.asarray([len(p.vertices()) for p in g.prims()], np.int32).tobytes())
    h.update(np.asarray([v.point().number() for p in g.prims() for v in p.vertices()], np.int32).tobytes())
    return h.hexdigest()


def outputs(node):
    res = {}
    for i in range(4):
        g = node.geometry(i)
        res[str(i)] = {"points": len(g.iterPoints()), "prims": len(g.iterPrims()),
                       "sha1": digest(g) if i else None}
    return res


def clean(node):
    return {"errors": alib.node_errors(node), "warnings": alib.node_warnings(node)}


def rig_of(node):
    rec, _summary = grooming_rig.preview(node)
    return {str(lk.lock_id): {"slot": lk.slot, "bones": lk.bones(),
                              "side": lk.side} for lk in rec.locks}


def skeleton(node):
    sk = node.node("rig_skel")
    sk.cook(force=True)
    g = sk.geometry()
    names = sorted(g.pointStringAttribValues("name"))
    return {"points": len(g.iterPoints()), "names_all": names}


def locks(node):
    d = ga.read_data(node)
    return [{"id": lk.id, "name": lk.name, "source": lk.source} for lk in d.locks]


try:
    if mode == "build":
        helen = first
        geo = hou.node("/obj").createNode("geo", "i15")
        om = geo.createNode("object_merge", "scalp")
        om.parm("objpath1").set(helen.inputs()[0].path())
        om.parm("xformtype").set(1)
        node = geo.createNode(config.HDA_TYPE, "mono_grooming")
        node.setInput(0, om)
        node.setDisplayFlag(True)
        R["empty"] = {"outputs": outputs(node), **clean(node)}
        rep = ga.detect(node)
        R["detect_empty"] = {"no_mesh": rep.no_mesh, "counts": rep.counts, "status": list(msgs),
                             "locks": locks(node)}
        msgs.clear()
        P = np.array([p.position() for p in om.geometry().points()])
        unit = float(node.evalParm("unit_cm"))
        top = P[np.argsort(-P[:, 1])[:400]]
        for p in (top[0], top[150], top[399]):
            ga.draw_lock(node, [tuple(p + np.array([0, -s, -s * 0.6]) / unit) for s in (0, 3, 6, 9, 12)])
        R["drawn"] = {"locks": locks(node), "outputs": outputs(node), **clean(node), "rig": rig_of(node),
                      "skeleton": skeleton(node)}
        rep = ga.detect(node)
        R["detect_drawn"] = {"no_mesh": rep.no_mesh, "status": list(msgs), "locks": locks(node),
                             "outputs_same": outputs(node) == R["drawn"]["outputs"]}
        hou.hipFile.save(sys.argv[5])
        R["saved"] = sys.argv[5]
    else:
        node = hou.node("/obj/i15/mono_grooming")
        R["opened"] = {"locks": locks(node), "outputs": outputs(node), **clean(node), "rig": rig_of(node),
                       "skeleton": skeleton(node)}
        if mode == "wire":
            before = R["opened"]
            hm = node.parent().createNode("object_merge", "hair_mesh")
            hm.parm("objpath1").set(first.inputs()[1].path())
            hm.parm("xformtype").set(1)
            node.setInput(1, hm)
            rep = ga.detect(node)
            after_locks = locks(node)
            rig_after = rig_of(node)
            drawn_ids = [lk["id"] for lk in before["locks"]]
            R["wired"] = {"counts": rep.counts, "no_mesh": rep.no_mesh, "status": list(msgs),
                          "locks": len(after_locks), "mesh_locks": sum(lk["source"] != "drawn" for lk in after_locks),
                          "drawn_kept": [lk for lk in after_locks if lk["id"] in drawn_ids] == before["locks"],
                          "drawn_rig_kept": {i: rig_after.get(i) == before["rig"].get(i) for i in before["rig"]},
                          "new_slots": sorted(v["slot"] for k, v in rig_after.items() if k not in before["rig"])[:5],
                          **clean(node)}
            names_after = set(skeleton(node)["names_all"])
            R["wired"]["skeleton_names_kept"] = [n for n in before["skeleton"]["names_all"] if n not in names_after]
except Exception:
    R["raised"] = traceback.format_exc()[-1500:]
json.dump(R, open(out, "w", newline="\n"), indent=1, default=str)
print(json.dumps(R, default=str)[:3000])
