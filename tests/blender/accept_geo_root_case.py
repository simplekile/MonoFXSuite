"""New geometry roots are /geo; an asset published as /Geo stays /Geo in model, rig and anim. Needs Blender.

blender -b --factory-startup --python-exit-code 1 --python tests/blender/accept_geo_root_case.py -- <out_dir>
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import bpy
from pxr import Sdf

SUITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SUITE / "tools/fx/monofx_pipeline_blender"))

import monofx_pipeline_blender as addon  # noqa: E402
from monofx_pipeline_blender import asset_hierarchy, config, rig_adapter, rig_publish  # noqa: E402
from monofx_pipeline_blender.anim_usd_cache_exporter import UsdAnimCacheExportSession  # noqa: E402
from monofx_pipeline_blender.preset import load_preset_from_json  # noqa: E402

assert Path(addon.__file__).resolve().is_relative_to(SUITE)

OUT = Path(sys.argv[sys.argv.index("--") + 1])
FAILED: list[str] = []


def check(name: str, ok, detail: object = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        FAILED.append(name)


def asset(name: str) -> Path:
    return OUT / "proj/01_assets/_characters" / name


def tops(path: Path) -> list[str]:
    layer = Sdf.Layer.FindOrOpen(str(path))
    layer.Reload(force=True)
    return [p.name for p in layer.rootPrims if not p.name.startswith("_")]


def mesh_under(parent, name: str, coll) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, mesh)
    obj.parent = parent
    coll.objects.link(obj)
    return obj


def model_scene(name: str, root: str) -> tuple:
    """A UV work file of the asset; ``root`` "" lets the character preset make the hierarchy."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    coll = bpy.data.collections.new(f"Geo_{name}")
    bpy.context.scene.collection.children.link(coll)
    if root:
        coll.objects.link(bpy.data.objects.new(root, None))
    h = asset_hierarchy.ensure_hierarchy_from_preset(
        asset_slug=name, preset=load_preset_from_json(config.DEFAULT_PRESET_JSON), collection=None)
    body = next(o for o in coll.all_objects if o.name.casefold() == "body_grp")
    mesh_under(body, "geo_Body", coll)
    work = asset(name) / "01_modelling/03_uv/blender/work" / f"{name}_uv_v001.blend"
    work.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(work))
    return coll, h


def publish_model(name: str, version: int) -> tuple[bool, Path]:
    props = bpy.context.scene.monofx_pipeline_blender_props
    props.geo_usd_version_mode = "NEXT"
    bpy.context.view_layer.objects.active = next(o for o in bpy.data.objects if o.name.startswith("geo_Body"))
    bpy.context.view_layer.objects.active.select_set(True)
    try:
        ok = bpy.ops.wm.mono_fx_usd_publish() == {"FINISHED"}
    except RuntimeError as exc:  # an operator's ERROR report raises in a script
        print("   ", str(exc).strip())
        ok = False
    return ok, asset(name) / f"01_modelling/03_uv/publish/v{version:03d}"


def rig_scene(name: str, root: str) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    pub = bpy.data.collections.new(f"{name.upper()}_RIG_PUBLISH")
    bpy.context.scene.collection.children.link(pub)
    arm = bpy.data.objects.new("Armature", bpy.data.armatures.new("Armature"))
    pub.objects.link(arm)
    geo = bpy.data.objects.new(root, None)
    pub.objects.link(geo)
    mesh_under(geo, "geo_Body", pub).modifiers.new("Armature", "ARMATURE").object = arm
    work = asset(name) / "02_rigging/02_build_rig/blender/work" / f"{name}_rig_v001.blend"
    work.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(work))


def anim(name: str, rig: Path, override: str = "") -> tuple[str, list[str]]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.collection.children.link(bpy.data.collections.new("Characters"))
    vl = bpy.context.view_layer
    vl.active_layer_collection = vl.layer_collection.children["Characters"]
    coll = rig_adapter._override_for_ref(rig_adapter.create_file_reference(str(rig), name))
    out = OUT / f"anim_{name}_{override or 'plain'}.usd"
    session = UsdAnimCacheExportSession(
        bpy.context, str(out), frame_start=1, frame_end=2, fps=24.0, root_prim_override=override,
        mesh_objects=[o for o in coll.all_objects if o.type == "MESH"], export_camera=False, write_publish_meta=False)
    err = session.begin()
    while not err and not session.done:
        err = session.step(units_per_tick=8)
    session.finish()
    return err or "", tops(out) if out.exists() else []


if OUT.exists():
    shutil.rmtree(OUT)
addon.register()

# a new asset: the preset's hierarchy is /geo from model to anim
coll, h = model_scene("char_New", "")
check("new hierarchy root is geo", h.geo_container.name == "geo", h.geo_container.name)
ok, folder = publish_model("char_New", 1)
files = list(folder.glob("*.usd"))
check("new asset publishes /geo", ok and [tops(f) for f in files] == [["geo"]], [tops(f) for f in files])
rig_scene("char_New", "geo")
ok, msg = rig_publish.publish_rig(bpy.context)
check("its rig publishes", ok, msg)
RIG = "02_rigging/02_build_rig/publish/v001/{0}_rig_publish.blend"
err, names = anim("char_New", asset("char_New") / RIG.format("char_New"))
check("its anim is /geo", not err and names == ["geo"], (err, names))

# an asset from before: /Geo stays, nothing is renamed and no second root is made
coll, h = model_scene("char_Old", "Geo")
roots = [o.name for o in coll.all_objects if o.parent is None]
check("an existing Geo is found and kept", h.geo_container.name == "Geo" and roots == ["Geo"], roots)
ok, folder = publish_model("char_Old", 1)
check("older asset publishes /Geo", ok and [tops(f) for f in folder.glob("*.usd")] == [["Geo"]])
h = asset_hierarchy.get_asset_hierarchy_from_collection(bpy.data.collections["Geo_char_Old"])
h.geo_container.name = "geo"
ok, folder = publish_model("char_Old", 2)
check("a model that changes the case is refused, no file", not ok and not folder.exists(), folder)
rig_scene("char_Old", "geo")
plan = rig_publish.plan_rig_publish(bpy.context)
check("a rig that changes the case is refused", not plan.ok and "'Geo'" in plan.error, plan.error)

# a rig published before this check (or by hand) with the other case
bad = asset("char_Old") / RIG.format("char_Old")
bad.parent.mkdir(parents=True)
bpy.ops.wm.save_as_mainfile(filepath=str(bad))
err, names = anim("char_Old", bad)
check("its anim is refused, no file", "'Geo'" in err and not names, (err, names))
err, names = anim("char_Old", bad, "Geo")
check("Root Prim gives the published name", not err and names == ["Geo"], (err, names))

print("FAILED: " + ", ".join(FAILED) if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
