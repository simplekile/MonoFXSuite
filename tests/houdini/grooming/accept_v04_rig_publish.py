"""v0.4 W4, acceptance item 5 (and the files of item 6): three publishes of a Helen scene with edits between them, in a
project folder this makes (docs/plans/grooming_v0_4.md 7 item 5; accept_v04.py step i5 runs it).

    hython accept_v04_rig_publish.py <scene> <project folder (new)> <out.json> [<hand-made sides .json>]

v001: the scene as saved. Edits: rename lock A (a bang), lengthen lock B (a back lock) 50 % (handles scaled about the
root), draw lock D beside B, exclude lock C (a base lock) -> v002. Rename bones on A, delete D -> v003. Then P2: a scene
copy at v003 that differs from v003's record refuses v004; a copy of v002's (older) is listed against v003's (W8 F1). Per publish: the files, the record against the scene's copy and grooming_data.json,
the rig USD (joint names, bind = world rest, purpose / visibility, skinned rest, primvars, the compliance checker), the
FBX's joints (read back by Houdini's FBX Character Import), group bones, joints against the guides at equal arc length.
v001's sides against the hand-made list. The scene is saved as `<project>/.../work/char_Helen_grooming_v003.hiplc` as
v003 published it (`accept_w4_truth.py` reads it)."""
import json, os, sys, time
SUITE = os.environ.get("SUITE") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path[:0] = [SUITE, SUITE + "/tests/houdini/grooming"]
import hou, numpy as np, accept_lib as alib
from apps.houdini import grooming_rig as gr
from tools.fx.grooming import model, rig, rig_usd

SCENE, PROJ, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
HAND = sys.argv[4] if len(sys.argv) > 4 else ""
R = {"scene": SCENE}
ga, node = alib.open_scene(SUITE, SCENE)
work = f"{PROJ}/01_assets/_characters/char_Helen/04_grooming/work"
os.makedirs(work, exist_ok=True)
hou.hipFile.save(f"{work}/char_Helen_grooming_v001.hiplc")
PUB = f"{PROJ}/01_assets/_characters/char_Helen/04_grooming/publish"
U = node.evalParm("unit_cm")


def files_of(v):
    d = f"{PUB}/{v}"
    out = []
    for root, _dirs, files in os.walk(d):
        out += [os.path.relpath(os.path.join(root, f), d).replace("\\", "/") for f in files]
    return sorted(out)


def fbx_joints(path):
    g = hou.node("/obj").createNode("geo", "t143_fbx_read")
    imp = g.createNode("kinefx::fbxcharacterimport")
    imp.parm("fbxfile").set(path)
    names = []
    for i in range(3):
        try:
            gg = imp.geometry(i)
        except Exception:
            continue
        if gg is not None and gg.findPointAttrib("name") and gg.intrinsicValue("primitivecount") and not gg.findVertexAttrib("uv"):
            names = list(gg.pointStringAttribValues("name"))
            if names:
                break
    errs = imp.errors()
    g.destroy()
    return names, errs


def usd_facts(path, record):
    from pxr import Usd, UsdSkel, UsdGeom, UsdUtils
    st = Usd.Stage.Open(path)
    sk = UsdSkel.Skeleton.Get(st, rig_usd.SKELETON)
    names = list(sk.GetPrim().GetAttribute("jointNames").Get())
    bones = rig.hierarchy(record)
    W = rig_usd.world_rest(bones)
    bind = np.asarray([np.asarray(m) for m in sk.GetBindTransformsAttr().Get()])
    cache = UsdSkel.Cache()
    root = UsdSkel.Root(st.GetPrimAtPath(rig_usd.SKEL_ROOT))
    cache.Populate(root, Usd.TraverseInstanceProxies())
    q = cache.GetSkelQuery(sk)
    xf = q.ComputeSkinningTransforms(Usd.TimeCode.Default())
    worst_rest = 0.0
    meshes = 0
    prim_ok = True
    for b in cache.ComputeSkelBindings(root, Usd.TraverseInstanceProxies()):
        for sq in b.GetSkinningTargets():
            meshes += 1
            pts = UsdGeom.Mesh(sq.GetPrim()).GetPointsAttr().Get()
            P = np.asarray(pts, dtype=float)
            sk_pts = type(pts)(pts)
            sq.ComputeSkinnedPoints(xf, sk_pts, Usd.TimeCode.Default())
            worst_rest = max(worst_rest, float(np.abs(np.asarray(sk_pts) - P).max()) * U)
            m = sq.GetPrim()
            pv = UsdGeom.PrimvarsAPI(m)
            prim_ok &= all(pv.HasPrimvar(n) for n in ("st", "groom_id", "lock_id"))
            prim_ok &= str(pv.GetPrimvar("groom_id").GetTypeName().role) == "TextureCoordinate"
    checker = UsdUtils.ComplianceChecker(rootPackageOnly=False, skipVariants=False, verbose=False)
    checker.CheckCompliance(path)
    return {"joint_names_equal": names == [b.name for b in bones], "joints": len(names),
            "end_joints": sum(n.split(".")[0].endswith("_end") for n in names),
            "bind_max_diff": float(np.abs(bind - W).max()),
            "purpose": sk.GetPurposeAttr().Get(), "visibility": sk.GetVisibilityAttr().Get(),
            "meshes": meshes, "skinned_rest_max_cm": worst_rest, "primvars_ok": bool(prim_ok),
            "meters_per_unit": UsdGeom.GetStageMetersPerUnit(st), "default_prim": str(st.GetDefaultPrim().GetPath()),
            "usdchecker": {"errors": checker.GetErrors(), "failed": checker.GetFailedChecks(),
                           "warnings": checker.GetWarnings()}}


def joints_off_guide(record):
    data = ga.read_data(node)
    locks, _cx, _root = gr.lock_guides(data, gr._cooked(node, "rig_slots"), gr._cooked(node, "RIG_MESH"),
                                       gr._cooked(node, "IN_SCALP"))
    worst, who = 0.0, ""
    for lk in locks:
        e = record.entry(lk.lock_id)
        if e is None or e.gone or lk.excluded:
            continue
        P = np.asarray(lk.guide); S = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        J = np.asarray(e.rest_points()); s = np.linspace(0, S[-1], len(J))
        want = np.stack([np.interp(s, S, P[:, i]) for i in range(3)], axis=1)
        d = float(np.linalg.norm(J - want, axis=1).max()) * U
        if d > worst:
            worst, who = d, lk.name
    return worst, who


def publish(v):
    t = time.perf_counter()
    res = ga.publish(node, v)
    out = {"ok": res.ok, "message": res.message, "s": round(time.perf_counter() - t, 2), "files": files_of(v)}
    if not res.ok:
        return out, None
    mp = f"{PUB}/{v}/_grooming/rig_map.json"
    text = open(mp, encoding="utf-8").read()
    rec = rig.from_json(text)
    table = rig.point_table_of(text)
    data = ga.read_data(node)
    out["scene_copy_equals_publish"] = data.rig == rec
    out["pending_after"] = len(data.rig_pending)
    out["refusal_now"] = rig.publish_refusal(data.rig, rig.last_rig_map(PUB))
    out["grooming_data_rig_equals"] = model.GroomData.from_json(
        open(f"{PUB}/{v}/_grooming/grooming_data.json", encoding="utf-8").read()).rig == rec
    out["table_meshes"] = len(table or {})
    out["usd"] = usd_facts(f"{PUB}/{v}/char_Helen_grooming_rig.usd", rec)
    names, errs = fbx_joints(f"{PUB}/{v}/char_Helen_grooming_rig.fbx")
    out["fbx"] = {"joints": len(names), "end_joints": sum(n.split(".")[0].endswith("_end") for n in names),
                  "names_equal_usd": sorted(names) == sorted(b.name for b in rig.hierarchy(rec)), "errors": errs,
                  "size": os.path.getsize(f"{PUB}/{v}/char_Helen_grooming_rig.fbx")}
    out["groups"] = {"bones": sorted(g.name for g in rec.groups),
                     "lock_groups": sorted({e.group for e in rec.locks if not e.gone})}
    out["joints_off_guide_cm"] = joints_off_guide(rec)
    return out, rec


def chains(rec):
    return {e.lock_id: (e.bones(), e.joints, e.side, e.gone) for e in rec.locks}


R["v001"], r1 = publish("v001")
if r1 is not None:
    sides = {e.lock_name: e.side for e in r1.locks}
    R["sides"] = {"rule": {k: sum(v == k for v in sides.values()) for k in "lrx"}, "locks": len(sides)}
    if HAND:
        hand = json.load(open(HAND, encoding="utf-8"))
        R["sides"]["hand"] = {k: sum(v == k for v in hand.values()) for k in "lrx"}
        R["sides"]["differ"] = sorted(n for n in set(sides) | set(hand) if sides.get(n) != hand.get(n))
data = ga.read_data(node)
by_name = {lk.name: lk for lk in data.locks}
A = next(lk for lk in data.locks if lk.name.startswith("hair_bang"))
B = next(lk for lk in data.locks if lk.name.startswith("hair_back") and lk.id != A.id)
C = next(lk for lk in data.locks if lk.name.startswith("hair_base"))
R["edited"] = {"A_renamed": A.name, "B_lengthened": B.name, "C_excluded": C.name}
# rename A
d = ga.read_data(node); d.lock(A.id).name = "fringe_renamed"; ga.write_data(node, d, "t143 rename lock")
# lengthen B 50 %: handles scaled about the root, node space
def guide_cm(lid):
    locks, _cx, _r = gr.lock_guides(ga.read_data(node), gr._cooked(node, "rig_slots"), gr._cooked(node, "RIG_MESH"),
                                    gr._cooked(node, "IN_SCALP"))
    G = np.asarray(next(lk.guide for lk in locks if lk.lock_id == lid))
    return float(np.linalg.norm(np.diff(G, axis=0), axis=1).sum()) * U
h = ga.lock_handles(node, [B.id])[B.id]
P = np.asarray(h["points"], dtype=float)
before_cm = guide_cm(B.id)
R["edited"]["B_set_points"] = ga.set_points(node, {B.id: (P[0] + 1.5 * (P - P[0])).tolist()}, "points", "scale")
R["edited"]["B_guide_cm"] = [before_cm, guide_cm(B.id)]
# draw D: B's spine before the edit moved 1.5 cm along the scalp's x
stroke = (P + np.array([1.5 / U, 0.0, 0.0])).tolist()
drawn = ga.draw_lock(node, stroke, name="hair_added")
R["edited"]["D_drawn"] = {k: drawn[k] for k in ("id", "name", "message")}
ga.set_excluded(node, [C.id], True)
R["v002"], r2 = publish("v002")
# Rename bones on A, delete D
R["rename_line"] = ga.rename_bones(node, [A.id])
ga.delete_drawn_locks(node, [drawn["id"]])
R["v003"], r3 = publish("v003")
# frozen: names, counts, sides of every lock of v001 kept, through v002 and v003 (A's names only through v002)
c1, c2, c3 = chains(r1), chains(r2), chains(r3)
kept = [i for i in c1 if not c3[i][3]]
R["frozen_v002"] = [sum(c2[i][:3] == c1[i][:3] for i in kept if not c2[i][3]), len([i for i in kept if not c2[i][3]])]
R["frozen_v003_except_A"] = [sum(c3[i][:3] == c1[i][:3] for i in kept if i != A.id), len([i for i in kept if i != A.id])]
R["A"] = {"v001": c1[A.id][0]["deform"][0], "v002": c2[A.id][0]["deform"][0], "v003": c3[A.id][0]["deform"][0],
          "renames": r3.entry(A.id).renames, "joints": [c1[A.id][1], c3[A.id][1]]}
R["B_joints"] = [c1[B.id][1], c2[B.id][1], c3[B.id][1]]
R["C_gone"] = [c2[C.id][3], c3[C.id][3]]
R["D"] = {"v002": c2.get(drawn["id"], [None])[0], "v003_gone": c3.get(drawn["id"], [None, 0, 0, None])[3]}
# P2: a scene copy of the newest publish's version that differs from it is refused, nothing written
bad = rig.from_json(rig.to_json(r3)); bad.locks[0].name += "_x"
d = ga.read_data(node); d.rig = bad; ga.write_data(node, d, "t143 differing copy")
res = ga.publish(node, "v004")
R["p2_refusal"] = {"ok": res.ok, "message": res.message, "v004_exists": os.path.exists(f"{PUB}/v004")}
# W8 F1: an older copy (v002's) is not refused: the review lists against v003's record, which Publish takes
d = ga.read_data(node); d.rig = r2; ga.write_data(node, d, "t143 older copy")
rv = ga.rig_review(node)
R["older_copy_review"] = {"adopt": rv.get("adopt"), "new": len(rv.get("new") or []),
                          "frozen": len(rv.get("frozen") or []), "error": rv.get("error")}
d = ga.read_data(node); d.rig = r3; ga.write_data(node, d, "t143 copy back")
hou.hipFile.save(f"{work}/char_Helen_grooming_v003.hiplc")   # the scene as v003 published it (item 6's truth)
R["errors"] = alib.node_errors(node)
json.dump(R, open(OUT, "w", encoding="utf-8", newline="\n"), indent=1, default=str)
print(json.dumps(R, indent=1, default=str)[:6000])
