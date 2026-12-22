"""The cloth cache still drives the garment after a Merge, a Graft Stages and a USD ROP below the loader.

hython tests/houdini/anim_loader/accept_cloth_graft.py <fake_project> <out_dir> [<checkout whose HDA to test>]

The garment's points at each node are compared with the cloth file of that frame, never with another node: the
points at the loader itself were always right. Before `cloth_unanimate` a Merge put the anim's points and the clip
metadata into one layer, where a time sample beats a clip: the garment went back to the anim, with no error.

The fake project is copied to <out_dir>. Its anim gets what a real one can hold on the garment and the cache does not
(an animated visibility and primvar); its cloth gets a primvar the anim holds as a plain value.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import sys
import traceback
from pathlib import Path

SUITE = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else Path(__file__).resolve().parents[3]
sys.path[:0] = [str(SUITE), str(SUITE / "packages/monofx_pipeline_common/src")]

import hou  # noqa: E402
import numpy as np  # noqa: E402
from pxr import Sdf, Usd, UsdGeom  # noqa: E402

from apps.houdini import anim_loader_adapter as ad  # noqa: E402
from tools.fx.anim_loader import config  # noqa: E402

SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])
INST = "char_Robot_2"  # the fake shot's instance with a cloth cache
DRESS = "/Geo/Outfit_grp/Costume_grp/Geo_Dress"
BODY = "/Geo/Base_grp/Body_grp/Geo_Body"
FRAMES = (1, 12, 24)
CHECKS: list[dict] = []


def check(name, ok, detail=None):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name, "" if detail is None else detail, flush=True)


def project(name: str) -> Path:
    root = OUT / name
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(SRC, root)
    return root


def rewrite(path: str, edit) -> None:
    stage = Usd.Stage.Open(path)
    edit(stage)
    stage.GetRootLayer().Export(path + ".tmp.usd")
    del stage
    os.replace(path + ".tmp.usd", path)


def fresh_scene() -> None:
    """An empty scene (load_shot leaves out what the scene has loaded already) on this checkout's loader, not an
    installed one: clearing the scene drops the preferred definition, so it is set again after it."""
    hou.hipFile.clear(suppress_save_prompt=True)
    for name in (config.HDA_FILE, config.OLD_FILE):
        path = str(SUITE / "otls" / name)
        hou.hda.installFile(path)
        for d in hou.hda.definitionsInFile(path):
            d.setIsPreferred(True)


def cloth_files(root: Path) -> list[str]:
    return sorted(glob.glob(str(root / f"02_shots/sh900/02_fx/cloth/publish/v001/{INST}/*.usd")))


def frame_of(path: str) -> int:
    return int(re.search(r"\.(\d+)\.usd$", path).group(1))


def sampled_project() -> Path:
    """The cache as clips (a time sample a file), beside what only the anim holds on the garment."""
    root = project("sampled")

    def anim(stage):
        prim = stage.GetPrimAtPath(DRESS)
        vis = UsdGeom.Imageable(prim).CreateVisibilityAttr()
        vis.Set("inherited", 1)
        vis.Set("invisible", 20)
        own = UsdGeom.PrimvarsAPI(prim).CreatePrimvar("animOnly", Sdf.ValueTypeNames.Float)
        own.Set(1.0, 1)
        own.Set(24.0, 24)
        UsdGeom.PrimvarsAPI(prim).CreatePrimvar("wet", Sdf.ValueTypeNames.Float).Set(-1.0)

    rewrite(str(root / f"02_shots/sh900/01_anim/publish/v002/geo_{INST}.usd"), anim)
    for path in cloth_files(root):
        f = frame_of(path)
        rewrite(path, lambda st: UsdGeom.PrimvarsAPI(st.GetPrimAtPath(DRESS)).CreatePrimvar(
            "wet", Sdf.ValueTypeNames.Float).Set(float(f), f))
    return root


def static_project() -> Path:
    """The cache without time samples: the loader reads it as a Sublayer of the $F path."""
    root = project("static")
    for path in cloth_files(root):
        def still(stage):
            attr = stage.GetPrimAtPath(DRESS).GetAttribute("points")
            value = attr.Get(frame_of(path))
            attr.Clear()
            attr.Set(value)
        rewrite(path, still)
    return root


def file_points(path, prim, f):
    stage = Usd.Stage.Open(str(path))
    return np.array(UsdGeom.PointBased(stage.GetPrimAtPath(prim)).GetPointsAttr().Get(f), np.float32)


def stage_points(stage, prim, f):
    p = stage.GetPrimAtPath(prim) if stage is not None else None
    pts = UsdGeom.PointBased(p).GetPointsAttr().Get(f) if p else None
    return None if pts is None else np.array(pts, np.float32)


def gap(a, b):
    """The largest distance between two point arrays; None when they cannot be compared."""
    if a is None or b is None or a.shape != b.shape:
        return None
    return round(float(np.abs(a - b).max()), 6)


def same(gaps) -> bool:
    return all(g is not None and g < 1e-5 for g in gaps)


def holders(stage, path):
    """What each layer of the stack holds for the garment's points: the evidence of who wins."""
    out = []
    for layer in stage.GetLayerStack(True):
        what = []
        if layer.GetNumTimeSamplesForPath(path + ".points"):
            what.append(f"{layer.GetNumTimeSamplesForPath(path + '.points')} samples")
        p = Sdf.Path(path)
        while p != Sdf.Path.absoluteRootPath:
            spec = layer.GetPrimAtPath(p)
            if spec is not None and spec.HasInfo("clips"):
                what.append("clips " + "/".join(spec.GetInfo("clips").keys()) + f" on {p}")
            p = p.GetParentPath()
        if what:
            out.append(what)
    return out


class Shot:
    def __init__(self, root: Path, net_name: str):
        fresh_scene()
        self.net = hou.node("/obj").createNode("lopnet", net_name)
        ad.load_shot(self.net, str(root), "sh900", "v002")
        loaders = [n for n in ad.find_loaders(self.net) if n.evalParm(config.P_GEO_CAM) == 0]
        self.loader = next(n for n in loaders if n.evalParm(config.P_INSTANCE) == INST)
        self.others = [n for n in loaders if n is not self.loader]
        self.cloth = {frame_of(p): p for p in cloth_files(root)}
        self.anim = root / f"02_shots/sh900/01_anim/publish/v002/geo_{INST}.usd"
        self.mode = self.loader.evalParm(config.P_FX["cloth"]["mode"])
        used = Path(self.loader.type().definition().libraryFilePath()).resolve()
        check(f"{net_name}: the HDA tested is this checkout's", used == (SUITE / "otls" / config.HDA_FILE).resolve(), used)

    def below(self, loader, tag=""):
        """The shot layout's own nodes: merge_actors, then graft_anim with input 0 empty."""
        merge = self.net.createNode("merge", "actors" + tag)
        for i, n in enumerate([self.others[0], loader]):
            merge.setInput(i, n)
        graft = self.net.createNode("graftstages", "graft_anim" + tag)
        graft.setInput(1, merge)
        return merge, graft

    def cloth_gaps(self, node, prim, frames=FRAMES):
        out = []
        for f in frames:
            hou.setFrame(f)
            out.append(gap(stage_points(node.stage(), prim, f), file_points(self.cloth[f], DRESS, f)))
        return out

    def anim_gaps(self, node, prim, src, frames=FRAMES):
        out = []
        for f in frames:
            hou.setFrame(f)
            out.append(gap(stage_points(node.stage(), prim, f), file_points(self.anim, src, f)))
        return out


def drawn(node, tail):
    """The instance's prim on a node's stage, wherever a graft put it."""
    return next((p.GetPath().pathString for p in node.stage().TraverseAll()
                 if p.GetPath().pathString.endswith(f"/{INST}{tail}")), f"/{INST}{tail}")


def write_usd(node, name):
    rop = node.parent().createNode("usd_rop", name)
    rop.setInput(0, node)
    path = OUT / f"{name}.usd"
    rop.parm("lopoutput").set(str(path).replace("\\", "/"))
    rop.parm("execute").pressButton()
    return path


def sampled():
    s = Shot(sampled_project(), "sampled")
    check("cloth: the cache loads through clips", s.mode == config.FX_MODE_CLIP, s.mode)
    away = [gap(file_points(s.cloth[f], DRESS, f), file_points(s.anim, DRESS, f)) for f in FRAMES]
    check("cloth: the cache differs from the anim (the test can fail)", all(g and g > 1e-3 for g in away), away)
    merge, graft = s.below(s.loader)
    one = s.net.createNode("merge", "one_input")
    one.setInput(0, s.loader)
    nodes = {"the loader": s.loader, "a Merge": merge, "a Merge of one": one, "a Graft Stages": graft}
    for label, node in nodes.items():
        prim = drawn(node, DRESS)
        gaps = s.cloth_gaps(node, prim)
        check(f"cloth: the garment is the cache at {label}", same(gaps), {"to cache": gaps, "to anim": s.anim_gaps(
            node, prim, DRESS), "who holds it": holders(node.stage(), prim)})
        body = s.anim_gaps(node, drawn(node, BODY), BODY)
        check(f"anim: the body is the anim at {label}", same(body), body)

    hou.setFrame(12)
    half = (file_points(s.cloth[12], DRESS, 12) + file_points(s.cloth[13], DRESS, 13)) / 2
    for label, node in nodes.items():
        g = gap(stage_points(node.stage(), drawn(node, DRESS), 12.5), half)
        check(f"cloth: motion blur (frame 12.5) at {label}", g is not None and g < 1e-4, g)

    prim = graft.stage().GetPrimAtPath(drawn(graft, DRESS))
    wet = [prim.GetAttribute("primvars:wet").Get(f) for f in FRAMES]
    check("cloth: a value the cache animates and the anim holds plain follows the cache", wet == [1.0, 12.0, 24.0], wet)
    own = [prim.GetAttribute("primvars:animOnly").Get(f) for f in (1, 24)]
    check("anim: a primvar the cache lacks keeps its animation", own == [1.0, 24.0], own)
    vis = [prim.GetAttribute("visibility").Get(f) for f in (1, 24)]
    check("anim: an animated visibility on the garment stays", vis == ["inherited", "invisible"], vis)
    counts = UsdGeom.Mesh(prim).GetFaceVertexCountsAttr().Get()
    check("anim: the garment keeps its topology", counts is not None and len(counts) == 29 * 29, counts and len(counts))

    for label, node in (("the loader", s.loader), ("a Graft Stages", graft)):
        hou.setFrame(12)
        path = write_usd(node, "written_" + label.split()[-1].lower())
        stage = Usd.Stage.Open(str(path))
        gaps = [gap(stage_points(stage, drawn(node, DRESS), f), file_points(s.cloth[f], DRESS, f)) for f in FRAMES]
        check(f"cloth: the garment is the cache in the USD written from {label}", same(gaps), gaps)

    s.loader.parm(config.P_ENABLE["cloth"]).set(0)
    ad.cb_parm_changed({"node": s.loader, "parm": s.loader.parm(config.P_ENABLE["cloth"]), "parm_name":
                        config.P_ENABLE["cloth"]})
    off = s.anim_gaps(graft, drawn(graft, DRESS), DRESS)
    check("cloth off: the garment is the anim after a Graft Stages", same(off), off)
    s.loader.parm(config.P_ENABLE["cloth"]).set(1)
    ad.refresh(s.loader)

    s.loader.parm(config.P_USE_PRIM).set(0)  # the publish's own root prims, no /<instance>
    alone = s.net.createNode("merge", "no_prim_name")
    alone.setInput(0, s.loader)
    gaps = s.cloth_gaps(alone, DRESS)
    check("cloth: with Prim Name off, the same after a Merge", same(gaps), gaps)
    s.loader.parm(config.P_USE_PRIM).set(1)

    name = s.loader.name()
    ad.bake_loaders([s.loader.path()])
    baked = s.net.node(name)
    gaps = s.cloth_gaps(graft, drawn(graft, DRESS))
    check("cloth: a baked loader, the same after a Graft Stages", ad._is_baked(baked) and same(gaps), gaps)


def static():
    s = Shot(static_project(), "static")
    check("cloth without time samples: loads as a sublayer", s.mode == config.FX_MODE_SUBLAYER, s.mode)
    merge, graft = s.below(s.loader)
    for label, node in (("the loader", s.loader), ("a Merge", merge), ("a Graft Stages", graft)):
        gaps = s.cloth_gaps(node, drawn(node, DRESS))
        check(f"cloth without time samples: the garment is the cache at {label}", same(gaps), gaps)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for part in (sampled, static):
        try:
            part()
        except Exception:
            check(f"{part.__name__}: no exception", False, traceback.format_exc())


main()
(OUT / "accept_cloth_graft.json").write_text(json.dumps(CHECKS, indent=1, default=str), encoding="utf-8")
failed = [c["name"] for c in CHECKS if not c["ok"]]
print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} passed", failed)
sys.exit(1 if failed else 0)
