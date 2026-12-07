"""v0.4 acceptance item 1 (accept_v04.py), one scene in its own process, run by the v0.3 build and by this one,
single-threaded. Reads what was stored on open, cooks output 1 cold, digests it (accept_v03_eq.py's digest) and
output 2 (every attribute and the topology), publishes into a sandbox copy and digests both USDs in full.

usage: hython accept_v04_eq.py <suite> <scene.hiplc> <out.json> [--fresh] [--frame F] [--publish <dir>]
                               [--save-locks id,id]
--publish     save the scene as <dir>/char_Helen/04_grooming/houdini/work/<scene name> (a copy, inside the sandbox)
              and publish v001 there
--save-locks  those locks' points of output 1 (P<id>) and of the groom USD (Q<id>) to <out>.npz (definition 3)
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import traceback

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
ARGS = sys.argv[4:]
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
sys.path.insert(0, SUITE)
sys.path.insert(1, HERE)                      # this script's helpers, whichever build is under test

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402
import accept_v04 as runner  # noqa: E402

RESULT: dict = {"suite": SUITE, "scene": SCENE, "args": ARGS}
SAVED: dict = {}


def opt(name, default=None, cast=str):
    return cast(ARGS[ARGS.index(name) + 1]) if name in ARGS else default


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(RESULT, fh, indent=1, default=str)


def reader(net, path, name):
    m = net.createNode("object_merge", name + "_merge")
    m.parm("objpath1").set(path)
    w = net.createNode("attribwrangle", name + "_topo")
    w.setInput(0, m)
    w.parm("class").set(1)
    w.parm("snippet").set('i@t_p0 = primpoint(0, @primnum, 0); i@t_nv = primvertexcount(0, @primnum);')
    return w


def _values(geo, kind, attrib):
    """One attribute's values as bytes, read in bulk where Houdini can."""
    name, dt = attrib.name(), attrib.dataType()
    if kind == "detail":
        return repr(geo.attribValue(name)).encode()
    prefix = {"point": "point", "prim": "prim", "vertex": "vertex"}[kind]
    if attrib.isArrayType():
        items = {"point": geo.points, "prim": geo.prims}.get(kind)
        items = items() if items else [v for p in geo.prims() for v in p.vertices()]
        return repr([x.attribValue(name) for x in items]).encode()
    if dt == hou.attribData.Float:
        return getattr(geo, prefix + "FloatAttribValuesAsString")(name)
    if dt == hou.attribData.Int:
        return getattr(geo, prefix + "IntAttribValuesAsString")(name)
    if dt == hou.attribData.String:
        return "\0".join(getattr(geo, prefix + "StringAttribValues")(name)).encode()
    return repr([x.attribValue(name) for x in (geo.points() if kind == "point" else geo.prims())]).encode()


def groom_digest(geo, attribs) -> dict:
    """Output 1: P, GROOM_ATTRIBS, topology; per lock the strands' points (as accept_v03_eq.py)."""
    h = hashlib.sha1()
    P = geo.pointFloatAttribValuesAsString("P")
    h.update(P)
    for name in attribs:
        found = None
        for kind, find in (("point", geo.findPointAttrib), ("prim", geo.findPrimAttrib),
                           ("detail", geo.findGlobalAttrib)):
            found = find(name)
            if found is not None:
                h.update(name.encode() + b"=" + kind.encode() + b":" + _values(geo, kind, found))
                break
        if found is None:
            h.update(name.encode() + b"=none:")
    p0 = np.frombuffer(geo.primIntAttribValuesAsString("t_p0"), np.int32)
    nv = np.frombuffer(geo.primIntAttribValuesAsString("t_nv"), np.int32)
    h.update(p0.tobytes() + nv.tobytes())
    Pa = np.frombuffer(P, np.float32).reshape(-1, 3)
    lid = np.frombuffer(geo.primIntAttribValuesAsString("lock_id"), np.int32)
    per_lock = {}
    if len(lid):
        order = np.argsort(lid, kind="stable")
        for grp in np.split(order, np.flatnonzero(np.diff(lid[order])) + 1):
            k = str(int(lid[grp[0]]))
            points = np.concatenate([Pa[p0[i]:p0[i] + nv[i]] for i in grp])
            per_lock[k] = hashlib.sha1(points.tobytes()).hexdigest()[:12]
            if k in (opt("--save-locks") or "").split(","):
                SAVED["P" + k] = points
    return {"sha1": h.hexdigest(), "strands": int(len(p0)), "points": int(len(Pa)), "per_lock": per_lock}


def mesh_digest(geo) -> dict:
    """Output 2: every attribute of every class, and the topology."""
    from apps.houdini import grooming_masks
    h = hashlib.sha1()
    names = []
    for kind, attribs in (("point", geo.pointAttribs()), ("vertex", geo.vertexAttribs()),
                          ("prim", geo.primAttribs()), ("detail", geo.globalAttribs())):
        for a in sorted(attribs, key=lambda x: x.name()):
            names.append(f"{kind}:{a.name()}")
            h.update(names[-1].encode() + b"=" + _values(geo, kind, a))
    prims, points = grooming_masks._vertex_tables(geo)
    h.update(prims.tobytes() + points.tobytes())
    return {"sha1": h.hexdigest(), "points": int(geo.intrinsicValue("pointcount")),
            "prims": int(geo.intrinsicValue("primitivecount")), "attribs": names}


def _value_bytes(value, folder):
    if value is None:
        return b"none"
    arr = None
    try:
        arr = np.asarray(value)
    except (TypeError, ValueError):
        pass
    if arr is not None and arr.dtype.kind in "biuf":
        return f"{arr.dtype}{arr.shape}".encode() + arr.tobytes()
    text = repr(list(value)) if hasattr(value, "__len__") and not isinstance(value, str) else repr(value)
    return text.replace(folder, "<pub>").encode()


def usd_digest(path: str, folder: str, lock_ids: dict) -> dict:
    """Everything the USD says (definition 2). `prims`: one entry a prim, keyed by lock id when the prim is a
    lock's (its name), else by path: `sha` of all of it, `rest` of all of it but points and extent."""
    from pxr import Usd, UsdGeom
    stage = Usd.Stage.Open(path)
    default = stage.GetDefaultPrim()
    head = (str(UsdGeom.GetStageUpAxis(stage)), UsdGeom.GetStageMetersPerUnit(stage),
            str(default.GetPath()) if default else "", stage.GetStartTimeCode(), stage.GetEndTimeCode())
    prims, total = {}, hashlib.sha1(repr(head).encode())
    for prim in stage.TraverseAll():
        full, rest = hashlib.sha1(), hashlib.sha1()
        meta = repr((str(prim.GetPath()), str(prim.GetTypeName()), str(prim.GetSpecifier()),
                     [str(s) for s in prim.GetAppliedSchemas()])).encode()
        full.update(meta)
        rest.update(meta)
        for a in sorted(prim.GetAttributes(), key=lambda x: x.GetName()):
            if not a.HasAuthoredValue():
                continue
            times = a.GetTimeSamples()
            block = repr((a.GetName(), str(a.GetTypeName()), str(a.GetMetadata("interpolation")),
                          a.GetMetadata("elementSize"), list(times))).encode()
            block += b"".join(_value_bytes(a.Get(t), folder) for t in times) if times else \
                _value_bytes(a.Get(), folder)
            full.update(block)
            if a.GetName() not in ("points", "extent"):
                rest.update(block)
        for r in sorted(prim.GetRelationships(), key=lambda x: x.GetName()):
            block = repr((r.GetName(), [str(t) for t in r.GetTargets()])).encode()
            full.update(block)
            rest.update(block)
        key = lock_ids.get(prim.GetName(), str(prim.GetPath()))
        prims[key] = {"sha": full.hexdigest(), "rest": rest.hexdigest()}
        total.update(full.digest())
        if key in (opt("--save-locks") or "").split(",") and prim.IsA(UsdGeom.PointBased):
            SAVED["Q" + key] = np.asarray(UsdGeom.PointBased(prim).GetPointsAttr().Get(), np.float32)
    return {"sha1": total.hexdigest(), "prims": prims, "stage": repr(head)}


def publish_digest(ga, node, folder: str) -> dict:
    work = f"{folder}/char_Helen/04_grooming/houdini/work"
    os.makedirs(work, exist_ok=True)
    hou.hipFile.save(f"{work}/{os.path.basename(SCENE)}")
    res = ga.publish(node, "v001")
    out = {"ok": bool(res.ok), "message": res.message, "usd": res.path}
    if res.ok:
        from tools.fx.grooming import logic
        data = ga.read_data(node)
        locks = {lk.name: str(lk.id) for lk in data.locks}
        out["groom"] = usd_digest(res.path, folder, locks)
        out["groom"].pop("sha1")
        mesh = logic.publish_mesh_path(res.path, data.asset or "char_Helen")
        out["mesh"] = None
        if os.path.isfile(mesh):
            got = usd_digest(mesh, folder, {})
            out["mesh"] = {"sha1": got["sha1"], "prims": len(got["prims"]), "stage": got["stage"]}
    return out


def main():
    ga, node = alib.open_scene(SUITE, SCENE)
    from tools.fx.grooming import config
    RESULT["on_open"] = runner.opened_actions(ga.data_text(node))     # before anything is cooked or edited
    if "--fresh" in ARGS:
        alib.fresh(ga, node)
    frame = opt("--frame", None, float)
    if frame is not None:
        hou.setFrame(frame)
    net = node.parent()
    out1 = reader(net, node.node("GROOM" if frame is not None else "GROOM_REST").path(), "v04o1")
    ga.hair_cache().drop_node(node.sessionId())                       # cold
    for n in node.allSubChildren():
        if n.type().name() == "python" and n.name().endswith("keys"):
            n.cook(force=True)
    out1.cook(force=True)
    RESULT.update(groom_digest(out1.geometry(), config.GROOM_ATTRIBS))
    out2 = net.createNode("object_merge", "v04o2_merge")
    out2.parm("objpath1").set(node.node("MESH_OUT").path())
    out2.cook(force=True)
    RESULT["out2"] = mesh_digest(out2.geometry())
    if opt("--publish"):
        RESULT["publish"] = publish_digest(ga, node, opt("--publish"))
    if SAVED:
        np.savez_compressed(OUT[:-5] + ".npz", **SAVED)
    RESULT["errors"] = alib.node_errors(node)[:8]
    RESULT["done"] = True


try:
    main()
except Exception:
    RESULT["error"] = traceback.format_exc()
save()
print(json.dumps({k: v for k, v in RESULT.items() if k not in ("per_lock", "publish")}, indent=1, default=str))
