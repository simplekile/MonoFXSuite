"""The loader reads /geo (new publishes) and /Geo (older ones): hair driver hidden, hand off's default prim.

hython tests/houdini/anim_loader/accept_geo_case.py <out_dir> [<monofx_loader.hdalc of an older version>]

With an older HDA: a scene saved with it, on its default Hide Prims, opened with this one must hide what it hid.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

SUITE = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(SUITE), str(SUITE / "packages/monofx_pipeline_common/src")]

import hou  # noqa: E402
from pxr import Sdf, Usd, UsdGeom  # noqa: E402

from apps.houdini import anim_loader_adapter as ad  # noqa: E402
from tools.fx.anim_loader import build_hda, config, logic  # noqa: E402
from tools.fx.anim_loader.dev import fake_usd as fu  # noqa: E402

OUT = Path(sys.argv[1])
OLD_HDA = sys.argv[2] if len(sys.argv) > 2 else ""
PROJECT = OUT / "project"
FAILED: list[str] = []
DRIVER = {"char_Old": "Geo/Groom_grp/HairDriver_grp", "char_New": "geo/groom_grp/HairDriver_grp"}


def check(name: str, ok, detail="") -> None:
    print("PASS" if ok else "FAIL", name, "" if ok else detail, flush=True)
    if not ok:
        FAILED.append(name)


def lower(src: Path, dst: Path) -> None:
    """The same publish as a model made from the character preset names it: /geo/groom_grp."""
    a = Sdf.Layer.FindOrOpen(str(src))
    b = Sdf.Layer.CreateNew(str(dst))
    Sdf.CopySpec(a, "/Geo", b, "/geo")
    edit = Sdf.BatchNamespaceEdit()
    edit.Add(Sdf.NamespaceEdit.Rename("/geo/Groom_grp", "groom_grp"))
    assert b.Apply(edit)
    for key in ("timeCodesPerSecond", "framesPerSecond", "startTimeCode", "endTimeCode", "metersPerUnit", "upAxis"):
        if a.pseudoRoot.HasInfo(key):
            b.pseudoRoot.SetInfo(key, a.pseudoRoot.GetInfo(key))
    b.defaultPrim = "geo"
    b.Save()


def hidden(node, path: str) -> bool:
    prim = node.stage().GetPrimAtPath(path)
    assert prim, path
    return UsdGeom.Imageable(prim).ComputeVisibility(Usd.TimeCode(hou.frame())) == UsdGeom.Tokens.invisible


def loaders(net) -> dict:
    version = logic.anim_publish_dir(PROJECT, "sh900") / "v001"
    return {logic.instance_name(o.file): ad.create_loader(net, str(PROJECT), "sh900", "v001", o)
            for o in logic.read_outputs(version)}


def check_scene(nodes: dict, word: str, names) -> None:
    for name in names:
        node, driver = nodes[name], DRIVER[name]
        root = f"/{name}/{driver}"
        check(f"{word}: {name} hair driver hidden", hidden(node, root))
        check(f"{word}: {name} body shown", not hidden(node, f"/{name}/{driver.split('/')[0]}/Base_grp/Body_grp/Geo_Body"))


if OUT.exists():
    shutil.rmtree(OUT)
anim = logic.anim_publish_dir(PROJECT, "sh900") / "v001"
anim.mkdir(parents=True)
fu.write_anim_geo(anim / "geo_char_Old.usd", 24, range(1, 4), 0.0, 0.0)
lower(anim / "geo_char_Old.usd", anim / "geo_char_New.usd")
lib = build_hda.build(str(OUT / "monofx_loader.hdalc"))

if OLD_HDA:
    hou.hda.installFile(OLD_HDA)
    hou.setFrame(2)
    old = loaders(hou.node("/stage"))
    check_scene(old, "older HDA", ["char_Old"])
    hou.hipFile.save(str(OUT / "old.hip"))
    hou.hda.uninstallFile(OLD_HDA)
    hou.hipFile.load(str(OUT / "old.hip"), suppress_save_prompt=True, ignore_load_warnings=True)
    hou.hda.installFile(lib)
    nodes = {n.evalParm(config.P_INSTANCE): n for n in ad.find_loaders()}
    for n in nodes.values():
        check(f"saved scene runs the new HDA: {n.name()}",
              Path(n.type().definition().libraryFilePath()) == Path(lib), n.type().definition().libraryFilePath())
    check_scene(nodes, "saved scene", list(DRIVER))
    hou.hipFile.clear(suppress_save_prompt=True)

hou.hda.installFile(lib)
hou.setFrame(2)
nodes = loaders(hou.node("/stage"))
check_scene(nodes, "new scene", list(DRIVER))
for name, node in nodes.items():
    node.parm(config.P_USE_PRIM).set(0)
    ad.refresh(node)
    top = DRIVER[name].split("/")[0]
    check(f"Prim Name off: {name} hair driver hidden", hidden(node, "/" + DRIVER[name]))
    ad.handoff([node.path()], str(OUT / "handoff"))
    layer = Sdf.Layer.FindOrOpen(str(OUT / "handoff" / logic.handoff_name(name) / f"{name}.usd"))
    check(f"hand off: {name} default prim {top}", layer.defaultPrim == top, layer.defaultPrim)

print("FAILED: " + ", ".join(FAILED) if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
