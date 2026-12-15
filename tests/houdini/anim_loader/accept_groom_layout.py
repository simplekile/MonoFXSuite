"""A groom at <root>/<group>/<lock> (MONO Grooming's Publish) from the asset to the shot, and the hair rig's tubes.

hython tests/houdini/anim_loader/accept_groom_layout.py <fake_project> <out_dir>

Copies the fake project (make_fake_shot.py) into <out_dir> and gives char_Robot a groom publish as MONO Grooming writes
it (publish, mesh and rig files), a lookdev with a material on the group, shot caches with and without time samples and
in the older layouts, and an anim that carries the rig's tubes beside modelled hair cards. Checks F1 (the groom file is
picked, and a version without one is said), F2 / F3 (the same paths and materials in both sources, after Merge and
Graft Stages, the inspector's rows one level deeper) and F4 (tubes hidden, shown by the eye, kept by bake / hand off).
"""

from __future__ import annotations

import json
import shutil
import sys
import traceback
from pathlib import Path

SUITE = Path(__file__).resolve().parents[3]
if len(sys.argv) > 3:  # another checkout (main, to see the faults)
    SUITE = Path(sys.argv[3])
sys.path[:0] = [str(SUITE), str(SUITE / "packages/monofx_pipeline_common/src")]

import hou  # noqa: E402
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt  # noqa: E402

from apps.houdini import anim_loader_adapter as ad  # noqa: E402
from tools.fx.anim_loader import config, logic  # noqa: E402

SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])
ROOT = OUT / "project"
ASSET = ROOT / "01_assets/_characters/char_Robot"
SHOT = ROOT / "02_shots/sh900"
FRAMES = range(1, 25)
NEW = config.GROOM_ROOT if hasattr(config, "GROOM_ROOT_OLD") else "/groom"  # <group>/<lock> (main: no such layout)
OLD = getattr(config, "GROOM_ROOT_OLD", config.GROOM_ROOT)  # where every groom from before loads
LOCKS = ("bang/a", "bang/b", "back/c")
WANT = {"bang/a": "M_bang", "bang/b": "M_own", "back/c": "M_back"}
TUBES = "Geo/hair_rig"
CARDS = "Geo/Groom_grp/HairCards_grp/Geo_Cards"
CHECKS: list[dict] = []


def check(name, ok, detail=None):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name, "" if detail is None else str(detail)[:600], flush=True)


# --- the fixture ----------------------------------------------------------------------------------------------------
def stage_at(path: Path, start=None, end=None) -> Usd.Stage:
    path.parent.mkdir(parents=True, exist_ok=True)
    st = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(st, UsdGeom.Tokens.y)
    st.SetTimeCodesPerSecond(24)
    st.SetFramesPerSecond(24)
    if start is not None:
        st.SetStartTimeCode(start)
        st.SetEndTimeCode(end)
    return st


def write_groom(path: Path, prims: dict[str, int], frame=None, sampled=True) -> None:
    st = stage_at(path, frame, frame)
    for prim, i in prims.items():
        for parent in list(Sdf.Path(prim).GetPrefixes())[:-1]:
            UsdGeom.Xform.Define(st, parent)
        c = UsdGeom.BasisCurves.Define(st, prim)
        c.CreateTypeAttr("linear")
        c.CreateCurveVertexCountsAttr([4, 4])
        y = 0.1 * (frame or 0)
        pts = Vt.Vec3fArray([Gf.Vec3f(i + s, y + 0.2 * k, 0) for s in (0, 0.5) for k in range(4)])
        c.CreatePointsAttr().Set(pts, Usd.TimeCode(frame) if frame is not None and sampled else Usd.TimeCode.Default())
        c.CreateWidthsAttr([0.01] * 8)
    st.SetDefaultPrim(st.GetPrimAtPath(Sdf.Path(next(iter(prims))).GetPrefixes()[0]))
    st.GetRootLayer().Save()


def write_mesh(st, path, i, groom_id=False) -> None:
    m = UsdGeom.Mesh.Define(st, path)
    m.CreateFaceVertexCountsAttr([4] * 10)
    m.CreateFaceVertexIndicesAttr(list(range(4)) * 10)
    for f in (FRAMES[0], FRAMES[-1]):
        m.CreatePointsAttr().Set(Vt.Vec3fArray([(i, f, 0), (i + 1, f, 0), (i + 1, f, 1), (i, f, 1)]), Usd.TimeCode(f))
    if groom_id:
        pv = UsdGeom.PrimvarsAPI(m).CreatePrimvar("groom_id", Sdf.ValueTypeNames.TexCoord2fArray, "faceVarying")
        pv.Set(Vt.Vec2fArray([(i, 0)] * 40))


def fixture() -> None:
    if ROOT.exists():
        shutil.rmtree(ROOT)
    shutil.copytree(SRC, ROOT)
    uv = ASSET / "01_modelling/03_uv/publish/v001"
    uv.mkdir(parents=True)
    shutil.copy(SHOT / "01_anim/publish/v002/geo_char_Robot.usd", uv / "char_Robot_uv_publish.usd")
    flat = {f"{NEW}/{p}": i for i, p in enumerate(LOCKS)}
    pub = ASSET / "04_grooming/publish/v001"
    write_groom(pub / "char_Robot_grooming_publish.usd", flat)
    for other in ("mesh", "rig"):
        st = stage_at(pub / f"char_Robot_grooming_{other}.usd")
        write_mesh(st, f"/groom_{other}/a", 0, other == "rig")
        st.GetRootLayer().Save()
    for v in ("v001", "v002"):  # a material on each group, one lock with its own; Karma's width on a group
        st = Usd.Stage.Open(str(ASSET / f"05_lookdev/publish/{v}/char_Robot_lookdev_publish.usd"))
        for name, prim in (("M_bang", f"{NEW}/bang"), ("M_back", f"{NEW}/back"), ("M_own", f"{NEW}/bang/b"),
                           ("M_flat", f"{OLD}/old"), ("M_hair", f"{OLD}/grp")):
            mat = UsdShade.Material.Define(st, f"/materials/{name}")
            UsdShade.MaterialBindingAPI.Apply(st.OverridePrim(prim)).Bind(mat)
        st.OverridePrim(f"{NEW}/back").CreateAttribute("primvars:karma:object:width_scale",
                                                       Sdf.ValueTypeNames.Float).Set(2.0)
        st.GetRootLayer().Save()
    caches = SHOT / "02_fx/groom/publish"
    for folder in ("char_Robot", "Robot_inst02"):
        for f in FRAMES:
            name = f"sh900_groom.{f:04d}.usd"
            write_groom(caches / "v003" / folder / name, flat, f)
            write_groom(caches / "v004" / folder / name, flat, f, sampled=False)
            write_groom(caches / "v005" / folder / name, {f"{NEW}/old": 0, f"{NEW}/older": 1}, f)  # flat
            write_groom(caches / "v006" / folder / name, {f"{OLD}/old": 0}, f)                    # Helen's
            write_groom(caches / "v007" / folder / name, {f"{OLD}/grp/a": 0}, f)
    for geo in ("geo_char_Robot.usd", "geo_char_Robot_inst02.usd"):  # the rig's tubes beside modelled cards
        st = Usd.Stage.Open(str(SHOT / "01_anim/publish/v002" / geo))
        UsdGeom.Xform.Define(st, "/" + TUBES)
        for i, name in enumerate(("a", "b", "c")):
            write_mesh(st, f"/{TUBES}/{name}", i, True)
        UsdGeom.Xform.Define(st, "/" + CARDS.rsplit("/", 1)[0])
        write_mesh(st, "/" + CARDS, 5)
        st.GetRootLayer().Save()


# --- reading --------------------------------------------------------------------------------------------------------
def groom(node, root: str, frame=1, at=None) -> dict:
    """{path under the groom root `at`: (material bound for render, y of the first point)} of one instance on a node's stage."""
    hou.setFrame(frame)
    out, at = {}, at or NEW
    for p in node.stage().Traverse():
        path = p.GetPath().pathString
        if p.IsA(UsdGeom.BasisCurves) and path.startswith(f"{root}{at}/"):
            mat = UsdShade.MaterialBindingAPI(p).ComputeBoundMaterial(UsdShade.Tokens.full)[0]
            pts = UsdGeom.BasisCurves(p).GetPointsAttr().Get(Usd.TimeCode(frame))
            out[path[len(root + at) + 1:]] = (mat.GetPrim().GetName() if mat else "", round(pts[0][1], 3) if pts else None)
    return out


def bound(node, root, at=None) -> dict:
    return {k: v[0] for k, v in groom(node, root, at=at).items()}


def visible(node, path, frame=1) -> bool | None:
    prim = node.stage().GetPrimAtPath(path)
    return UsdGeom.Imageable(prim).ComputeVisibility(Usd.TimeCode(frame)) != "invisible" if prim else None


def info(backend, node):
    return [i for i in backend.loaders() if i.path == node.path()]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name in (config.HDA_FILE, config.OLD_FILE):  # this checkout's loader, not an installed one
        hou.hda.installFile(str(SUITE / "otls" / name))
        for d in hou.hda.definitionsInFile(str(SUITE / "otls" / name)):
            d.setIsPreferred(True)
    fixture()
    net = hou.node("/stage")
    b = ad.HoudiniBackend("/stage")

    # --- Source Asset
    made = ad.add_assets(net, str(ROOT), ["char_Robot"])
    rest = hou.node("/stage/" + made.created[0]) if not made.created[0].startswith("/") else hou.node(made.created[0])
    path = rest.evalParm(config.P_PATH["groom"]).replace("\\", "/")
    check("F1 asset: the grooming publish is the groom", path.endswith("v001/char_Robot_grooming_publish.usd"), path)
    rest.parm(config.P_USE_PRIM).set(0)
    check("asset, Prim Name off: paths and materials", bound(rest, "") == WANT, bound(rest, ""))
    rest.parm(config.P_USE_PRIM).set(1)
    check("asset, Prim Name on: paths and materials", bound(rest, "/char_Robot") == WANT, bound(rest, "/char_Robot"))

    # --- Source Shot, through clips then $F
    ad.load_shot(net, str(ROOT), "sh900", "v002")
    by = {n.evalParm(config.P_INSTANCE): n for n in ad.find_loaders() if n.evalParm(config.P_GEO_CAM) == 0
          and n.evalParm(config.P_SOURCE) == "shot"}
    one, two = by["char_Robot"], by["char_Robot_inst02"]
    modes = config.P_FX["groom"]["mode"]
    for version, word, mode in (("v003", "clips", config.FX_MODE_CLIP), ("v004", "$F", None)):
        ad.set_part_version([one, two], "groom", version)
        check(f"shot {word}: mode", (one.evalParm(modes) == config.FX_MODE_CLIP) == (mode == config.FX_MODE_CLIP),
              one.evalParm(modes))
        for node, root in ((one, "/char_Robot"), (two, "/char_Robot_inst02")):
            check(f"shot {word}: {root} as the asset", bound(node, root) == WANT, bound(node, root))
        merge = net.createNode("merge", "actors_" + version)
        merge.setInput(0, two)
        merge.setInput(1, one)
        graft = net.createNode("graftstages", "graft_" + version)
        graft.setInput(1, merge)
        top = next(p.GetPath().pathString for p in graft.stage().Traverse() if p.GetName() == "char_Robot")
        for node, root, where in ((merge, "/char_Robot", "Merge"), (graft, top, "Graft Stages")):
            got = {f: {k: v[1] for k, v in groom(node, root, f).items()} for f in (1, 12, 24)}
            check(f"shot {word}: after a {where}", bound(node, root) == WANT and all(
                got[f] == {p: round(0.1 * f, 3) for p in LOCKS} for f in got), {"materials": bound(node, root), "y": got})
        one.parm(config.P_USE_PRIM).set(0)
        check(f"shot {word}: Prim Name off", bound(one, "") == WANT, bound(one, ""))
        one.parm(config.P_USE_PRIM).set(1)
    for version, want in (("v005", {"old": "M_flat", "older": ""}), ("v006", {"old": "M_flat"}),
                          ("v007", {"grp/a": "M_hair"})):
        ad.set_part_version([one], "groom", version)
        got = {f: groom(one, "/char_Robot", f, OLD) for f in (1, 24)}
        check(f"an older cache {version} loads as before", {k: v[0] for k, v in got[1].items()} == want
              and all(abs(v[1] - 2.4) < 1e-3 for v in got[24].values()) and not groom(one, "/char_Robot"), got)
    # one shot with both: the inspector, rules, purpose and width work on the old root as on the new one
    ad.set_part_version([one], "groom", "v006")
    both = net.createNode("merge", "both")
    both.setInput(0, two)
    both.setInput(1, one)
    ad.set_part_version([two], "groom", "v003")
    check("an old and a new groom in one shot", bound(both, "/char_Robot", OLD) == {"old": "M_flat"}
          and bound(both, "/char_Robot_inst02") == WANT, (bound(both, "/char_Robot", OLD),
                                                          bound(both, "/char_Robot_inst02")))
    for node, root, prim in ((one, "/char_Robot", f"{OLD}/old"), (two, "/char_Robot_inst02", f"{NEW}/bang/a")):
        row = prim[1:]
        b.set_curves_many({node.path(): [row]}, width=1.5)
        b.set_show(node.path(), [(row, "vis", "invisible"), (row, "purpose", "proxy")])
        live = node.stage().GetPrimAtPath(root + prim)
        shown = b.subd(info(b, node))[node.path()]["shown"][row]
        check(f"rules on {prim}", live.GetAttribute("primvars:karma:object:width_scale").Get() == 1.5
              and not visible(node, root + prim) and UsdGeom.Imageable(live).ComputePurpose() == "proxy"
              and not shown.visible and shown.purpose == "proxy", shown)
        b.clear_overrides(node.path(), None)
        node.parm(config.P_VIEWPORT).set(1) if hasattr(config, "P_VIEWPORT") else node.parm("mx_viewport").set(1)
        live = node.stage().GetPrimAtPath(root + prim)
        check(f"Show in Viewport off on {prim}", UsdGeom.Imageable(live).ComputePurpose() == "render")
        node.parm("mx_viewport").set(3)
    ad.set_part_version([one], "groom", "v003")

    # --- the inspector one level deeper
    d = b.subd(info(b, one))[one.path()]
    plan = d["curve_plan"]
    check("curves rows are group / lock", sorted(plan) == [f"{NEW}/{p}" for p in sorted(LOCKS)], sorted(plan))
    live = {p: one.stage().GetPrimAtPath(f"/char_Robot{NEW}/{p}") for p in LOCKS}
    karma = {p: pv.Get() if pv.HasAuthoredValue() else None for p, pv in (
        (p, UsdGeom.PrimvarsAPI(x).FindPrimvarWithInheritance("karma:object:width_scale")) for p, x in live.items())}
    check("a width the lookdev gives a group reads on its locks", {p: plan[f"{NEW}/{p}"].width for p in LOCKS}
          == {p: karma[p] or 1.0 for p in LOCKS} and plan[f"{NEW}/back/c"].width_source == "lookdev",
          {p: (plan[f"{NEW}/{p}"].width, karma[p]) for p in LOCKS})
    b.set_curves_many({one.path(): [f"{NEW[1:]}/bang/**"]}, basis="bspline", width=1.5)
    shape = {p: (x.GetAttribute("type").Get(), x.GetAttribute("primvars:karma:object:width_scale").Get())
             for p, x in {p: one.stage().GetPrimAtPath(f"/char_Robot{NEW}/{p}") for p in LOCKS}.items()}
    check("a curve rule on a group reaches its locks only", shape == {"bang/a": ("cubic", 1.5), "bang/b": ("cubic", 1.5),
                                                                     "back/c": ("linear", None)}, shape)
    b.set_show(one.path(), [(f"{NEW[1:]}/bang", "vis", "invisible"), (f"{NEW[1:]}/back/c", "vis", "invisible")])
    shown = {p: visible(one, f"/char_Robot{NEW}/{p}") for p in LOCKS}
    rows = b.subd(info(b, one))[one.path()]["shown"]
    check("a show rule on a group and on a lock", not any(shown.values())
          and not rows[f"{NEW[1:]}/bang"].visible and not rows[f"{NEW[1:]}/back/c"].visible and rows[f"{NEW[1:]}/back"].visible, shown)
    b.clear_overrides(one.path(), None)

    # --- F4: the rig's tubes
    tubes = [f"/char_Robot/{TUBES}/{n}" for n in "abc"]
    body = "/char_Robot/Geo/Base_grp/Body_grp/Geo_Body"
    check("F4 tubes hidden, cards and body not", [visible(one, t) for t in tubes] == [False] * 3
          and visible(one, f"/char_Robot/{CARDS}") and visible(one, body), [visible(one, t) for t in tubes])
    merge = hou.node("/stage/graft_v003")
    top = next(p.GetPath().pathString for p in merge.stage().Traverse() if p.GetName() == "char_Robot")
    check("F4 hidden after Merge and Graft Stages, at every frame", [visible(merge, f"{top}/{TUBES}/a", f)
                                                                    for f in (1, 12, 24)] == [False] * 3)
    d = b.subd(info(b, one))[one.path()]
    row = d["shown"].get(TUBES)
    check("F4 the inspector's row says why", row is not None and not row.visible and row.vis_source == "rig", row)
    b.set_subd(one.path(), [f"{TUBES}/**", CARDS], "catmullClark", logic.KEEP)
    d = b.subd(info(b, one))[one.path()]
    load = dict(ad.shot_subd_load()).get(one.name())
    without = sum(n * 16 for m, n in d["faces"].items() if d["plan"][m].scheme != "none" and TUBES not in m)
    check("F4 tubes are not heavy polygons", load == without and f"/{TUBES}/a" in d["faces"], (load, without))
    b.clear_overrides(one.path(), None)
    d = b.subd(info(b, one))[one.path()]
    row = d["shown"].get(TUBES)
    edits = logic.toggle_edits([(TUBES, row, d["shown"].get("Geo"))], "eye")
    b.set_show(one.path(), edits)
    check("F4 one click on the eye shows them", all(visible(one, t) for t in tubes), edits)
    done, _ = ad.bake_loaders([one.path()])
    baked = hou.node("/stage/" + done[0])
    check("F4 a bake keeps them shown", all(visible(baked, t) for t in tubes))
    hou.undos.performUndo()
    one = hou.node("/stage/" + done[0])
    b.clear_overrides(one.path(), None)
    check("F4 without the rule they are hidden again", not any(visible(one, t) for t in tubes))
    done, _ = ad.bake_loaders([one.path()])
    baked = hou.node("/stage/" + done[0])
    check("F4 a bake keeps them hidden", baked.type().name() == "subnet" and not any(visible(baked, t) for t in tubes)
          and visible(baked, body) and bound(baked, "/char_Robot") == WANT)
    hou.undos.performUndo()
    one = hou.node("/stage/" + done[0])
    lines = ad.handoff([one.path()], str(OUT / "handoff"))
    out = next((OUT / "handoff").rglob("char_Robot.usd*"), None)
    st = Usd.Stage.Open(str(out)) if out else None
    found = {p.GetName(): UsdGeom.Imageable(p).ComputeVisibility(Usd.TimeCode(1)) for p in st.Traverse()
             if p.GetParent().GetName() == "hair_rig"} if st else {}
    check("F4 a hand off keeps them hidden", found == dict.fromkeys("abc", "invisible"), (found, lines))

    # --- F1: a version with files and none of them the groom
    pub = ASSET / "04_grooming/publish/v002"
    shutil.copytree(ASSET / "04_grooming/publish/v001", pub)
    (pub / "char_Robot_grooming_publish.usd").unlink()
    ad.refresh(rest)
    status = rest.evalParm(config.P_STATUS)
    check("F1 a newer version with only mesh and rig is said, the old one stays", "groom v002" in status
          and rest.evalParm(config.P_PATH["groom"]).replace("\\", "/").endswith("v001/char_Robot_grooming_publish.usd"),
          status)
    shutil.rmtree(ASSET / "04_grooming/publish/v001")
    rest.parm(config.P_VERSION["groom"]).set("")
    ad.refresh(rest)
    st = b.scan(info(b, rest))[rest.path()]
    notes = b.extras(info(b, rest), "", "").get("notes", {}).get(rest.path())
    check("F1 nothing to take: the node and the manager say it", "grooming_publish" in rest.evalParm(config.P_STATUS)
          and st["groom"][0] == logic.STATUS_MISSING and notes, (rest.evalParm(config.P_STATUS), st["groom"], notes))


try:
    main()
except Exception:
    check("no exception", False, traceback.format_exc()[-1500:])
(OUT / "accept_groom_layout.json").write_text(json.dumps(CHECKS, indent=1, default=str), encoding="utf-8")
failed = [c["name"] for c in CHECKS if not c["ok"]]
print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} passed", failed)
sys.exit(1 if failed else 0)
