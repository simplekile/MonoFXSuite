"""v0.3 acceptance (accept_v03.py), one scene in its own process: output 1 digested (P + GROOM_ATTRIBS + topology, per
lock), cooked cold; from B2's sandbox t109_eq.py. Run by the build before v0.3 (the v0.2b release kept as a fixture) and
by this one, single-threaded (HOUDINI_MAXTHREADS=1: hairclump::2.0 is not deterministic multithreaded, S1).

usage: hython accept_v03_eq.py <suite> <scene.hiplc> <out.json> [--fresh] [--frame F] [--rounds K] [--save F]
                               [--publish <dir>] [--save-locks id,id]
--publish  save the scene as <dir>/char_Helen/04_grooming/houdini/work/<scene name> (a copy, inside the sandbox),
           publish v001 there and digest the groom USD's curves (points, widths, curve counts) and output 2's mesh USD
--save-locks  those locks' points (float32) and points a strand to <out>.npz (definition 1 of accept_v03.py: a lock the
           v0.2b build itself varies on is held to its measured spread)
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import traceback

SUITE, SCENE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
ARGS = sys.argv[4:]
sys.path.insert(0, SUITE)
sys.path.insert(0, SUITE + "/tests/houdini/grooming")

import hou  # noqa: E402
import numpy as np  # noqa: E402

import accept_lib as alib  # noqa: E402

RESULT: dict = {"suite": SUITE, "scene": SCENE, "args": ARGS}


def opt(name, default=None, cast=str):
    return cast(ARGS[ARGS.index(name) + 1]) if name in ARGS else default


def save():
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(RESULT, fh, indent=1, default=str)


ga, node = alib.open_scene(SUITE, SCENE)
from tools.fx.grooming import config  # noqa: E402

if "--fresh" in ARGS:
    alib.fresh(ga, node)
FRAME = opt("--frame", None, float)
if FRAME is not None:
    hou.setFrame(FRAME)
NET = node.parent()
SID = node.sessionId()
CACHE = ga.hair_cache()


def reader(path, name):
    m = NET.createNode("object_merge", name + "_merge")
    m.parm("objpath1").set(path)
    w = NET.createNode("attribwrangle", name + "_topo")
    w.setInput(0, m)
    w.parm("class").set(1)
    w.parm("snippet").set('i@t_p0 = primpoint(0, @primnum, 0); i@t_nv = primvertexcount(0, @primnum);')
    return w


RD = reader(node.node("GROOM" if FRAME is not None else "GROOM_REST").path(), "t109")


def _attr_bytes(geo, name):
    for kind, find in (("point", geo.findPointAttrib), ("prim", geo.findPrimAttrib), ("detail", geo.findGlobalAttrib)):
        a = find(name)
        if a is None:
            continue
        if kind == "detail":
            return kind, repr(geo.attribValue(name)).encode()
        get = {"point": (geo.pointFloatAttribValuesAsString, geo.pointIntAttribValuesAsString, geo.pointStringAttribValues),
               "prim": (geo.primFloatAttribValuesAsString, geo.primIntAttribValuesAsString, geo.primStringAttribValues)}[kind]
        dt = a.dataType()
        if dt == hou.attribData.Float:
            return kind, get[0](name)
        if dt == hou.attribData.Int:
            return kind, get[1](name)
        return kind, "\0".join(get[2](name)).encode()
    return None, b""


def digest(geo) -> dict:
    h = hashlib.sha1()
    P = geo.pointFloatAttribValuesAsString("P")
    h.update(P)
    for a in config.GROOM_ATTRIBS:
        kind, b = _attr_bytes(geo, a)
        h.update(a.encode() + b"=" + (kind or "none").encode() + b":" + b)
    p0 = np.frombuffer(geo.primIntAttribValuesAsString("t_p0"), np.int32)
    nv = np.frombuffer(geo.primIntAttribValuesAsString("t_nv"), np.int32)
    h.update(p0.tobytes() + nv.tobytes())
    Pa = np.frombuffer(P, np.float32).reshape(-1, 3)
    lid = np.frombuffer(geo.primIntAttribValuesAsString("lock_id"), np.int32)
    per_lock = {}
    if len(lid):
        order = np.argsort(lid, kind="stable")
        bounds = np.flatnonzero(np.diff(lid[order])) + 1
        for grp in np.split(order, bounds):
            hh = hashlib.sha1()
            for i in grp:
                hh.update(Pa[p0[i]:p0[i] + nv[i]].tobytes())
            per_lock[int(lid[grp[0]])] = hh.hexdigest()[:12]
    return {"sha1": h.hexdigest(), "strands": int(len(p0)), "points": int(len(Pa)), "per_lock": per_lock}


def cook_cold() -> float:
    CACHE.drop_node(SID)
    t = time.perf_counter()
    for n in node.allSubChildren():
        if n.type().name() == "python" and n.name().endswith("keys"):
            n.cook(force=True)
    RD.cook(force=True)
    return time.perf_counter() - t


def usd_digest(path: str) -> dict:
    """Points / widths / curve vertex counts of every BasisCurves (or Mesh) prim of a USD, in stage order."""
    from pxr import Usd, UsdGeom
    stage = Usd.Stage.Open(path)
    h, n_pts, n_prims, kinds = hashlib.sha1(), 0, 0, set()
    for prim in stage.Traverse():
        if prim.IsA(UsdGeom.BasisCurves) or prim.IsA(UsdGeom.Mesh):
            g = UsdGeom.PointBased(prim)
            pts = np.asarray(g.GetPointsAttr().Get(), np.float32)
            h.update(str(prim.GetPath()).encode() + pts.tobytes())
            if prim.IsA(UsdGeom.BasisCurves):
                c = UsdGeom.BasisCurves(prim)
                h.update(np.asarray(c.GetCurveVertexCountsAttr().Get() or [], np.int32).tobytes())
                w = c.GetWidthsAttr().Get()
                h.update(np.asarray(w if w is not None else [], np.float32).tobytes())
                kinds.add("curves")
            else:
                kinds.add("mesh")
            n_pts += len(pts)
            n_prims += 1
    return {"sha1": h.hexdigest(), "points": n_pts, "prims": n_prims, "kinds": sorted(kinds)}


def publish_digest(folder: str) -> dict:
    import os
    work = f"{folder}/char_Helen/04_grooming/houdini/work"
    os.makedirs(work, exist_ok=True)
    hou.hipFile.save(f"{work}/{os.path.basename(SCENE)}")
    res = ga.publish(node, "v001")
    out = {"ok": bool(res.ok), "message": res.message, "usd": res.path}
    if res.ok:
        out["groom"] = usd_digest(res.path)
        from tools.fx.grooming import logic
        mesh = logic.publish_mesh_path(res.path, ga.read_data(node).asset or "char_Helen")
        out["mesh"] = usd_digest(mesh) if os.path.isfile(mesh) else None
    return out


try:
    times = []
    for _ in range(opt("--rounds", 1, int)):
        times.append(round(cook_cold(), 3))
    d = digest(RD.geometry())
    g = RD.geometry()
    d["out1_attribs"] = {"point": sorted(x.name() for x in g.pointAttribs()),
                         "prim": sorted(x.name() for x in g.primAttribs() if not x.name().startswith("t_")),
                         "vertex": sorted(x.name() for x in g.vertexAttribs()),
                         "detail": sorted(x.name() for x in g.globalAttribs())}
    gc = node.node("groom_cache").geometry()
    d["cache"] = {"memoryusage": int(gc.intrinsicValue("memoryusage")),
                  "points": int(gc.intrinsicValue("pointcount")),
                  "point_attribs": sorted(x.name() for x in gc.pointAttribs()),
                  "prim_attribs": sorted(x.name() for x in gc.primAttribs()),
                  "undo_cache_bytes": int(ga.undo_cache_usage(node)["bytes"])}
    if opt("--save-locks"):
        g = RD.geometry()
        Pa = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3)
        p0 = np.frombuffer(g.primIntAttribValuesAsString("t_p0"), np.int32)
        nv = np.frombuffer(g.primIntAttribValuesAsString("t_nv"), np.int32)
        lid = np.frombuffer(g.primIntAttribValuesAsString("lock_id"), np.int32)
        arrays = {}
        for k in (int(x) for x in opt("--save-locks").split(",") if x):
            sel = np.flatnonzero(lid == k)
            if len(sel):
                arrays[f"P{k}"] = np.concatenate([Pa[p0[i]:p0[i] + nv[i]] for i in sel])
                arrays[f"nv{k}"] = nv[sel]
        np.savez_compressed(OUT[:-5] + ".npz", **arrays)
    if opt("--publish"):
        RESULT["publish"] = publish_digest(opt("--publish"))
    if opt("--save"):
        RD.geometry().saveToFile(opt("--save"))
    RESULT.update(d)
    RESULT["cold_s"] = times
    RESULT["errors"] = alib.node_errors(node)[:8]
    RESULT["done"] = True
except Exception:
    RESULT["error"] = traceback.format_exc()
    RESULT["errors"] = alib.node_errors(node)[:8]
save()
print(json.dumps({k: v for k, v in RESULT.items() if k != "per_lock"}, indent=1, default=str))
