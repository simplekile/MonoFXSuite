"""A lookdev whose meshes sit behind a payload or a reference is the asset: the UV publish is not loaded beside it.

hython tests/houdini/anim_loader/accept_payload_asset.py <out_dir> [<checkout to test>]

Component Builder writes such an asset: the publish file holds the root prim and a payload, the payload references
the materials and, in a variant, the geometry. The loader asked only the file's sublayers for meshes, found none and
loaded the UV publish as well: every mesh was there twice. Lookdevs that hold no geometry must still get the UV's.
"""

from __future__ import annotations

import json
import shutil
import sys
import traceback
from pathlib import Path

SUITE = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path(__file__).resolve().parents[3]
sys.path[:0] = [str(SUITE), str(SUITE / "packages/monofx_pipeline_common/src")]

import hou  # noqa: E402
from pxr import Sdf, Usd, UsdGeom, UsdShade  # noqa: E402

from apps.houdini import anim_loader_adapter as ad  # noqa: E402
from tools.fx.anim_loader import config, logic  # noqa: E402

OUT = Path(sys.argv[1])
ROOT = OUT / "project"
CHECKS: list[dict] = []
UV_MESHES = 3


def check(name, ok, detail=None):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name, "" if detail is None else detail, flush=True)


def new_stage(path: Path, default: str = "") -> Usd.Stage:
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    if default:
        stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/" + default).GetPrim())
    return stage


def quad(stage, path: str) -> None:
    mesh = UsdGeom.Mesh.Define(stage, path)
    mesh.CreateFaceVertexCountsAttr([4])
    mesh.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    mesh.CreatePointsAttr([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])


def uv(asset: str) -> None:
    stage = new_stage(ROOT / f"01_assets/_props/{asset}/01_modelling/03_uv/publish/v001/{asset}_uv_publish.usd", "Geo")
    for i in range(UV_MESHES):
        quad(stage, f"/Geo/Body_grp/Geo_Part{i}")
    stage.GetRootLayer().Save()


def look_dir(asset: str) -> Path:
    return ROOT / f"01_assets/_props/{asset}/05_lookdev/publish/v001"


def component(asset: str) -> None:
    """As Component Output writes it: <root> payload -> payload.usd -> mtl.usd and, per geo variant, geo.usd."""
    folder = look_dir(asset)
    for variant, n in (("high", 2), ("low", 1)):
        geo = new_stage(folder / f"geo_{variant}.usd", asset)
        for purpose in ("render", "proxy"):
            UsdGeom.Scope.Define(geo, f"/{asset}/geo")
            scope = UsdGeom.Scope.Define(geo, f"/{asset}/geo/{purpose}")
            scope.CreatePurposeAttr(purpose)
            for i in range(n):
                quad(geo, f"/{asset}/geo/{purpose}/part{i}")
        geo.GetRootLayer().Save()
    mtl = new_stage(folder / "mtl.usd", asset)
    UsdShade.Material.Define(mtl, f"/{asset}/mtl/metal")
    mtl.GetRootLayer().Save()
    pay = new_stage(folder / "payload.usd", asset)
    prim = pay.GetDefaultPrim()
    prim.GetReferences().AddReference("./mtl.usd")
    variants = prim.GetVariantSets().AddVariantSet("geo")
    for variant in ("high", "low"):
        variants.AddVariant(variant)
        variants.SetVariantSelection(variant)
        with variants.GetVariantEditContext():
            prim.GetReferences().AddReference(f"./geo_{variant}.usd")
    variants.SetVariantSelection("high")
    pay.GetRootLayer().Save()
    top = new_stage(folder / f"{asset}_lookdev_publish.usd", asset)
    top.GetDefaultPrim().GetPayloads().AddPayload("./payload.usd")
    top.GetRootLayer().Save()


def referenced(asset: str) -> None:
    """char_Mermaid V001's shape: the publish sublayers a layer whose prim references the geometry."""
    folder = look_dir(asset)
    geo = new_stage(folder / "geo.usd", asset)
    for i in range(2):
        quad(geo, f"/{asset}/part{i}")
    geo.GetRootLayer().Save()
    mid = new_stage(folder / "material.usd", asset)
    mid.GetDefaultPrim().GetReferences().AddReference("./geo.usd")
    mid.GetRootLayer().Save()
    top = Sdf.Layer.CreateNew(str(folder / f"{asset}_lookdev_publish.usd"))
    top.subLayerPaths = ["./material.usd"]
    top.Save()


def overrides(asset: str, payload: bool = False) -> None:
    """Helen's kind: only opinions on the UV model; with a payload that holds materials and no mesh."""
    folder = look_dir(asset)
    stage = new_stage(folder / f"{asset}_lookdev_publish.usd")
    if payload:
        mtl = new_stage(folder / "mtl.usd", "materials")
        UsdShade.Material.Define(mtl, "/materials/metal")
        mtl.GetRootLayer().Save()
        stage.DefinePrim("/materials").GetPayloads().AddPayload("./mtl.usd")
    else:
        UsdShade.Material.Define(stage, "/materials/metal")
    part = stage.OverridePrim("/Geo/Body_grp/Geo_Part0")
    part.CreateAttribute("subdivisionScheme", Sdf.ValueTypeNames.Token, False).Set("catmullClark")
    stage.GetRootLayer().Save()


def look_file(asset: str) -> str:
    return (look_dir(asset) / f"{asset}_lookdev_publish.usd").as_posix()


def meshes(node) -> list:
    return [p for p in node.stage().Traverse() if p.IsA(UsdGeom.Mesh)]


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    # asset -> (what writes its lookdev, the lookdev is the asset, meshes the loader must show)
    cases = {"prop_Lantern": (component, True, 4), "prop_Referenced": (referenced, True, 2),
             "prop_Override": (overrides, False, UV_MESHES),
             "prop_OverridePay": (lambda a: overrides(a, True), False, UV_MESHES)}
    for asset, (write, _, _) in cases.items():
        uv(asset)
        write(asset)
    (ROOT / "02_shots").mkdir(parents=True, exist_ok=True)
    for name in (config.HDA_FILE, config.OLD_FILE):
        hou.hda.installFile(str(SUITE / "otls" / name))
        for d in hou.hda.definitionsInFile(str(SUITE / "otls" / name)):
            d.setIsPreferred(True)
    net = hou.node("/stage")
    for asset, (_, complete, count) in cases.items():
        check(f"{asset}: the lookdev holds the geometry: {complete}",
              ad.lookdev_defines_geometry(look_file(asset)) == complete)
        node = net.createNode(config.HDA_TYPE, asset)
        ad.write_state(node, logic.initial_asset_state(ROOT, asset))
        ad.set_use_prim(node, True)
        ad.refresh(node)
        found = meshes(node)
        check(f"{asset}: each mesh once", len(found) == count, [p.GetPath().pathString for p in found])
        merge = net.createNode("merge", asset + "_merge")
        merge.setInput(0, node)
        check(f"{asset}: the same after a Merge", len(meshes(merge)) == count, len(meshes(merge)))
        schemes = {p.GetName(): UsdGeom.Mesh(p).GetSubdivisionSchemeAttr() for p in found}
        want = {n: "none" for n in schemes} if complete else {
            "Geo_Part0": "catmullClark", "Geo_Part1": "none", "Geo_Part2": "none"}
        got = {n: a.Get() if a.HasAuthoredValue() else "not authored" for n, a in schemes.items()}
        check(f"{asset}: no mesh left on USD's catmullClark fallback", got == want, got)
        check(f"{asset}: the inspector lists its meshes", len(ad.node_subd_plan(node)[0]) == count,
              list(ad.node_subd_plan(node)[0]))
    shown = ad.show_opinions(look_file("prop_Lantern"))
    check("prop_Lantern: the inspector reads the proxy and render purposes",
          [shown.get(f"prop_Lantern/geo/{p}", {}).get("purpose") for p in ("render", "proxy")] == ["render", "proxy"],
          shown)


try:
    main()
except Exception:
    check("no exception", False, traceback.format_exc())
(OUT / "accept_payload_asset.json").write_text(json.dumps(CHECKS, indent=1, default=str), encoding="utf-8")
failed = [c["name"] for c in CHECKS if not c["ok"]]
print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} passed", failed)
sys.exit(1 if failed else 0)
