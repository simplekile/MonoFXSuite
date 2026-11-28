"""
Publish Crowd USD (FX department): the Blender side.

Reads the selected schools (meshes with a Geometry Nodes modifier, Instance on Points) frame by
frame, exports each pose they use once with Blender's own USD exporter, and has
``crowd_usd_cache.compose`` write the PointInstancer stage. Output:
``<dept>/publish/vNNN/<name>_publish.usd`` + ``textures/`` from ``<dept>/blender/work/<name>_vNNN.blend``.

The open file is left as it was: the temporary collection of poses is removed and the frame is put
back. Why a PointInstancer and not File > Export: ``docs/architecture/crowd_usd_publish.md``.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import bpy
from bpy.props import BoolProperty, StringProperty
from bpy.types import Context, Operator

from . import crowd_usd_cache as cc
from . import ui_style

_TMP_COLLECTION = "tmp_protos_export"

# What the last publish said, for the panel; keyed to the file it was made from.
_last: Dict[str, object] = {"blend": "", "msg": "", "ok": False}


def selected_schools(context: Context) -> List[bpy.types.Object]:
    return [
        o
        for o in context.selected_objects
        if o.type == "MESH" and any(m.type == "NODES" for m in o.modifiers)
    ]


@dataclass
class CrowdPlan:
    ok: bool
    error: str = ""
    schools: List[str] = field(default_factory=list)
    f0: int = 0
    f1: int = 0
    fps: float = 24.0
    target: Optional[cc.PublishTarget] = None
    exists: bool = False
    warnings: List[str] = field(default_factory=list)


def plan_crowd_publish(context: Context, out_file: str = "") -> CrowdPlan:
    sc = context.scene
    schools = [o.name for o in selected_schools(context)]
    f0, f1 = sc.frame_start, sc.frame_end
    fps = sc.render.fps / sc.render.fps_base
    try:
        if out_file:
            target = cc.PublishTarget(Path(out_file), "", Path(out_file).stem)
        else:
            target = cc.resolve_publish_target(bpy.data.filepath)
    except cc.CrowdPublishError as e:
        return CrowdPlan(False, str(e), schools, f0, f1, fps)
    plan = CrowdPlan(True, schools=schools, f0=f0, f1=f1, fps=fps, target=target)
    plan.exists = target.out_path.exists()
    if not schools:
        plan.ok = False
        plan.error = "Select the schools first (meshes with a Geometry Nodes modifier)."
    elif f1 < f0:
        plan.ok = False
        plan.error = f"The frame range is empty ({f0}-{f1})."
    return plan


def collect_crowd(
    context: Context,
    school_names: List[str],
    f0: int,
    f1: int,
    progress: Optional[Callable[[int], None]] = None,
) -> Tuple[cc.CrowdData, List[str]]:
    """Per frame, each school's instances: persistent id, prototype object, world matrix."""
    sc = context.scene
    keep = sc.frame_current
    names = set(school_names)
    data: cc.CrowdData = {n: {} for n in names}
    protos = set()
    try:
        for f in range(f0, f1 + 1):
            sc.frame_set(f)
            dg = context.evaluated_depsgraph_get()
            for n in names:
                data[n][f] = []
            for inst in dg.object_instances:
                if inst.is_instance and inst.parent and inst.parent.original.name in names:
                    o = inst.object.original
                    if o.type != "MESH":
                        raise cc.CrowdPublishError(f"Prototype '{o.name}' is not a mesh ({o.type}).")
                    data[inst.parent.original.name][f].append(
                        (int(inst.persistent_id[0]), o.name, [list(r) for r in inst.matrix_world])
                    )
                    protos.add(o.name)
            if progress:
                progress(f - f0 + 1)
    finally:
        sc.frame_set(keep)
    if not protos:
        raise cc.CrowdPublishError("The selected schools produce no instances in this frame range.")
    for n in [n for n, frames in data.items() if not any(frames.values())]:
        del data[n]  # a school with no instance at all would be an empty PointInstancer
    return data, sorted(protos)


def export_prototypes(context: Context, protos: List[str], path: str) -> None:
    """Blender's USD export of the posed meshes, from a temporary collection (removed after).

    The pose collections are hidden and locked, so ``selected_objects_only`` cannot be used.
    """
    sc = context.scene
    keep = sc.frame_current
    sc.frame_set(sc.frame_start)
    tc = bpy.data.collections.new(_TMP_COLLECTION)
    sc.collection.children.link(tc)
    try:
        for n in protos:
            tc.objects.link(bpy.data.objects[n])
        bpy.ops.wm.usd_export(
            filepath=path,
            collection=tc.name,
            selected_objects_only=False,
            export_animation=False,
            use_instancing=False,
            merge_parent_xform=True,
            evaluation_mode="RENDER",
            generate_preview_surface=True,
            generate_materialx_network=False,
            export_textures_mode="NEW",
            overwrite_textures=True,
            relative_paths=True,
            convert_orientation=True,
            export_global_forward_selection="NEGATIVE_Z",
            export_global_up_selection="Y",
            convert_scene_units="METERS",
            export_uvmaps=True,
            export_normals=True,
            export_materials=True,
            root_prim_path="/",
        )
    finally:
        for n in protos:
            try:
                tc.objects.unlink(bpy.data.objects[n])
            except Exception:
                pass
        try:
            sc.collection.children.unlink(tc)
        except Exception:
            pass
        bpy.data.collections.remove(tc)
        sc.frame_set(keep)


def publish_crowd(
    context: Context,
    plan: CrowdPlan,
    overwrite: bool,
    progress: Optional[Callable[[int], None]] = None,
) -> Tuple[Path, Dict[str, int], List[str]]:
    """Write the publish; returns (file, instances in the first frame per school, warnings)."""
    assert plan.target is not None
    out = plan.target.out_path
    if out.exists() and not overwrite:
        raise cc.CrowdPublishError(f"{out.name} already exists. Tick Overwrite to replace it (a .bak is kept).")
    tmp = tempfile.mkdtemp(prefix="crowd_pi_")
    try:
        data, protos = collect_crowd(context, plan.schools, plan.f0, plan.f1, progress)
        cc.check_unique_names(protos)
        src = os.path.join(tmp, "protos_src.usd")
        build = os.path.join(tmp, "build.usd")
        export_prototypes(context, protos, src)
        warnings = cc.compose(data, protos, src, build, plan.f0, plan.f1, plan.fps)
        for n in sorted(set(plan.schools) - set(data)):
            warnings.append(f"{n}: no instances in frames {plan.f0}-{plan.f1}, left out")
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            shutil.copy2(out, str(out) + ".bak")
        shutil.copy2(build, out)
        tex = os.path.join(tmp, "textures")
        if os.path.isdir(tex):
            shutil.copytree(tex, out.parent / "textures", dirs_exist_ok=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    counts = {cc.usd_name(k): len(v[plan.f0]) for k, v in data.items()}
    return out, counts, warnings


class MONOFX_OT_publish_crowd_usd(Operator):
    """Publish the selected schools as a USD PointInstancer (poses once, instances per frame)"""

    bl_idname = "wm.mono_fx_publish_crowd_usd"
    bl_label = "Publish Crowd USD"
    bl_options = {"REGISTER"}

    overwrite: BoolProperty(
        name="Overwrite",
        description="Replace the publish file when it exists (the old one is kept as .usd.bak)",
        default=False,
    )  # type: ignore[valid-type]
    out_file: StringProperty(
        name="Output file",
        description="Write here instead of the publish folder (testing, automation)",
        default="",
        options={"HIDDEN", "SKIP_SAVE"},
    )  # type: ignore[valid-type]

    def invoke(self, context: Context, _event) -> set[str]:
        plan = plan_crowd_publish(context, self.out_file)
        if not plan.ok:
            self.report({"ERROR"}, plan.error)
            return {"CANCELLED"}
        return context.window_manager.invoke_props_dialog(self, width=460, confirm_text="Publish")

    def draw(self, context: Context) -> None:
        plan = plan_crowd_publish(context, self.out_file)
        col = self.layout.column(align=True)
        if not plan.ok or plan.target is None:
            ui_style.status_label(col, plan.error, ok=False)
            return
        col.label(text=f"{len(plan.schools)} schools: {', '.join(plan.schools)}", icon="OUTLINER_OB_MESH")
        col.label(text=f"Frames {plan.f0}-{plan.f1} at {plan.fps:g} fps", icon="TIME")
        col.label(text=f"{plan.target.version} / {plan.target.out_path.name}".lstrip(" /"), icon="FILE_TICK")
        col.separator()
        col.label(text="Poses are exported once; instances per frame.", icon="INFO")
        col.label(text="The open file is not changed.")
        if plan.exists:
            col.separator()
            ui_style.status_label(col, "This publish file already exists.", ok=False)
            col.prop(self, "overwrite")

    def execute(self, context: Context) -> set[str]:
        plan = plan_crowd_publish(context, self.out_file)
        blend = bpy.data.filepath
        if not plan.ok:
            self.report({"ERROR"}, plan.error)
            _last.update(blend=blend, msg=plan.error, ok=False)
            return {"CANCELLED"}
        wm = context.window_manager
        wm.progress_begin(0, max(1, plan.f1 - plan.f0 + 1))
        try:
            out, counts, warnings = publish_crowd(context, plan, self.overwrite, wm.progress_update)
        except Exception as e:  # noqa: BLE001 - shown to the artist, never a traceback in the UI
            msg = str(e) or e.__class__.__name__
            _last.update(blend=blend, msg=msg, ok=False)
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}
        finally:
            wm.progress_end()
        msg = f"Published {out.name} ({out.stat().st_size / 1e6:.1f} MB), {sum(counts.values())} instances in frame {plan.f0}"
        _last.update(blend=blend, msg=msg, ok=True)
        for w in warnings:
            self.report({"WARNING"}, w)
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class MONOFX_OT_open_crowd_publish_folder(Operator):
    """Open the crowd publish folder"""

    bl_idname = "wm.mono_fx_open_crowd_publish_folder"
    bl_label = "Open Crowd Publish Folder"
    bl_options = {"REGISTER"}

    def execute(self, context: Context) -> set[str]:
        try:
            target = cc.resolve_publish_target(bpy.data.filepath)
        except cc.CrowdPublishError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        folder = target.out_path.parent
        if not folder.is_dir():
            folder = folder.parent
        if not folder.is_dir():
            self.report({"ERROR"}, f"Folder does not exist yet: {folder}")
            return {"CANCELLED"}
        bpy.ops.wm.path_open(filepath=str(folder))
        return {"FINISHED"}


def draw_crowd_publish(layout, context: Context) -> None:
    plan = plan_crowd_publish(context)
    box = layout.box()
    col = box.column(align=True)
    if plan.target is not None:
        n = len(plan.schools)
        col.label(text=f"{n} school{'s' if n != 1 else ''} selected", icon="OUTLINER_OB_MESH")
        col.label(text=f"Frames {plan.f0}-{plan.f1} at {plan.fps:g} fps", icon="TIME")
        col.label(text=f"Next: {plan.target.version} / {plan.target.out_path.name}", icon="FILE_TICK")
        if plan.exists:
            ui_style.status_label(col, "Exists: Publish asks before overwriting.", ok=False)
    if not plan.ok:
        ui_style.status_label(col, plan.error, ok=False)
    if _last["msg"] and _last["blend"] == bpy.data.filepath:
        ui_style.status_label(layout, str(_last["msg"]), ok=bool(_last["ok"]))
    layout.separator()
    row = layout.row(align=True)
    row.scale_y = 1.55
    main = row.row(align=True)
    main.enabled = plan.ok
    main.operator("wm.mono_fx_publish_crowd_usd", text="PUBLISH CROWD USD", icon=ui_style.ICON_PUBLISH)
    row.operator("wm.mono_fx_open_crowd_publish_folder", text="", icon=ui_style.ICON_FOLDER)


CLASSES = (
    MONOFX_OT_publish_crowd_usd,
    MONOFX_OT_open_crowd_publish_folder,
)
