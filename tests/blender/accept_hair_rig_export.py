"""v0.4 W4, acceptance item 6: the round trip of a rig W4 published, through W4b's "Import MONO hair rig". Blender 5.2.

blender -b --factory-startup --python-exit-code 1 --python tests/blender/accept_hair_rig_export.py -- \
    <truth.json> <out_dir> <rig file> [<rig file> ...]

`truth.json` is `tests/houdini/grooming/accept_w4_truth.py`'s, from the scene that published the files (one mesh a lock,
named after its chain). Per file: names 100 % (every joint but the end joints, which Blender drops), weights within 1e-4,
rest points within 0.001 cm, posed (`c_hair_root.x` and one control at 30 deg) against Houdini's Joint Deform within
0.01 cm, end joints in the file and none in Blender. For the FBX the anim USD cache is written too
(`<out_dir>/<stem>_anim.usd`, two frames, Include UVs off), for `accept_w4_table.py`'s topology check. Limits are plan
section 7 item 6 / S-SKEL's, never loosened. Every file this writes goes under <out_dir>.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import bpy
import numpy as np

SUITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SUITE / "tools/fx/monofx_pipeline_blender"))
sys.path.insert(0, str(SUITE))

import monofx_pipeline_blender  # noqa: E402
from monofx_pipeline_blender import hair_rig_import  # noqa: E402
from monofx_pipeline_blender.anim_usd_cache_exporter import UsdAnimCacheExportSession  # noqa: E402

assert Path(monofx_pipeline_blender.__file__).resolve().is_relative_to(SUITE)

ARGS = sys.argv[sys.argv.index("--") + 1:]
TRUTH, OUT, FILES = Path(ARGS[0]), Path(ARGS[1]), [Path(a) for a in ARGS[2:]]
HEAD_LIMIT = REST_LIMIT = 0.001
WEIGHT_LIMIT = 1e-4
POSE_LIMIT = 0.01
FAILED: list[str] = []
NUMBERS: dict = {}


def check(name: str, ok: bool, detail: object = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail != "" else ""))
    if not ok:
        FAILED.append(name)


def is_end(name: str) -> bool:
    return re.search(r"_end\.[lrx]$", name) is not None


def to_blender(P, unit_cm: float) -> np.ndarray:
    """Houdini scene units, Y up -> Blender metres, Z up (the import bakes the FBX's cm and axis turn)."""
    P = np.asarray(P, dtype=float) * unit_cm / 100.0
    return np.stack([P[:, 0], -P[:, 2], P[:, 1]], axis=1)


def world_points(obj) -> np.ndarray:
    bpy.context.view_layer.update()
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mw = np.asarray(ev.matrix_world)
    co = np.array([v.co for v in ev.data.vertices])
    return co @ mw[:3, :3].T + mw[:3, 3]


def worst_cm(a, b) -> float:
    return float(np.linalg.norm(np.asarray(a) - np.asarray(b), axis=1).max() * 100.0)


def file_joints(path: Path) -> list[str]:
    """Joint names the file itself holds (end joints included), read without Blender's importer."""
    if path.suffix.lower() in (".usd", ".usda", ".usdc"):
        from pxr import Usd, UsdSkel
        st = Usd.Stage.Open(str(path))
        sk = next(UsdSkel.Skeleton(p) for p in st.Traverse() if p.IsA(UsdSkel.Skeleton))
        return list(sk.GetPrim().GetAttribute("jointNames").Get())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(path), use_anim=False)
    return [b.name for a in bpy.data.armatures for b in a.bones]


truth = json.loads(TRUTH.read_text(encoding="utf-8"))
unit = float(truth["unit_cm"])
joints = {j["name"]: j for j in truth["joints"]}
expected = sorted(n for n in joints if not is_end(n))
ends = sorted(n for n in joints if is_end(n))

for path in FILES:
    label = path.name
    raw = file_joints(path)
    check(f"{label}: every joint in the file, end joints too", sorted(raw) == sorted(joints),
          f"{len(raw)} in the file, {len(joints)} in Houdini, {sum(is_end(n) for n in raw)} end joints")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    monofx_pipeline_blender.register()
    res = hair_rig_import.import_hair_rig(bpy.context, str(path))
    check(f"{label}: imports", res.ok, res.lines)
    if not res.ok:
        continue
    arm = bpy.data.objects[res.armature]
    bones = arm.data.bones
    got = sorted(b.name for b in bones)
    check(f"{label}: names 100 %", got == expected, f"{sum(n in bones for n in expected)}/{len(expected)}, {len(bones)} bones")
    check(f"{label}: no end bones in Blender", not any(is_end(b.name) for b in bones))
    parents = sum(1 for n in expected if n in bones and (bones[n].parent.name if bones[n].parent else None)
                  == joints[n]["parent"])
    check(f"{label}: parents", parents == len(expected), f"{parents}/{len(expected)}")
    mw = arm.matrix_world
    heads = max(float(np.linalg.norm(np.asarray(mw @ bones[n].head_local) - to_blender([joints[n]["P"]], unit)[0]))
                * 100 for n in expected if n in bones)
    objs = {o.name: o for o in bpy.data.objects if o.type == "MESH" and not o.name.startswith("MFX_")}
    check(f"{label}: one mesh a lock, named after its chain", sorted(objs) == sorted(truth["meshes"]),
          f"{len(objs)} meshes, {len(set(objs) & set(truth['meshes']))} named as in Houdini")
    rest = posed = wd = 0.0
    arm.data.pose_position = "REST"
    for name, t in truth["meshes"].items():
        if name in objs:
            rest = max(rest, worst_cm(world_points(objs[name]), to_blender(t["rest_points"], unit)))
    arm.data.pose_position = "POSE"
    rest_pose = max(worst_cm(world_points(objs[n]), to_blender(t["rest_points"], unit))
                    for n, t in truth["meshes"].items() if n in objs)
    for name, t in truth["meshes"].items():
        obj = objs.get(name)
        if obj is None:
            continue
        groups = {g.index: g.name for g in obj.vertex_groups}
        for a, v in zip(t["weights"], obj.data.vertices):
            b = {groups[g.group]: g.weight for g in v.groups if g.weight > 0}
            for k in set(a) | set(b):
                wd = max(wd, abs(a.get(k, 0.0) - b.get(k, 0.0)))
    for name, deg in truth["pose"].items():
        pb = arm.pose.bones[name]
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (math.radians(deg), 0.0, 0.0)
    for name, t in truth["meshes"].items():
        if name in objs:
            posed = max(posed, worst_cm(world_points(objs[name]), to_blender(t["posed_points_houdini"], unit)))
    for name in truth["pose"]:
        arm.pose.bones[name].rotation_euler = (0.0, 0.0, 0.0)
    NUMBERS[label] = {"bones": len(bones), "meshes": len(objs), "head_cm": heads, "weights": wd, "rest_cm": rest,
                      "rest_with_constraints_cm": rest_pose, "posed_cm": posed}
    check(f"{label}: heads <= {HEAD_LIMIT} cm", heads <= HEAD_LIMIT, f"{heads:.2e}")
    check(f"{label}: weights <= {WEIGHT_LIMIT}", wd <= WEIGHT_LIMIT, f"{wd:.2e}")
    check(f"{label}: rest points <= {REST_LIMIT} cm", rest <= REST_LIMIT, f"{rest:.2e}")
    check(f"{label}: rest with constraints <= {REST_LIMIT} cm", rest_pose <= REST_LIMIT, f"{rest_pose:.2e}")
    check(f"{label}: posed against Houdini <= {POSE_LIMIT} cm", posed <= POSE_LIMIT, f"{posed:.2e}")
    # the anim publish of this rig (what a shot reads): two frames, Include UVs off
    out = OUT / f"{path.stem}{path.suffix.replace('.', '_')}_anim.usd"
    out.parent.mkdir(parents=True, exist_ok=True)
    session = UsdAnimCacheExportSession(bpy.context, str(out), frame_start=1, frame_end=2, fps=24.0,
                                        mesh_objects=list(objs.values()), export_camera=False,
                                        write_publish_meta=False, export_uvs=False)
    err = session.begin()
    while not err and not session.done:
        err = session.step(units_per_tick=64)
    result = session.finish()
    check(f"{label}: anim USD cache written", not err and result.ok, err or result.error)
    NUMBERS[label]["anim_usd"] = str(out)

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "numbers.json").write_text(json.dumps(NUMBERS, indent=1), encoding="utf-8", newline="\n")
print(json.dumps(NUMBERS, indent=1))
print("FAILED: " + ", ".join(FAILED) if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
