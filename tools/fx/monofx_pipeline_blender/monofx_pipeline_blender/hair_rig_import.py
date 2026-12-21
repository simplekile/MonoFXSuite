"""
Rig panel > Import MONO hair rig (grooming v0.4, wave W4b; picks P3 (a), P4 (a), P10 (a)).

Imports the rig a grooming publish writes (FBX, or the UsdSkel), makes it a two-layer rig
(``c_`` controls that do not deform, deform bones copying them), and puts it on a head bone.
Importing a newer publish updates the same armature in place, so the animator's keys stay: bones
match by name, bones the publish no longer has are kept and reported until "Remove gone chains".

Decisions that need no Blender are in ``hair_rig_import_logic``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import bpy
from bpy.props import StringProperty
from bpy.types import Context, Operator
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix, Vector

from . import hair_rig_import_logic as logic
from . import ui_style

ARMATURE_NAME = "hair_rig"
SHAPE_NAME = "MFX_hair_ctrl"
CONTROL_CONSTRAINT = "MonoFX control"
HEAD_CONSTRAINT = "MonoFX head"
TAG_SOURCE = "monofx_hair_rig"      # armature object: the publish file it was last imported from
TAG_MESH = "monofx_hair_mesh"       # mesh object: its name in the publish file
TAG_POINTS = "monofx_hair_points"   # mesh object: its point count as imported
TAG_WEIGHTS = "monofx_hair_weights" # mesh object: digest of the publish's weights as imported
TAG_GONE = "monofx_gone"            # bone: the publish no longer has it
TAG_BONE = "monofx_hair_bone"       # bone: it came from a publish (stays through a join into another rig)


class _Refused(Exception):
    pass


@dataclass
class HairRigResult:
    ok: bool
    lines: List[str] = field(default_factory=list)
    armature: str = ""
    updated: bool = False


# ---------------------------------------------------------------------------
# Finding the rig already in the file


def find_hair_armatures() -> list[bpy.types.Object]:
    """Armature objects of this scene holding the hair root bone (also after a join into a character rig)."""
    return [o for o in bpy.context.scene.objects
            if o.type == "ARMATURE" and logic.ROOT_BONE in o.data.bones]


def _existing_rig(context: Context) -> Optional[bpy.types.Object]:
    found = find_hair_armatures()
    if not found:
        return None
    if len(found) > 1:
        if context.view_layer.objects.active in found:
            return context.view_layer.objects.active
        raise _Refused("More than one hair rig here: make the one to update the active object.")
    return found[0]


def _hair_bone_names(arm: bpy.types.Object) -> list[str]:
    root = arm.data.bones[logic.ROOT_BONE]
    return [root.name] + [b.name for b in root.children_recursive]


def _publish_bone_names(arm: bpy.types.Object) -> list[str]:
    """The hair bones a publish gave this rig; a bone the rigger added is not one. A rig imported by
    hand carries no mark: there the chain and group names say it."""
    hair = _hair_bone_names(arm)
    marked = [n for n in hair if arm.data.bones[n].get(TAG_BONE)]
    if marked:
        return marked
    return [n for n in hair if logic.parse_chain(n) or n.endswith("_grp.x") or n == logic.ROOT_BONE]


def _uses_armature(obj: bpy.types.Object, arm: bpy.types.Object) -> bool:
    return any(m.type == "ARMATURE" and m.object == arm for m in obj.modifiers)


# ---------------------------------------------------------------------------
# Import and clean up the file's objects


def _check_usd_binds(path: Path) -> None:
    from pxr import Usd, UsdSkel

    stage = Usd.Stage.Open(str(path))  # kept: its prims die with it
    for prim in stage.Traverse():
        if prim.IsA(UsdSkel.Skeleton):
            binds = UsdSkel.Skeleton(prim).GetBindTransformsAttr().Get() or []
            count = logic.identity_bind_count(binds)
            if count > 1:
                raise _Refused(f"{count} joints have no bind transform in this USD: the publish was not fixed. "
                               "Use the FBX, or publish the groom again.")


def _usd_joint_renames(path: Path) -> dict[str, str]:
    from pxr import Usd, UsdSkel

    out: dict[str, str] = {}
    stage = Usd.Stage.Open(str(path))
    for prim in stage.Traverse():
        if prim.IsA(UsdSkel.Skeleton):
            skel = UsdSkel.Skeleton(prim)
            out.update(logic.usd_renames(
                [str(j) for j in skel.GetJointsAttr().Get() or []],
                [str(n) for n in skel.GetJointNamesAttr().Get() or []]))
    return out


def _run_importer(path: Path) -> None:
    if path.suffix.lower() == ".fbx":
        # use_anim stays on: with it off Blender 5.2 leaves the controls with a turned pose
        done = bpy.ops.import_scene.fbx(filepath=str(path), automatic_bone_orientation=False)
    else:
        done = bpy.ops.wm.usd_import(
            filepath=str(path), import_skeletons=True, import_guide=True, import_visible_only=False,
            import_cameras=False, import_lights=False, set_frame_range=False, create_world_material=False)
    if "FINISHED" not in done:
        raise _Refused(f"Blender could not import {path.name}.")


def _diagonal(points: list[Vector]) -> float:
    if not points:
        return 0.0
    lo = Vector(min(p[i] for p in points) for i in range(3))
    hi = Vector(max(p[i] for p in points) for i in range(3))
    return (hi - lo).length


def _bake_to_world(arm, meshes, lines: list[str]) -> None:
    """Armature and meshes at scale 1 with no rotation: the FBX unit scale and axis turn go into the data.
    A file written without Convert Units arrives 100 times too small and is scaled up."""
    bpy.context.view_layer.update()
    worlds = {o: o.matrix_world.copy() for o in [arm, *meshes]}
    mesh_points = [worlds[o] @ v.co for o in meshes for v in o.data.vertices]
    bone_points = [worlds[arm] @ b.head_local for b in arm.data.bones]
    mesh_size = _diagonal(mesh_points)
    factor = logic.unit_factor(mesh_size)
    if logic.joint_scale_fault(bone_diagonal=_diagonal(bone_points), mesh_diagonal=mesh_size):
        raise _Refused("The joints sit far inside the hair: the publish was written without "
                       "Remove Scaling from Joint Transforms. Publish the groom again.")
    if factor != 1.0:
        lines.append("The hair arrived 100 times too small and was scaled by 100: "
                     "the publish was written without Convert Units.")
    scale = Matrix.Scale(factor, 4)
    for obj in worlds:
        obj.parent = None
    for obj, world in worlds.items():
        obj.data.transform(scale @ world)
        obj.matrix_world = Matrix.Identity(4)
    for mesh in meshes:
        mesh.parent = arm
        mesh.matrix_parent_inverse = Matrix.Identity(4)


def _enter_edit(context: Context, arm: bpy.types.Object):
    if context.object and context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    if not arm.visible_get():
        raise _Refused(f"{arm.name} is hidden: show it and import again.")
    context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    return arm.data.edit_bones


def _fix_bones(context: Context, arm: bpy.types.Object) -> None:
    """Tails onto the next joint (the importers guess lengths), deform bones on their control's rest,
    end joints removed."""
    bones = _enter_edit(context, arm)
    for bone in bones:
        bone.use_connect = False
    heads = {b.name: tuple(b.head) for b in bones}
    tails = {b.name: tuple(b.tail) for b in bones}
    for name, target in logic.plan_tails(heads, tails).items():
        bone = bones[name]
        z_axis = bone.matrix.col[2].to_3d()
        bone.tail = Vector(target)
        bone.align_roll(z_axis)
    # FBX rounds each bone's axes on its own: without this Copy Transforms shows the difference at rest
    for bone in bones:
        control = bones.get("c_" + bone.name)
        if control is not None:
            bone.head, bone.tail, bone.roll = control.head.copy(), control.tail.copy(), control.roll
    for bone in [b for b in bones if logic.is_end_bone(b.name)]:
        bones.remove(bone)
    bpy.ops.object.mode_set(mode="OBJECT")


def _fix_render_uv(mesh: bpy.types.Object, lines: set[str]) -> None:
    layers = mesh.data.uv_layers
    if not layers:
        return
    active = next((u.name for u in layers if u.active_render), layers[0].name)
    names = [u.name for u in layers]
    wanted = logic.render_uv_name(names, active)
    if wanted:
        layers[wanted].active_render = True
        layers.active = layers[wanted]
        lines.add(f"UV map '{wanted}' made render-active (not groom_id).")
    elif active == logic.GROOM_ID:
        lines.add("A hair mesh has only the groom_id map: no texturing map to make render-active.")


def _load_file(context: Context, path: Path, lines: list[str]):
    """Import ``path`` and return its cleaned ``(armature, meshes)``. Refuses leave nothing behind."""
    is_usd = path.suffix.lower() != ".fbx"
    if is_usd:
        _check_usd_binds(path)
    before = set(bpy.data.objects)
    actions = set(bpy.data.actions)
    _run_importer(path)
    new = [o for o in bpy.data.objects if o not in before]
    arms = [o for o in new if o.type == "ARMATURE"]
    meshes = [o for o in new if o.type == "MESH"]
    if len(arms) != 1 or not meshes:
        raise _Refused(f"{path.name} is not a hair rig: it needs one armature and its meshes.")
    arm = arms[0]
    # a rig publish holds the rest pose only
    for obj in new:
        obj.animation_data_clear()
    for action in [a for a in bpy.data.actions if a not in actions]:
        bpy.data.actions.remove(action)
    for pose_bone in arm.pose.bones:
        pose_bone.matrix_basis = Matrix.Identity(4)
    _bake_to_world(arm, meshes, lines)
    for other in new:
        if other not in meshes and other is not arm:
            bpy.data.objects.remove(other)
    if is_usd:
        for old, real in _usd_joint_renames(path).items():
            bone = arm.data.bones.get(old)
            if bone is not None:
                bone.name = real  # Blender renames the vertex groups with it
    if logic.ROOT_BONE not in arm.data.bones:
        raise _Refused(f"{path.name} has no {logic.ROOT_BONE}: it is not a MONO hair rig.")
    _fix_bones(context, arm)
    uv_lines: set[str] = set()
    for mesh in meshes:
        _fix_render_uv(mesh, uv_lines)
    lines.extend(sorted(uv_lines))
    return arm, meshes


def _weights(obj: bpy.types.Object) -> list[dict[str, float]]:
    """Every point's ``{group name: weight}``."""
    names = [g.name for g in obj.vertex_groups]
    return [{names[g.group]: g.weight for g in v.groups} for v in obj.data.vertices]


def _tag_mesh(obj: bpy.types.Object, source: str, bones: set[str]) -> None:
    obj[TAG_MESH] = source
    obj[TAG_POINTS] = len(obj.data.vertices)
    obj[TAG_WEIGHTS] = logic.weights_digest(_weights(obj), bones)


# ---------------------------------------------------------------------------
# A newer publish onto the rig already in the file


def _update_bones(context: Context, old: bpy.types.Object, new: bpy.types.Object, lines: list[str]) -> list[str]:
    """Give ``old`` the rest of ``new`` bone by bone. Returns the hair bones the file no longer has."""
    to_old = old.matrix_world.inverted() @ new.matrix_world
    rest = {}
    for bone in new.data.bones:
        rest[bone.name] = (
            to_old @ bone.head_local, to_old @ bone.tail_local,
            (to_old.to_3x3() @ bone.matrix_local.col[2].to_3d()).normalized(),
            bone.parent.name if bone.parent else None, bone.use_deform)
    old_hair = _hair_bone_names(old)
    _kept, _added, gone = logic.update_plan(old=_publish_bone_names(old), new=list(rest))
    added = [n for n in rest if n not in old_hair]
    clash = [n for n in added if n in old.data.bones]
    if clash:
        raise _Refused(f"{', '.join(clash[:5])}: already used by bones outside the hair rig.")
    mirror = old.data.use_mirror_x
    old.data.use_mirror_x = False  # or editing a .l bone moves its .r twin
    try:
        bones = _enter_edit(context, old)
        for name in added:
            bones.new(name)
        for name, (head, tail, z_axis, parent, _deform) in rest.items():
            bone = bones[name]
            bone.use_connect = False
            bone.head, bone.tail = head, tail
            bone.align_roll(z_axis)
            # a parent from outside the hair (a head bone the rigger gave the root) stays
            current = bone.parent.name if bone.parent else None
            if parent is not None and (current is None or current in old_hair or current in rest):
                bone.parent = bones[parent]
        bpy.ops.object.mode_set(mode="OBJECT")
    finally:
        old.data.use_mirror_x = mirror
    if added:
        lines.append(f"{len(added)} new bones: {_some(added)}")
    return gone


def _some(names: list[str], limit: int = 6) -> str:
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(names[:limit]) + more


def _same_topology(a: bpy.types.Mesh, b: bpy.types.Mesh) -> bool:
    if (len(a.vertices), len(a.polygons), len(a.loops)) != (len(b.vertices), len(b.polygons), len(b.loops)):
        return False
    for items, key in (("loops", "vertex_index"), ("polygons", "loop_total")):
        first = [0] * len(getattr(a, items))
        second = list(first)
        getattr(a, items).foreach_get(key, first)
        getattr(b, items).foreach_get(key, second)
        if first != second:
            return False
    return True


# RNA name of an attribute's value and its component count, by data type
_ATTRIBUTE_VALUES = {
    "FLOAT": ("value", 1), "INT": ("value", 1), "INT8": ("value", 1), "BOOLEAN": ("value", 1),
    "FLOAT2": ("vector", 2), "FLOAT_VECTOR": ("vector", 3), "INT16_2D": ("value", 2), "INT32_2D": ("value", 2),
    "FLOAT_COLOR": ("color", 4), "BYTE_COLOR": ("color", 4), "QUATERNION": ("value", 4),
}


def _copy_attributes(source: bpy.types.Mesh, target: bpy.types.Mesh) -> None:
    """Every attribute of ``source`` (points, UV maps, normals) onto ``target`` of the same topology.
    What only ``target`` has stays."""
    if "custom_normal" not in source.attributes and "custom_normal" in target.attributes:
        target.attributes.remove(target.attributes["custom_normal"])  # made for the old shape
    for name in [a.name for a in source.attributes if not a.name.startswith(".")]:
        src = source.attributes[name]
        spec = _ATTRIBUTE_VALUES.get(src.data_type)
        if spec is None:
            continue
        kind, domain = src.data_type, src.domain
        dst = target.attributes.get(name)
        if dst is not None and (dst.data_type != kind or dst.domain != domain):
            target.attributes.remove(dst)
            dst = None
        if dst is None:
            dst = target.attributes.new(name, kind, domain)
            src = source.attributes[name]
        values = [False if kind == "BOOLEAN" else 0] * (len(src.data) * spec[1])
        src.data.foreach_get(spec[0], values)
        dst.data.foreach_set(spec[0], values)


def _move_painted_weights(obj: bpy.types.Object, renames: dict[str, str]) -> list[str]:
    """The kept groups of renamed bones take the new names. Returns "old -> new" for the deform ones."""
    moved = []
    for old_name, new_name in renames.items():
        group = obj.vertex_groups.get(old_name)
        if group is None:
            continue
        target = obj.vertex_groups.get(new_name)
        if target is None:
            group.name = new_name
        else:  # both there: add the old one's weights
            for v in obj.data.vertices:
                for g in v.groups:
                    if g.group == group.index:
                        target.add([v.index], g.weight, "ADD")
            obj.vertex_groups.remove(group)
        if not old_name.startswith("c_"):
            moved.append(f"{old_name} -> {new_name}")
    return moved


def _take_weights(obj: bpy.types.Object, new: bpy.types.Object, bones: set[str]) -> None:
    """Replace the publish's groups with ``new``'s; groups of other names stay."""
    incoming = _weights(new)
    for group in [g for g in obj.vertex_groups if g.name in bones]:
        obj.vertex_groups.remove(group)
    made = {}
    for index, weights in enumerate(incoming):
        for name, weight in weights.items():
            if name not in made:
                made[name] = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
            made[name].add([index], weight, "REPLACE")


def _refresh_mesh(current, new, *, old_bones: set[str], new_bones: set[str], renames: dict[str, str],
                  name: str, lines: list[str]) -> None:
    """``current`` takes the publish's mesh. With the same topology it is updated in place, so the
    rigger's weights, attributes and materials stay; else the data is replaced and the report says
    what went with it. ``name``: the mesh's own name (it carries a temporary one here)."""
    data = new.data
    data.transform(current.matrix_world.inverted() @ new.matrix_world)
    tag = current.get(TAG_WEIGHTS)
    now = _weights(current)
    painted = tag is None or logic.weights_digest(now, old_bones) != tag
    publish_digest = logic.weights_digest(_weights(new), new_bones)
    previous = current.data
    if _same_topology(previous, data):
        _copy_attributes(data, previous)
        previous.update()
        if painted:
            why = ("imported by an older add-on, so painting cannot be told apart"
                   if tag is None else "you painted them")
            moved = _move_painted_weights(current, renames)
            lines.append(f"{name}: its weights are kept ({why}); the publish's own were not taken.")
            if moved:
                lines.append(f"{name}: weights moved to the renamed bones: {_some(moved, 3)}")
            stale = {n for w in _weights(current) for n, x in w.items()
                     if x > 1e-4 and n in old_bones and n not in new_bones}
            if stale:
                lines.append(f"{name}: still weighted to bones the publish no longer has: {_some(sorted(stale))}")
        else:
            _take_weights(current, new, old_bones | new_bones)
            current[TAG_WEIGHTS] = publish_digest
        current[TAG_POINTS] = len(previous.vertices)
        bpy.data.objects.remove(new)
        bpy.data.meshes.remove(data)
        return
    own = [g.name for g in current.vertex_groups if g.name not in old_bones]
    extra = [a.name for a in previous.attributes if not a.name.startswith(".") and a.name not in data.attributes]
    lost = []
    if painted:
        lost.append("your painted weights" if tag is not None else "the weights it had")
    if own:
        lost.append(f"groups {_some(own)}")
    if extra:
        lost.append(f"attributes {_some(extra)}")
    if lost:
        lines.append(f"{name}: the publish changed its points ({len(previous.vertices)} -> {len(data.vertices)}), "
                     f"so these could not be kept: {', '.join(lost)}. Ctrl+Z brings them back.")
    if previous.materials:
        data.materials.clear()
        for material in previous.materials:
            data.materials.append(material)
    mesh_name = previous.name
    current.data = data
    bpy.data.objects.remove(new)
    if previous.users == 0:
        bpy.data.meshes.remove(previous)
    data.name = mesh_name
    current[TAG_POINTS] = len(data.vertices)
    current[TAG_WEIGHTS] = publish_digest


def _update_meshes(old_arm, new_meshes, old_meshes, sources: dict, names: dict, lines: list[str], *,
                   old_bones: set[str], new_bones: set[str], renames: dict[str, str]) -> None:
    """``names``: the old meshes' own names (they carry temporary ones during the import)."""
    by_source = {o[TAG_MESH]: o for o in old_meshes}
    deform = {b.name for b in old_arm.data.bones if logic.parse_chain(b.name) and not b.name.startswith("c_")}
    joined = [o for o in bpy.context.scene.objects
              if o.type == "MESH" and TAG_MESH not in o and o not in new_meshes
              and _uses_armature(o, old_arm) and any(g.name in deform for g in o.vertex_groups)]
    if joined:
        lines.append(f"{_some([o.name for o in joined])}: hair weights on a mesh this button did not import "
                     "(joined, or imported by hand), so meshes were not updated.")
    for mesh in new_meshes:
        source = sources[mesh]
        current = by_source.pop(source, None)
        if joined:
            bpy.data.objects.remove(mesh)
        elif current is None:
            mesh.parent = old_arm
            mesh.matrix_parent_inverse = old_arm.matrix_world.inverted()
            for mod in mesh.modifiers:
                if mod.type == "ARMATURE":
                    mod.object = old_arm
            _tag_mesh(mesh, source, new_bones)
            lines.append(f"New mesh: {mesh.name}")
        elif current.data.shape_keys or len(current.data.vertices) != current.get(TAG_POINTS):
            why = "has shape keys" if current.data.shape_keys else "was edited here"
            lines.append(f"{names[current]} {why}: left as it is.")
            bpy.data.objects.remove(mesh)
        else:
            _refresh_mesh(current, mesh, old_bones=old_bones, new_bones=new_bones, renames=renames,
                          name=names[current], lines=lines)
    for left in by_source.values():
        lines.append(f"{names[left]} is not in this publish: kept.")


def _mark_gone(arm: bpy.types.Object, gone: set[str], lines: list[str]) -> None:
    for name in _hair_bone_names(arm):
        bone = arm.data.bones[name]
        if name in gone:
            bone[TAG_GONE] = True
        elif TAG_GONE in bone:
            del bone[TAG_GONE]
    marked = sorted(n for n in gone if n in arm.data.bones)
    if marked:
        chains = sorted({p[1] for n in marked if (p := logic.parse_chain(n))})
        lines.append(f"Gone from the groom, kept ({len(marked)} bones): {_some(chains or marked)}")


def gone_bones_of(arm: bpy.types.Object) -> list[str]:
    return [b.name for b in arm.data.bones if b.get(TAG_GONE)]


def remove_gone_chains(context: Context, arm: bpy.types.Object) -> int:
    names = gone_bones_of(arm)
    if not names:
        return 0
    bones = _enter_edit(context, arm)
    for name in names:
        bones.remove(bones[name])
    bpy.ops.object.mode_set(mode="OBJECT")
    return len(names)


# ---------------------------------------------------------------------------
# The two layers, shapes and the head


def _control_shape() -> bpy.types.Object:
    shape = bpy.data.objects.get(SHAPE_NAME)
    if shape is not None:
        return shape
    mesh = bpy.data.meshes.new(SHAPE_NAME)
    n = 16
    verts = [(0.3 * math.cos(2 * math.pi * i / n), 0.0, 0.3 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    mesh.from_pydata(verts, [(i, (i + 1) % n) for i in range(n)], [])
    return bpy.data.objects.new(SHAPE_NAME, mesh)  # not linked to a scene: only bones use it


def _setup_layers(arm: bpy.types.Object, names: list[str]) -> None:
    shape = _control_shape()
    for name in names:
        pose_bone = arm.pose.bones.get(name)
        if pose_bone is None:
            continue
        if name.startswith("c_"):
            pose_bone.bone.use_deform = False
            if pose_bone.custom_shape is None:
                pose_bone.custom_shape = shape
            continue
        if "c_" + name not in arm.pose.bones:
            continue
        if any(c.type == "COPY_TRANSFORMS" and c.subtarget == "c_" + name for c in pose_bone.constraints):
            continue
        con = pose_bone.constraints.new("COPY_TRANSFORMS")
        con.name = CONTROL_CONSTRAINT
        con.target = arm
        con.subtarget = "c_" + name


def _setup_head(arm, head_armature, head_bone: str, lines: list[str]) -> None:
    root = arm.pose.bones[logic.ROOT_BONE]
    if root.parent is not None or any(c.type == "CHILD_OF" for c in root.constraints):
        return
    target = head_armature
    if target is None:
        found = [o for o in bpy.context.scene.objects
                 if o.type == "ARMATURE" and o is not arm and head_bone in o.data.bones
                 and logic.ROOT_BONE not in o.data.bones]
        target = found[0] if len(found) == 1 else None
    if target is None or target is arm or head_bone not in target.data.bones:
        lines.append(f"Not on a head: pick the character's armature and a bone ('{head_bone}'), then import again.")
        return
    con = root.constraints.new("CHILD_OF")
    con.name = HEAD_CONSTRAINT
    con.target = target
    con.subtarget = head_bone
    # from the head's rest, so a posed head at import time does not move the bind
    con.inverse_matrix = (target.matrix_world @ target.data.bones[head_bone].matrix_local).inverted()
    lines.append(f"{logic.ROOT_BONE} follows {target.name} > {head_bone}.")


# ---------------------------------------------------------------------------
# The whole import


def import_hair_rig(context: Context, filepath: str, *, head_armature=None,
                    head_bone: str = "head.x") -> HairRigResult:
    """Import the publish file, or update the hair rig already here with it. Never raises for a bad file."""
    path = Path(filepath)
    lines: list[str] = []
    if not path.is_file() or path.suffix.lower() not in {".fbx", ".usd", ".usda", ".usdc"}:
        return HairRigResult(False, [f"Pick the grooming publish's rig FBX or USD, not {path.name or 'nothing'}."])
    if context.object and context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    renamed: list[tuple[bpy.types.Object, str]] = []
    before = {kind: set(getattr(bpy.data, kind)) for kind in ("objects", "armatures", "meshes", "materials", "images", "actions")}
    try:
        old = _existing_rig(context)
        old_meshes: list[bpy.types.Object] = []
        if old is not None:
            if old.library or old.data.library or old.override_library:
                raise _Refused(f"{old.name} is linked: update the hair rig in its rig work file.")
            old_meshes = [o for o in context.scene.objects if o.type == "MESH" and TAG_MESH in o
                          and (_uses_armature(o, old) or o.parent == old)]
            # so the file's meshes come in under their own names, not .001
            for i, obj in enumerate(old_meshes):
                renamed.append((obj, obj.name))
                obj.name = f"__mfx_hair_{i}"

        arm, meshes = _load_file(context, path, lines)
        sources = {m: m.name for m in meshes}
        gone: set[str] = set()
        renames: dict[str, str] = {}
        map_file = logic.rig_map_path(path)
        if map_file.is_file():
            try:
                text = map_file.read_text(encoding="utf-8")
                gone = logic.gone_bones(text)
                renames = logic.renamed_bones(text)
            except ValueError as exc:
                lines.append(str(exc))

        if old is None:
            target = arm
            arm.name = ARMATURE_NAME
            arm.data.name = ARMATURE_NAME
            new_names = [b.name for b in arm.data.bones]
            for mesh in meshes:
                _tag_mesh(mesh, sources[mesh], set(new_names))
        else:
            target = old
            new_names = [b.name for b in arm.data.bones]
            old_bones = set(_publish_bone_names(old))
            gone |= set(_update_bones(context, old, arm, lines))
            _update_meshes(old, meshes, old_meshes, sources, dict(renamed), lines,
                           old_bones=old_bones, new_bones=set(new_names), renames=renames)
            temp_data = arm.data
            bpy.data.objects.remove(arm)
            if temp_data.users == 0:
                bpy.data.armatures.remove(temp_data)
    except _Refused as exc:
        _discard_new(before)
        _restore_names(renamed)
        return HairRigResult(False, [str(exc)])
    except Exception:
        _discard_new(before)
        _restore_names(renamed)
        raise
    _restore_names(renamed)

    target[TAG_SOURCE] = str(path)
    for name in new_names:
        target.data.bones[name][TAG_BONE] = True
    _setup_layers(target, new_names)
    _setup_head(target, head_armature, head_bone, lines)
    _mark_gone(target, gone, lines)
    context.view_layer.update()
    verb = "Updated" if old is not None else "Imported"
    lines.insert(0, f"{verb} {path.name}: {len(new_names)} bones.")
    return HairRigResult(True, lines, armature=target.name, updated=old is not None)


def _restore_names(renamed) -> None:
    for obj, name in renamed:
        obj.name = name


def _discard_new(before: dict) -> None:
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for kind, old in before.items():
        data = getattr(bpy.data, kind)
        for item in [i for i in data if i not in old]:
            data.remove(item)


# ---------------------------------------------------------------------------
# UI


class MONOFX_OT_hair_rig_import(Operator, ImportHelper):
    """Import the hair rig a grooming publish wrote, or update the one in this file (keys stay)"""

    bl_idname = "wm.mono_fx_hair_rig_import"
    bl_label = "Import MONO Hair Rig"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.fbx;*.usd;*.usda;*.usdc", options={"HIDDEN"})

    def invoke(self, context: Context, event) -> set[str]:
        latest = logic.latest_rig_file(Path(bpy.data.filepath) if bpy.data.filepath else None)
        if latest is not None:
            self.filepath = str(latest)
        return super().invoke(context, event)

    def execute(self, context: Context) -> set[str]:
        props = context.scene.monofx_pipeline_blender_props
        result = import_hair_rig(
            context, self.filepath,
            head_armature=props.hair_rig_head_armature,
            head_bone=props.hair_rig_head_bone.strip() or "head.x")
        props.hair_rig_status = "\n".join(result.lines)
        props.hair_rig_ok = result.ok
        self.report({"INFO"} if result.ok else {"ERROR"}, result.lines[0])
        return {"FINISHED"} if result.ok else {"CANCELLED"}


class MONOFX_OT_hair_rig_remove_gone(Operator):
    """Delete the bones of chains the groom no longer has (keys on them stop doing anything)"""

    bl_idname = "wm.mono_fx_hair_rig_remove_gone"
    bl_label = "Remove Gone Chains"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Context) -> set[str]:
        removed = 0
        try:
            for arm in find_hair_armatures():
                removed += remove_gone_chains(context, arm)
        except _Refused as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        props = context.scene.monofx_pipeline_blender_props
        props.hair_rig_status = f"Removed {removed} bones."
        props.hair_rig_ok = True
        self.report({"INFO"}, props.hair_rig_status)
        return {"FINISHED"}


def draw_hair_rig(layout, context: Context) -> None:
    props = context.scene.monofx_pipeline_blender_props
    rigs = find_hair_armatures()
    box = layout.box()
    box.label(text="MONO Hair Rig", icon="ARMATURE_DATA")
    col = box.column(align=True)
    col.prop(props, "hair_rig_head_armature", text="Head Rig")
    head = props.hair_rig_head_armature
    if head is not None:
        col.prop_search(props, "hair_rig_head_bone", head.data, "bones", text="Head Bone")
    else:
        col.prop(props, "hair_rig_head_bone", text="Head Bone")
    box.operator("wm.mono_fx_hair_rig_import",
                 text="Update Hair Rig..." if rigs else "Import MONO Hair Rig...", icon="IMPORT")
    gone = sum(len(gone_bones_of(a)) for a in rigs)
    if gone:
        box.operator("wm.mono_fx_hair_rig_remove_gone", text=f"Remove Gone Chains ({gone} bones)", icon="X")
    if props.hair_rig_status:
        status = box.column(align=True)
        for line in props.hair_rig_status.split("\n"):
            ui_style.status_label(status, line, ok=bool(props.hair_rig_ok))


CLASSES = (
    MONOFX_OT_hair_rig_import,
    MONOFX_OT_hair_rig_remove_gone,
)
