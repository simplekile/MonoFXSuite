"""Import MONO hair rig + the anim cache's per-point groom_id (grooming v0.4 W4b). Needs Blender 5.2.

blender -b --factory-startup --python-exit-code 1 --python tests/blender/accept_hair_rig_import.py -- <out_dir>

Inputs are spike S-SKEL's exports (``t133_s_skel``, read-only; S-UV's ``t130_s_uv`` mesh), written by
Houdini 22, plus ``<out_dir>/inputs/hair_rig_jointscaled.fbx``: the S-SKEL test rig written with Remove
Scaling from Joint Transforms off (``inputs/make_jointscaled.py`` in the sandbox; the spike's own bad file
was overwritten; its ``*_nojointscale.fbx`` variants are the GOOD setting). Every file this writes goes
under <out_dir>. Distances are in cm against Houdini's
own rig (``houdini.json``, metres, Y up); limits are plan section 7 item 6 / S-SKEL's, never loosened.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from pxr import Usd, UsdGeom

SUITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SUITE / "tools/fx/monofx_pipeline_blender"))
sys.path.insert(0, str(SUITE))

import monofx_pipeline_blender  # noqa: E402
from monofx_pipeline_blender import hair_rig_import  # noqa: E402
from monofx_pipeline_blender.anim_usd_cache_exporter import UsdAnimCacheExportSession  # noqa: E402
from tools.fx.grooming.logic import groom_id_cell  # noqa: E402

assert Path(monofx_pipeline_blender.__file__).resolve().is_relative_to(SUITE)

OUT = Path(sys.argv[sys.argv.index("--") + 1])
SANDBOX = Path("E:/01 Dev/sandbox/claude/grooming/tests")
SKEL = SANDBOX / "t133_s_skel"
UV_FBX = SANDBOX / "t130_s_uv/out/rig_cu.fbx"
HEAD_LIMIT = TAIL_LIMIT = REST_LIMIT = 0.001
WEIGHT_LIMIT = 1e-4
POSE_LIMIT = 0.01
FAILED: list[str] = []
NUMBERS: dict = {}


def check(name: str, ok: bool, detail: object = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail != "" else ""))
    if not ok:
        FAILED.append(name)


def fresh() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    monofx_pipeline_blender.register()


def h2b(p) -> Vector:
    """Houdini (Y up) to Blender (Z up)."""
    return Vector((p[0], -p[2], p[1]))


def is_end(name: str) -> bool:
    return re.search(r"_end\.[lrx]$", name) is not None


def expected_tail(joints: dict, name: str):
    m = re.match(r"^(c_)?(.+)_(\d\d)\.([lrx])$", name)
    if not m:
        return None
    pre, base, nn, side = m.groups()
    nxt = f"{pre or ''}{base}_{int(nn) + 1:02d}.{side}"
    if nxt in joints:
        return joints[nxt]["P"]
    return joints[f"{base}_end.{side}"]["P"]


def hair_mesh():
    return next(o for o in bpy.context.scene.objects if o.type == "MESH" and not o.name.startswith("MFX_"))


def world_points(obj) -> np.ndarray:
    bpy.context.view_layer.update()
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mw = ev.matrix_world
    return np.array([mw @ v.co for v in ev.data.vertices])


def worst_cm(a, b) -> float:
    return float(np.linalg.norm(np.asarray(a) - np.asarray(b), axis=1).max() * 100.0)


def weights_of(obj) -> list[dict]:
    names = {g.index: g.name for g in obj.vertex_groups}
    return [{names[g.group]: g.weight for g in v.groups if g.weight > 0} for v in obj.data.vertices]


def compare_rig(label: str, truth: dict, arm_name: str) -> None:
    joints = {j["name"]: j for j in truth["joints"]}
    expected = [n for n in joints if not is_end(n)]
    arm = bpy.data.objects[arm_name]
    bones = arm.data.bones
    check(f"{label}: names exact", sorted(b.name for b in bones) == sorted(expected),
          f"{sum(n in bones for n in expected)}/{len(expected)}, {len(bones)} bones")
    check(f"{label}: no end bones", not any(is_end(b.name) for b in bones))
    loc, rot, scale = arm.matrix_world.decompose()
    check(f"{label}: armature object at scale 1, no rotation",
          max(abs(s - 1) for s in scale) < 1e-6 and rot.angle < 1e-6, (tuple(scale), rot.angle))
    parents = sum(1 for n in expected if (bones[n].parent.name if bones[n].parent else None) == joints[n]["parent"])
    check(f"{label}: parents", parents == len(expected), f"{parents}/{len(expected)}")
    mw = arm.matrix_world
    head = max((mw @ bones[n].head_local - h2b(joints[n]["P"])).length * 100 for n in expected)
    tails = [(mw @ bones[n].tail_local - h2b(t)).length * 100
             for n in expected if (t := expected_tail(joints, n)) is not None]
    mesh = hair_mesh()
    arm.data.pose_position = "REST"
    rest = worst_cm(world_points(mesh), [h2b(p) for p in truth["rest_points"]])
    arm.data.pose_position = "POSE"
    rest_posed_off = worst_cm(world_points(mesh), [h2b(p) for p in truth["rest_points"]])
    wd = 0.0
    for a, b in zip(truth["weights"], weights_of(mesh)):
        for k in set(a) | set(b):
            wd = max(wd, abs(a.get(k, 0.0) - b.get(k, 0.0)))
    cons = sum(1 for n in expected if not n.startswith("c_") and any(
        c.type == "COPY_TRANSFORMS" and c.subtarget == "c_" + n for c in arm.pose.bones[n].constraints))
    deform = [n for n in expected if not n.startswith("c_")]
    check(f"{label}: every deform bone copies its control", cons == len(deform), f"{cons}/{len(deform)}")
    check(f"{label}: controls do not deform", not any(b.use_deform for b in bones if b.name.startswith("c_")))
    check(f"{label}: controls have a shape",
          all(arm.pose.bones[n].custom_shape for n in expected if n.startswith("c_")))
    for name, deg in truth["info"]["pose"].items():
        pb = arm.pose.bones[name]
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (math.radians(deg), 0.0, 0.0)
    posed = worst_cm(world_points(mesh), [h2b(p) for p in truth["posed_points_houdini"]])
    for name in truth["info"]["pose"]:
        arm.pose.bones[name].rotation_euler = (0.0, 0.0, 0.0)
    numbers = {"bones": len(bones), "head_cm": head, "tail_cm": max(tails), "tails": len(tails),
               "weights": wd, "rest_cm": rest, "rest_with_constraints_cm": rest_posed_off, "posed_cm": posed}
    NUMBERS[label] = numbers
    check(f"{label}: heads <= {HEAD_LIMIT} cm", head <= HEAD_LIMIT, f"{head:.2e}")
    check(f"{label}: tails <= {TAIL_LIMIT} cm", max(tails) <= TAIL_LIMIT, f"{max(tails):.2e} of {len(tails)}")
    check(f"{label}: weights <= {WEIGHT_LIMIT}", wd <= WEIGHT_LIMIT, f"{wd:.2e}")
    check(f"{label}: rest points <= {REST_LIMIT} cm", rest <= REST_LIMIT, f"{rest:.2e}")
    check(f"{label}: rest with constraints <= {REST_LIMIT} cm", rest_posed_off <= REST_LIMIT, f"{rest_posed_off:.2e}")
    check(f"{label}: posed against Houdini <= {POSE_LIMIT} cm", posed <= POSE_LIMIT, f"{posed:.2e}")


def import_file(path, **kw):
    return hair_rig_import.import_hair_rig(bpy.context, str(path), **kw)


# ---- 1. S-SKEL's exports: test rig and Helen, FBX and USD ---------------------------------------
for label, folder, name in (
    ("test fbx", "test", "hair_rig.fbx"),
    ("test usd", "test", "hair_rig_fixed.usda"),
    ("test fbx without Convert Units", "test", "hair_rig_noconvert.fbx"),
    ("helen fbx", "helen", "hair_rig.fbx"),
):
    fresh()
    truth = json.loads((SKEL / folder / "houdini.json").read_text())
    res = import_file(SKEL / folder / name)
    check(f"{label}: imports", res.ok, res.lines)
    if res.ok:
        compare_rig(label, truth, res.armature)
        if "without Convert Units" in label:
            check(f"{label}: says it scaled by 100", any("Convert Units" in s for s in res.lines), res.lines)

for label, bad_file, word in (
    ("fbx without Remove Scaling", OUT / "inputs/hair_rig_jointscaled.fbx", "Remove Scaling"),
    ("usd as Houdini writes it", SKEL / "test/hair_rig_houdini.usda", "bind"),
):
    fresh()
    check(f"{label}: input present", bad_file.is_file(), bad_file)
    res = import_file(bad_file)
    check(f"{label}: refused", not res.ok and any(word in s for s in res.lines), res.lines)
    check(f"{label}: scene left as it was", len(bpy.data.objects) == 0 and not bpy.data.armatures,
          [o.name for o in bpy.data.objects])


# ---- fixtures: S-SKEL's rig with the two UV maps ROP FBX writes, and a newer publish of it --------
FIXTURES = OUT / "fixtures"
V1 = FIXTURES / "v001/char_T_grooming_rig.fbx"
V2 = FIXTURES / "v002/char_T_grooming_rig.fbx"
GONE_BASE, DROPPED_BASE, MOVED_BASE, NEW_BASE = "hair_bang_06", "hair_back_01", "hair_bang_05", "hair_new_01"
MOVE = Vector((0.0, 0.0, 0.02))  # metres, world


def raw_import():
    fresh()
    bpy.ops.import_scene.fbx(filepath=str(SKEL / "test/hair_rig.fbx"), automatic_bone_orientation=False)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mesh = next(o for o in bpy.data.objects if o.type == "MESH")
    return arm, mesh


def add_uvs(mesh) -> None:
    """``groom_id`` first (render-active, as S-UV found), then ``uv``; one value per point."""
    gid = mesh.data.uv_layers.new(name="groom_id")
    tex = mesh.data.uv_layers.new(name="uv")
    from tools.fx.grooming.logic import groom_id_uv
    for loop in mesh.data.loops:
        i = loop.vertex_index
        gid_value = groom_id_uv(i // 192, (i % 8) / 8.0, 0.05 + 0.9 * ((i % 192) // 8) / 23.0)
        mesh.data.uv_layers["groom_id"].uv[loop.index].vector = gid_value
        mesh.data.uv_layers["uv"].uv[loop.index].vector = ((i % 8) / 8.0, ((i % 192) // 8) / 23.0)
    mesh.data.uv_layers["groom_id"].active_render = True
    del gid, tex


def export_fbx(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(path), add_leaf_bones=False, bake_anim=False,
                             object_types={"ARMATURE", "MESH"})


def edit_bones(arm):
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    return arm.data.edit_bones


arm, mesh = raw_import()
add_uvs(mesh)
export_fbx(V1)

arm, mesh = raw_import()
add_uvs(mesh)
mw_inv = arm.matrix_world.inverted()
offset = mw_inv.to_3x3() @ MOVE
eb = edit_bones(arm)
moved = [b.name for b in eb if MOVED_BASE in b.name]
for name in moved:
    eb[name].use_connect = False
for name in moved:
    eb[name].head = eb[name].head + offset
    eb[name].tail = eb[name].tail + offset
for name in [b.name for b in eb if DROPPED_BASE in b.name]:
    eb.remove(eb[name])
root = eb["c_hair_root.x"]
new = eb.new(f"c_{NEW_BASE}_01.x")
new.head, new.tail, new.parent = root.head, root.head + mw_inv.to_3x3() @ Vector((0, 0, 0.05)), root
twin = eb.new(f"{NEW_BASE}_01.x")
twin.head, twin.tail, twin.parent = new.head, new.tail, new
bpy.ops.object.mode_set(mode="OBJECT")
group_names = {g.index: g.name for g in mesh.vertex_groups}
moved_points = [v.index for v in mesh.data.vertices
                if any(MOVED_BASE in group_names[g.group] and g.weight > 0 for g in v.groups)]
mesh_offset = mesh.matrix_world.to_3x3().inverted() @ MOVE
for i in moved_points:
    mesh.data.vertices[i].co += mesh_offset
export_fbx(V2)
(V2.parent / "_grooming").mkdir(exist_ok=True)
(V2.parent / "_grooming/rig_map.json").write_text(json.dumps({"schema": 1, "chains": [{
    "gone": True, "names": {
        "controls": [f"c_{GONE_BASE}_{i:02d}.r" for i in range(1, 7)],
        "deform": [f"{GONE_BASE}_{i:02d}.r" for i in range(1, 7)],
        "end": f"{GONE_BASE}_end.r"}}]}), encoding="utf-8", newline="\n")


# ---- 2. the UV map and the head bone on a fresh import -------------------------------------------
fresh()
head_data = bpy.data.armatures.new("body")
body = bpy.data.objects.new("body_rig", head_data)
bpy.context.scene.collection.objects.link(body)
eb = edit_bones(body)
head = eb.new("head.x")
head.head, head.tail = (0.0, 0.0, 1.55), (0.0, 0.0, 1.75)
bpy.ops.object.mode_set(mode="OBJECT")
res = import_file(V1)
check("v001: imports", res.ok, res.lines)
arm = bpy.data.objects[res.armature]
mesh = hair_mesh()
render = [u.name for u in mesh.data.uv_layers if u.active_render]
check("v001: texturing map render-active", render == ["uv"], (render, [u.name for u in mesh.data.uv_layers]))
root_pb = arm.pose.bones["c_hair_root.x"]
con = [c for c in root_pb.constraints if c.type == "CHILD_OF"]
check("v001: root follows body_rig head.x", len(con) == 1 and con[0].target == body and con[0].subtarget == "head.x",
      [(c.target.name, c.subtarget) for c in con])
at_rest = world_points(mesh)
arm.data.pose_position = "REST"
bind = world_points(mesh)
arm.data.pose_position = "POSE"
check("v001: parenting to the head moves nothing at rest", worst_cm(at_rest, bind) <= REST_LIMIT,
      f"{worst_cm(at_rest, bind):.2e}")
body.pose.bones["head.x"].rotation_mode = "XYZ"
body.pose.bones["head.x"].rotation_euler = (math.radians(30), 0, 0)
turned = worst_cm(world_points(mesh), bind)
check("v001: the hair turns with the head", turned > 1.0, f"{turned:.2f} cm")
body.pose.bones["head.x"].rotation_euler = (0, 0, 0)

# the animator's keys and the rigger's own additions
controls = [f"c_{MOVED_BASE}_03.l", f"c_{DROPPED_BASE}_02.x", "c_hair_root.x"]
for frame, deg in ((1, 0.0), (10, 25.0)):
    for name in controls:
        pb = arm.pose.bones[name]
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (math.radians(deg), 0.0, 0.0)
        pb.keyframe_insert("rotation_euler", frame=frame)
own = arm.pose.bones[f"c_{MOVED_BASE}_01.l"].constraints.new("LIMIT_ROTATION")
own.name = "rigger limit"
eb = edit_bones(arm)
extra = eb.new("rigger_extra_01.l")
extra.parent = eb[f"c_{MOVED_BASE}_02.l"]
extra.head, extra.tail = extra.parent.head, extra.parent.tail
bpy.ops.object.mode_set(mode="OBJECT")


def keys():
    action = arm.animation_data.action
    out = []
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    out.append((fc.data_path, fc.array_index, tuple((k.co.x, k.co.y) for k in fc.keyframe_points)))
    return sorted(out)


keys_before = keys()
objects_before = sorted(o.name for o in bpy.context.scene.objects)
bpy.context.scene.frame_set(10)
head_before = (arm.matrix_world @ arm.data.bones[f"c_{MOVED_BASE}_01.l"].head_local).copy()
points_before = len(mesh.data.vertices)
weights_before = weights_of(mesh)
arm.data.pose_position = "REST"
rest_before = world_points(mesh)
arm.data.pose_position = "POSE"
mesh_name = mesh.name
arm_name = arm.name


# ---- 3. the newer publish over it ----------------------------------------------------------------
res = import_file(V2)
check("v002: updates", res.ok and res.updated, res.lines)
arm = bpy.data.objects[res.armature]
mesh = bpy.data.objects[mesh_name]
check("v002: same armature, same objects", res.armature == arm_name
      and sorted(o.name for o in bpy.context.scene.objects) == objects_before,
      (res.armature, sorted(o.name for o in bpy.context.scene.objects)))
check("v002: keys unchanged", keys() == keys_before, len(keys_before))
check("v002: keyed pose kept", abs(arm.pose.bones[controls[0]].rotation_euler.x - math.radians(25)) < 1e-6)
check("v002: the rigger's constraint kept",
      "rigger limit" in arm.pose.bones[f"c_{MOVED_BASE}_01.l"].constraints)
head_after = arm.matrix_world @ arm.data.bones[f"c_{MOVED_BASE}_01.l"].head_local
check("v002: moved chain took the new rest", ((head_after - head_before) - MOVE).length * 100 <= HEAD_LIMIT,
      f"{((head_after - head_before) - MOVE).length * 100:.2e}")
check("v002: new bones added and set up",
      f"{NEW_BASE}_01.x" in arm.data.bones and arm.data.bones[f"c_{NEW_BASE}_01.x"].parent.name == "c_hair_root.x"
      and any(c.type == "COPY_TRANSFORMS" for c in arm.pose.bones[f"{NEW_BASE}_01.x"].constraints))
check("v002: no constraint added twice", all(
    sum(c.type in {"COPY_TRANSFORMS", "CHILD_OF"} for c in pb.constraints) <= 1 for pb in arm.pose.bones))
dropped = [b.name for b in arm.data.bones if DROPPED_BASE in b.name]
check("v002: bones gone from the file are kept", len(dropped) == 12, len(dropped))
text = "\n".join(res.lines)
check("v002: gone bones reported", DROPPED_BASE in text and GONE_BASE in text, res.lines)
arm.data.pose_position = "REST"
rest_after = world_points(mesh)
arm.data.pose_position = "POSE"
moved_by = rest_after - rest_before
is_moved = np.zeros(len(moved_by), dtype=bool)
is_moved[moved_points] = True
off = max(np.abs(moved_by[is_moved] - np.array(MOVE)).max(), np.abs(moved_by[~is_moved]).max()) * 100
check("v002: mesh took the new points", len(mesh.data.vertices) == points_before and is_moved.any()
      and off <= REST_LIMIT, f"{off:.2e} cm, {int(is_moved.sum())} moved points")
# the dropped chain's own points have no bone in the newer file; every other weight is the same
weight_off = 0.0
for a, b in zip(weights_before, weights_of(mesh)):
    for key in set(a) | set(b):
        if DROPPED_BASE not in key:
            weight_off = max(weight_off, abs(a.get(key, 0.0) - b.get(key, 0.0)))
check("v002: weights the same", weight_off <= WEIGHT_LIMIT, f"{weight_off:.2e}")
check("v002: texturing map still render-active",
      [u.name for u in mesh.data.uv_layers if u.active_render] == ["uv"])
check("v002: the rigger's own bone is not reported gone", "rigger_extra" not in text, res.lines)
removed = hair_rig_import.remove_gone_chains(bpy.context, arm)
check("v002: Remove gone chains leaves the rigger's own bone", "rigger_extra_01.l" in arm.data.bones)
left = [b.name for b in arm.data.bones if DROPPED_BASE in b.name or GONE_BASE in b.name]
check("v002: Remove gone chains removes them and only them", not left and removed == 24
      and f"c_{MOVED_BASE}_01.l" in arm.data.bones, (removed, left))

# ---- 3b. the rigger's painted weights over a re-import (W8 L3) ------------------------------------
V_WEIGHTS = FIXTURES / "v003/char_T_grooming_rig.fbx"   # v001 with one point's weights changed by the publish
V_RENAMED = FIXTURES / "v004/char_T_grooming_rig.fbx"   # v001 after "Rename bones" on MOVED_BASE
V_POINTS = FIXTURES / "v005/char_T_grooming_rig.fbx"    # v001 with one point less
TAIL_BASE, POINT = "hair_tail_05", 40


def group_of(obj, point: int) -> str:
    return max(weights_of(obj)[point].items(), key=lambda kv: kv[1])[0]


def paint(obj, point: int) -> dict:
    """Half of the point's weight to another chain's bone, as a rigger would; the point's weights after."""
    main = group_of(obj, point)
    other = next(g.name for g in obj.vertex_groups if g.name != main and MOVED_BASE not in g.name)
    weight = weights_of(obj)[point][main]
    obj.vertex_groups[main].add([point], weight * 0.5, "REPLACE")
    obj.vertex_groups[other].add([point], weight * 0.5, "REPLACE")
    return weights_of(obj)[point]


def near(a: dict, b: dict) -> bool:
    return max(abs(a.get(k, 0.0) - b.get(k, 0.0)) for k in set(a) | set(b)) <= WEIGHT_LIMIT


arm, mesh = raw_import()
add_uvs(mesh)
changed = paint(mesh, POINT)
export_fbx(V_WEIGHTS)

arm, mesh = raw_import()
add_uvs(mesh)
renamed_from = sorted(b.name for b in arm.data.bones if MOVED_BASE in b.name and not is_end(b.name))
for bone_name in [b.name for b in arm.data.bones if MOVED_BASE in b.name]:
    arm.data.bones[bone_name].name = bone_name.replace(MOVED_BASE, TAIL_BASE)  # groups follow
moved_point = next(i for i, w in enumerate(weights_of(mesh)) if any(TAIL_BASE in k for k in w))
export_fbx(V_RENAMED)
(V_RENAMED.parent / "_grooming").mkdir(exist_ok=True)
side = renamed_from[0].rpartition(".")[2]
controls = [f"c_{TAIL_BASE}_{i:02d}.{side}" for i in range(1, 7)]
(V_RENAMED.parent / "_grooming/rig_map.json").write_text(json.dumps({"schema": 1, "chains": [], "locks": [{
    "renames": [[f"{MOVED_BASE}.{side}", f"{TAIL_BASE}.{side}", "v004"]],
    "names": {"controls": controls, "deform": [n[2:] for n in controls]}}]}), encoding="utf-8", newline="\n")

arm, mesh = raw_import()
add_uvs(mesh)
bm = bmesh.new()
bm.from_mesh(mesh.data)
bm.verts.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.verts[-1]], context="VERTS")
bm.to_mesh(mesh.data)
bm.free()
export_fbx(V_POINTS)


def add_own_data(obj) -> None:
    obj.vertex_groups.new(name="rigger_mask").add([0, 1, 2], 0.7, "REPLACE")
    attr = obj.data.attributes.new("rigger_note", "FLOAT", "POINT")
    attr.data[3].value = 4.5


def own_data_kept(obj) -> bool:
    w = weights_of(obj)
    attr = obj.data.attributes.get("rigger_note")
    return abs(w[1].get("rigger_mask", 0.0) - 0.7) < 1e-4 and attr is not None and attr.data[3].value == 4.5


# painted, saved, reopened, then the newer publish
fresh()
res = import_file(V1)
mesh = hair_mesh()
painted = paint(mesh, POINT)
add_own_data(mesh)
all_before = weights_of(mesh)
rest = world_points(mesh)
blend = OUT / "painted_v001.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(blend))
bpy.ops.wm.open_mainfile(filepath=str(blend))
res = import_file(V2)
mesh = hair_mesh()
after = weights_of(mesh)
NUMBERS["painted point"] = {"painted": painted, "after": after[POINT], "lines": res.lines}
check("painted: the painted point keeps its weights", res.ok and near(painted, after[POINT]), (painted, after[POINT]))
check("painted: every other weight too", all(near(a, b) for a, b in zip(all_before, after)))
check("painted: the mesh still took the new points", worst_cm(world_points(mesh), rest) > 1.0,
      f"{worst_cm(world_points(mesh), rest):.2f} cm")
check("painted: the rigger's own group and attribute stay", own_data_kept(mesh))
check("painted: the report says the weights are kept",
      any("its weights are kept (you painted them)" in s for s in res.lines), res.lines)
res = import_file(V2)
check("painted: kept again on the next re-import", near(painted, weights_of(hair_mesh())[POINT]), res.lines)

# not painted: the publish's own weights arrive, the rigger's group stays
fresh()
import_file(V1)
add_own_data(hair_mesh())
res = import_file(V_WEIGHTS)
got = weights_of(hair_mesh())[POINT]
got.pop("rigger_mask", None)
check("not painted: takes the publish's new weights", res.ok and near(got, changed), (got, changed))
check("not painted: own group and attribute stay", own_data_kept(hair_mesh()))
check("not painted: nothing to report about weights", not any("weights" in s for s in res.lines), res.lines)
res = import_file(V1)
check("not painted: and follows the next publish too", not near(weights_of(hair_mesh())[POINT], changed), res.lines)

# an import from an older add-on (no digest): kept, and said
fresh()
import_file(V1)
mesh = hair_mesh()
del mesh["monofx_hair_weights"]
painted = paint(mesh, POINT)
res = import_file(V2)
check("older import: weights kept", near(painted, weights_of(hair_mesh())[POINT]), res.lines)
check("older import: the report says why", any("older add-on" in s for s in res.lines), res.lines)

# painted, then the publish renamed the bones: the painted weights follow the new names
fresh()
import_file(V1)
mesh = hair_mesh()
painted = paint(mesh, moved_point)
res = import_file(V_RENAMED)
mesh = hair_mesh()
want = {k.replace(MOVED_BASE, TAIL_BASE): v for k, v in painted.items()}
check("renamed: painted weights under the new names", res.ok and near(want, weights_of(mesh)[moved_point]),
      (want, weights_of(mesh)[moved_point], res.lines))
check("renamed: no group of an old name left", not any(MOVED_BASE in g.name for g in mesh.vertex_groups))
check("renamed: the report says so", any("moved to the renamed bones" in s for s in res.lines), res.lines)

# the publish changed its points: said, with what could not be kept
fresh()
import_file(V1)
mesh = hair_mesh()
paint(mesh, POINT)
add_own_data(mesh)
res = import_file(V_POINTS)
text = "\n".join(res.lines)
check("points changed: replaced, and the report names what was lost",
      res.ok and len(hair_mesh().data.vertices) == points_before - 1 and "could not be kept" in text
      and "painted weights" in text and "rigger_mask" in text and "rigger_note" in text, res.lines)
fresh()
import_file(V1)
res = import_file(V_POINTS)
check("points changed, nothing of the rigger's: no such line", not any("could not be kept" in s for s in res.lines),
      res.lines)


# a mesh the rigger edited is left alone
fresh()
res = import_file(V1)
mesh = hair_mesh()
bpy.context.view_layer.objects.active = mesh
bm = bmesh.new()
bm.from_mesh(mesh.data)
bm.verts.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.verts[0]], context="VERTS")
bm.to_mesh(mesh.data)
bm.free()
n = len(mesh.data.vertices)
res = import_file(V2)
check("edited mesh: left alone and reported", res.ok and len(hair_mesh().data.vertices) == n
      and any(s.startswith("hair_rig_mesh ") and "left as it is" in s for s in res.lines), res.lines)
check("edited mesh: keeps its name", hair_mesh().name == "hair_rig_mesh", hair_mesh().name)


# the operator and the panel row, as the Rig panel runs them
class _Layout:
    """Records what a draw function asks a UILayout for."""

    def __init__(self, calls):
        self.calls = calls

    def box(self, *a, **k):
        return self

    column = row = box

    def label(self, *a, **k):
        self.calls.append(("label", k.get("text", "")))

    def prop(self, data, name, **k):
        getattr(data, name)
        self.calls.append(("prop", name))

    def prop_search(self, data, name, *a, **k):
        getattr(data, name)
        self.calls.append(("prop", name))

    def operator(self, idname, **k):
        self.calls.append(("operator", idname, k.get("text", "")))
        return type("Op", (), {})()


def drawn():
    calls: list = []
    hair_rig_import.draw_hair_rig(_Layout(calls), bpy.context)
    return calls


fresh()
check("panel: offers Import before there is a rig",
      ("operator", "wm.mono_fx_hair_rig_import", "Import MONO Hair Rig...") in drawn(), drawn())
done = bpy.ops.wm.mono_fx_hair_rig_import(filepath=str(V1))
props = bpy.context.scene.monofx_pipeline_blender_props
check("operator: imports and leaves its lines in the panel",
      done == {"FINISHED"} and props.hair_rig_ok and "39 bones" in props.hair_rig_status, props.hair_rig_status)
done = bpy.ops.wm.mono_fx_hair_rig_import(filepath=str(V2))
calls = drawn()
check("panel: Update and Remove Gone Chains once there is a rig",
      ("operator", "wm.mono_fx_hair_rig_import", "Update Hair Rig...") in calls
      and any(c[:2] == ("operator", "wm.mono_fx_hair_rig_remove_gone") for c in calls), calls)
done = bpy.ops.wm.mono_fx_hair_rig_remove_gone()
check("operator: Remove Gone Chains", done == {"FINISHED"} and "Removed 24" in props.hair_rig_status,
      props.hair_rig_status)


# the hair mesh joined into a body mesh: the body is never overwritten
fresh()
res = import_file(V1)
hair = hair_mesh()
bpy.ops.mesh.primitive_cube_add()
body_mesh = bpy.context.object
body_mesh.name = "Body"
body_mesh.modifiers.new("Armature", "ARMATURE").object = bpy.data.objects["hair_rig"]
hair.select_set(True)
body_mesh.select_set(True)
bpy.context.view_layer.objects.active = body_mesh
bpy.ops.object.join()
n = len(body_mesh.data.vertices)
res = import_file(V2)
meshes = [o.name for o in bpy.context.scene.objects if o.type == "MESH"]
check("joined mesh: body untouched, no second hair added",
      res.ok and meshes == ["Body"] and len(body_mesh.data.vertices) == n
      and any("meshes were not updated" in s for s in res.lines), (meshes, res.lines))

# the hair armature joined into the character rig, root under head.x: the update finds it there
fresh()
res = import_file(V1)
hair_arm = bpy.data.objects["hair_rig"]
data = bpy.data.armatures.new("char")
char = bpy.data.objects.new("char_rig", data)
bpy.context.scene.collection.objects.link(char)
eb = edit_bones(char)
head = eb.new("head.x")
head.head, head.tail = (0.0, 0.0, 1.55), (0.0, 0.0, 1.75)
bpy.ops.object.mode_set(mode="OBJECT")
hair_arm.select_set(True)
char.select_set(True)
bpy.context.view_layer.objects.active = char
bpy.ops.object.join()
eb = edit_bones(char)
eb["c_hair_root.x"].parent = eb["head.x"]
bpy.ops.object.mode_set(mode="OBJECT")
res = import_file(V2)
bones = char.data.bones
check("joined rig: updated inside the character rig, still under head.x",
      res.ok and res.updated and res.armature == "char_rig" and bones["c_hair_root.x"].parent.name == "head.x"
      and "head.x" in bones and f"{NEW_BASE}_01.x" in bones
      and not any(c.type == "CHILD_OF" for c in char.pose.bones["c_hair_root.x"].constraints), res.lines)
check("joined rig: no second armature left behind",
      [o.name for o in bpy.context.scene.objects if o.type == "ARMATURE"] == ["char_rig"])


# ---- 4. the anim USD cache writes groom_id once per point ----------------------------------------
def export(path: Path, objs, uvs: bool):
    session = UsdAnimCacheExportSession(
        bpy.context, str(path), frame_start=1, frame_end=3, fps=24.0, mesh_objects=objs,
        export_camera=False, write_publish_meta=False, export_uvs=uvs)
    err = session.begin()
    while not err and not session.done:
        err = session.step(units_per_tick=64)
    result = session.finish()
    check(f"cache {path.name}: written", not err and result.ok, err or result.error)
    return Usd.Stage.Open(str(path))


def usd_meshes(stage):
    return {p.GetName(): UsdGeom.Mesh(p) for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)}


def primvars(mesh):
    return {pv.GetPrimvarName(): pv for pv in UsdGeom.PrimvarsAPI(mesh).GetPrimvarsWithValues()}


(OUT / "cache").mkdir(parents=True, exist_ok=True)
fresh()
bpy.ops.import_scene.fbx(filepath=str(UV_FBX), use_anim=False)  # S-UV's mesh, groom_id render-active
hair = sorted((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: o.name)
bpy.ops.mesh.primitive_cube_add()
cube = bpy.context.object
cube.name = "Other"
check("S-UV fixture: groom_id is render-active", all(
    [u.name for u in o.data.uv_layers if u.active_render] == ["groom_id"] for o in hair))
for uvs in (False, True):
    stage = export(OUT / "cache" / f"anim_uvs_{int(uvs)}.usd", hair + [cube], uvs)
    meshes = usd_meshes(stage)
    total = outside = wrong = 0
    names_ok = st_ok = True
    for obj in hair:
        usd = meshes[obj.name]
        pv = primvars(usd)
        gid = pv.get("groom_id")
        if gid is None or gid.GetInterpolation() != UsdGeom.Tokens.vertex:
            wrong += len(obj.data.vertices)
            continue
        names_ok &= str(gid.GetTypeName()) == "texCoord2f[]" and gid.GetAttr().GetNumTimeSamples() == 0
        names_ok &= set(pv) == ({"groom_id", "st"} if uvs else {"groom_id"})
        values = np.array(gid.Get())
        layer = obj.data.uv_layers["groom_id"]
        corners: dict[int, list] = {}
        for loop in obj.data.loops:
            corners.setdefault(loop.vertex_index, []).append(tuple(layer.uv[loop.index].vector))
        total += len(values)
        for i, value in enumerate(values):
            cell = groom_id_cell(float(value[0]), float(value[1]))
            if cell is None:
                outside += 1
                continue
            # side 0's u 0, never the seam's 1; otherwise the corners' own value
            lowest = min(corners[i])
            if cell[1] > 1 - 1e-4 or max(abs(value[0] - lowest[0]), abs(value[1] - lowest[1])) > 1e-6:
                wrong += 1
        if uvs:
            st = np.array(pv["st"].Get())
            tex = obj.data.uv_layers["uv"]
            want = np.array([tex.uv[l.index].vector for l in obj.data.loops])
            st_ok &= pv["st"].GetInterpolation() == UsdGeom.Tokens.faceVarying and np.allclose(st, want, atol=1e-6)
    label = f"cache (Include UVs {'on' if uvs else 'off'})"
    NUMBERS[label] = {"points": total, "outside_every_cell": outside, "wrong": wrong, "meshes": len(hair)}
    check(f"{label}: groom_id per point on every hair point", total == 11834 and not outside and not wrong,
          NUMBERS[label])
    check(f"{label}: named groom_id, texCoord2f, vertex, default time, no extra primvar", names_ok)
    if uvs:
        check(f"{label}: st is the texturing map, not groom_id", st_ok)
    other = primvars(meshes["Other"])
    check(f"{label}: a mesh without groom_id is unchanged",
          set(other) == ({"st"} if uvs else set())
          and (not uvs or other["st"].GetInterpolation() == UsdGeom.Tokens.faceVarying), sorted(other))

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "numbers.json").write_text(json.dumps(NUMBERS, indent=1), encoding="utf-8", newline="\n")
print(json.dumps(NUMBERS, indent=1))
print("FAILED: " + ", ".join(FAILED) if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
