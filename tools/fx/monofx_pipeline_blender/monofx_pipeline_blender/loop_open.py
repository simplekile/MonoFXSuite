"""Loop Open: a curve rig on an edge loop to open / close eyes and mouths while modelling,
saved as shape keys (docs/plans/loop_open_v0_1.md).

A rig ``<rig>`` on mesh object M:
- modifier ``MonoFX Loop Open <rig>`` (node group from ``loop_open_nodes``) at the top of M's stack;
- point attribute ``mfx_lo_<rig>_t`` on M;
- collection ``LoopRig_<M>_<rig>`` (under ``MonoFX_LoopRig``) holding the live curve (hooked to the
  control empties), the hidden rest curve, the controls and the pivot, all parented to M.
Rig settings live on the live curve object as custom props (a Nodes modifier holds none in 5.2).
"""

from __future__ import annotations

import bmesh
import bpy
import numpy as np
from bpy.props import FloatProperty, IntProperty, StringProperty
from bpy.types import Context, Operator
from mathutils import Matrix, Vector

from . import loop_open_logic as lo
from . import loop_open_nodes

MOD_PREFIX = "MonoFX Loop Open "
ROOT_COLLECTION = "MonoFX_LoopRig"
REFUSE_PUBLISH = "Remove the Loop Open rig on {mesh} (its shape keys stay)"


def attr_name(rig: str) -> str:
    return f"mfx_lo_{rig}_t"


def hold_name(rig: str) -> str:
    """Point attribute: 1 on the loops selected beside the curve's loop (they move with it fully)."""
    return f"mfx_lo_{rig}_hold"


def find_rigs(ob) -> list[str]:
    if ob is None or ob.type != "MESH":
        return []
    return [
        m.name[len(MOD_PREFIX):]
        for m in ob.modifiers
        if m.type == "NODES"
        and m.name.startswith(MOD_PREFIX)
        and m.node_group is not None
        and m.node_group.name.startswith(loop_open_nodes.GROUP_NAME)
    ]


def has_any_rig(scene) -> list[str]:
    return [ob.name for ob in scene.objects if find_rigs(ob)]


def _modifier(ob, rig: str):
    return ob.modifiers.get(MOD_PREFIX + rig)


def _curve(ob, rig: str):
    mod = _modifier(ob, rig)
    return loop_open_nodes.get_input(mod, "Curve") if mod else None


def _controls(curve) -> list:
    hooks = [m for m in curve.modifiers if m.type == "HOOK" and m.name.startswith("ctrl_")]
    hooks.sort(key=lambda m: int(m.name.split("_")[1]))
    return [m.object for m in hooks]


def _mirror(ob) -> lo.Mirror | None:
    for m in ob.modifiers:
        if m.type != "MIRROR" or not m.show_viewport:
            continue
        axes = [i for i, on in enumerate(m.use_axis) if on]
        if not axes:
            continue
        axis = axes[0]
        origin = 0.0
        if m.mirror_object is not None:
            local = ob.matrix_world.inverted() @ m.mirror_object.matrix_world.translation
            origin = float(local[axis])
        return lo.Mirror(axis, origin, max(float(m.merge_threshold), 1e-4))
    return None


def _point_at(lp: np.ndarray, t: np.ndarray, closed: bool, tv: float) -> np.ndarray:
    if closed:
        lp = np.vstack([lp, lp[:1]])
        t = np.concatenate([t, [1.0]])
    return np.array([np.interp(tv, t, lp[:, i]) for i in range(3)])


def _rings(bm, loop: list[int], steps: int = 2) -> list[int]:
    seen = set(loop)
    front = set(loop)
    for _ in range(steps):
        nxt = set()
        for vi in front:
            for e in bm.verts[vi].link_edges:
                o = e.other_vert(bm.verts[vi]).index
                if o not in seen:
                    nxt.add(o)
        seen |= nxt
        front = nxt
    return sorted(seen)


def _new_curve(name: str, pts: np.ndarray, closed: bool, parent, coll, corners=()):
    """A Bezier through ``pts``: Auto handles, Vector at ``corners``.

    When a lid closes, the controls on both sides of a corner meet, which leaves an Auto
    handle there no direction: the upper and lower curves left the corner in opposite
    directions (a leaf-shaped gap). A Vector handle points at its neighbour on each side.
    """
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(pts) - 1)
    sp.use_cyclic_u = closed  # before the handle types, so the handles are worked out cyclic
    for bp, p in zip(sp.bezier_points, pts):
        bp.co = Vector(p)
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    for i in corners:
        sp.bezier_points[i].handle_left_type = sp.bezier_points[i].handle_right_type = "VECTOR"
    sp.resolution_u = loop_open_nodes.CURVE_RESOLUTION
    cu.resolution_u = loop_open_nodes.CURVE_RESOLUTION
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    ob.parent = parent
    ob.matrix_parent_inverse = Matrix.Identity(4)
    return ob


def _new_empty(name: str, loc, kind: str, size: float, parent, coll):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = kind
    e.empty_display_size = size
    e.show_in_front = True  # a control on the skin is half inside it, and hidden once dragged in
    coll.objects.link(e)
    e.parent = parent
    e.matrix_parent_inverse = Matrix.Identity(4)
    e.location = Vector(loc)
    return e


def _evaluated_points(context: Context, curve_ob) -> np.ndarray:
    """The curve's evaluated points in its own space, in order (what Curve to Points gives)."""
    dg = context.evaluated_depsgraph_get()
    dg.update()
    ev = curve_ob.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        co = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
    finally:
        ev.to_mesh_clear()
    return co.reshape(-1, 3)


def _rig_collection(context: Context, name: str):
    scene_coll = context.scene.collection
    root = bpy.data.collections.get(ROOT_COLLECTION)
    if root is None:
        root = bpy.data.collections.new(ROOT_COLLECTION)
    if root.name not in scene_coll.children:
        scene_coll.children.link(root)
    coll = bpy.data.collections.new(name)
    root.children.link(coll)
    return coll


def _ensure_object_mode(context: Context) -> None:
    if context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


class _Selection:
    """The selected loop (and the loops held beside it), read in Edit Mode before any change."""

    def __init__(self, ob) -> None:
        bm = bmesh.from_edit_mesh(ob.data)
        bm.verts.ensure_lookup_table()
        sel_v = [v.index for v in bm.verts if v.select]
        sel_e = [(e.verts[0].index, e.verts[1].index) for e in bm.edges if e.select]
        pos = np.array([tuple(v.co) for v in bm.verts], dtype=float)
        mirror = _mirror(ob)
        held: list[int] = []
        try:
            order, closed = lo.order_loop(sel_v, sel_e)
        except lo.LoopError:
            # several loops side by side: the curve on the opening's edge, the rest held
            sv = set(sel_v)
            edges = [(e.verts[0].index, e.verts[1].index) for e in bm.edges
                     if e.verts[0].index in sv and e.verts[1].index in sv]
            faces = [tuple(v.index for v in f.verts) for f in bm.faces
                     if all(v.index in sv for v in f.verts)]
            loop_v, loop_e = lo.band_loop(sel_v, edges, faces, pos, mirror)
            order, closed = lo.order_loop(loop_v, loop_e)
            held = sorted(sv - set(loop_v))
        lo.check_open_ends(pos[order], closed, mirror)
        self.fr = lo.loop_frame(order, pos, closed, mirror)
        self.pos = pos
        self.closed = closed
        self.mirror = mirror
        self.held = held
        self.ring_pts = pos[_rings(bm, self.fr.order)]


class MONOFX_OT_loop_open_build(Operator):
    bl_idname = "mesh.monofx_loop_open_build"
    bl_label = "Build from Selected Loop"
    bl_description = "Build a curve rig on the selected edge loop (eye or mouth opening)"
    bl_options = {"REGISTER", "UNDO"}

    rig_name: StringProperty(name="Name", default="")
    controls_per_side: IntProperty(name="Controls per side", default=3, min=1, max=7)

    @classmethod
    def poll(cls, context: Context) -> bool:
        ob = context.active_object
        return ob is not None and ob.type == "MESH" and context.mode == "EDIT_MESH"

    def execute(self, context: Context) -> set[str]:
        ob = context.active_object
        try:
            sel = _Selection(ob)
        except lo.LoopError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        # The eyeball: another selected mesh that is not part of a rig.
        eyeball = next(
            (
                o
                for o in context.selected_objects
                if o is not ob and o.type == "MESH" and not o.name.startswith("LoopRig_")
            ),
            None,
        )
        if eyeball is not None:
            pivot = np.array(ob.matrix_world.inverted() @ eyeball.matrix_world.translation)
        else:
            pivot, _r = lo.fit_sphere(sel.ring_pts)

        _ensure_object_mode(context)
        if eyeball is not None:
            eyeball.select_set(False)

        existing = set(find_rigs(ob))
        x_mean = float(sel.pos[sel.fr.order][:, 0].mean())
        rig = self.rig_name.strip() or lo.default_rig_name(x_mean, existing)
        if rig in existing:
            rig = lo.unique_name(rig, existing)
        n = _make_rig(context, ob, rig, self.controls_per_side, sel, pivot)
        extra = f", {len(sel.held)} vertices held" if sel.held else ""
        self.report({"INFO"}, f"Loop Open rig {rig}: {n} controls{extra}")
        return {"FINISHED"}


class MONOFX_OT_loop_open_update(Operator):
    bl_idname = "mesh.monofx_loop_open_update"
    bl_label = "Update Loops"
    bl_description = (
        "Build this rig again on the selected loops, keeping its name, Radius, Slide, Meet, pivot "
        "and saved shape keys (the controls go back to rest)"
    )
    bl_options = {"REGISTER", "UNDO"}

    rig: StringProperty(name="Rig", default="")

    @classmethod
    def poll(cls, context: Context) -> bool:
        ob = context.active_object
        return context.mode == "EDIT_MESH" and bool(find_rigs(ob))

    def execute(self, context: Context) -> set[str]:
        ob = context.active_object
        rig = self.rig or find_rigs(ob)[0]
        curve = _curve(ob, rig)
        mod = _modifier(ob, rig)
        if curve is None or mod is None:
            self.report({"ERROR"}, f"No Loop Open rig {rig!r} on {ob.name}: Remove it and Build")
            return {"CANCELLED"}
        shared = _sharing_meshes(ob, curve)
        if shared:
            self.report({"ERROR"}, "Controls shared with " + ", ".join(o.name for o in shared)
                        + ": Remove the rig and Build")
            return {"CANCELLED"}
        try:
            sel = _Selection(ob)
        except lo.LoopError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        keep = {key: loop_open_nodes.get_input(mod, key) for key in ("Radius", "Slide on Sphere")}
        meet = curve.get("monofx_meet")
        piv = next((o for o in curve.users_collection[0].objects if o.name.endswith("_pivot")), None)
        pivot = np.array(piv.location) if piv is not None else lo.fit_sphere(sel.ring_pts)[0]
        k = lo.controls_per_side(len(_controls(curve)), bool(curve.get("monofx_closed", True)))
        index = list(ob.modifiers).index(mod)

        _ensure_object_mode(context)
        _remove_rig(ob, rig)
        n = _make_rig(context, ob, rig, k, sel, pivot)
        mod = _modifier(ob, rig)
        for key, value in keep.items():
            if value is not None:
                loop_open_nodes.set_input(mod, key, value)
        if meet is not None:
            _curve(ob, rig)["monofx_meet"] = meet
        ob.modifiers.move(0, min(index, len(ob.modifiers) - 1))
        bpy.ops.object.mode_set(mode="EDIT")
        extra = f", {len(sel.held)} vertices held" if sel.held else ""
        self.report({"INFO"}, f"Loop Open rig {rig} updated: {n} controls{extra}")
        return {"FINISHED"}


def _make_rig(context: Context, ob, rig: str, k: int, sel: _Selection, pivot) -> int:
    """Curve, controls, pivot, attributes and modifier of a new rig (Object Mode). Returns the
    number of controls."""
    fr, pos, closed, mirror, held = sel.fr, sel.pos, sel.closed, sel.mirror, sel.held
    ts = lo.control_ts(closed, k)
    lp = pos[fr.order]
    pts = np.array([_point_at(lp, fr.t, closed, float(tv)) for tv in ts])
    size = max(fr.width, 1e-4) * 0.06

    coll = _rig_collection(context, f"LoopRig_{ob.name}_{rig}")
    corners = (0, k + 1) if closed else (k + 1,)
    live = _new_curve(f"LoopRig_{rig}_curve", pts, closed, ob, coll, corners)
    rest = _new_curve(f"LoopRig_{rig}_rest", pts, closed, ob, coll, corners)
    rest.hide_render = True
    rest.hide_set(True)
    live.hide_select = True
    live.show_in_front = True
    live.hide_render = True
    for i, p in enumerate(pts):
        e = _new_empty(f"LoopRig_{rig}_ctrl_{i}", p, "SPHERE", size, ob, coll)
        e["monofx_rest"] = [float(x) for x in p]
        e.hide_render = True
        if not closed and mirror is not None and i in (0, len(pts) - 1):
            e.lock_location[mirror.axis] = True
        hook = live.modifiers.new(f"ctrl_{i}", "HOOK")
        hook.object = e
        hook.vertex_indices_set([3 * i, 3 * i + 1, 3 * i + 2])
        hook.matrix_inverse = Matrix.Translation(-Vector(p))
    piv = _new_empty(f"LoopRig_{rig}_pivot", pivot, "PLAIN_AXES", size * 2.0, ob, coll)
    piv.hide_render = True

    live["monofx_loop_rig"] = rig
    live["monofx_closed"] = closed
    live["monofx_meet"] = 0.3 if closed else 0.5
    live["monofx_pairs"] = [x for pair in lo.control_pairs(closed, k) for x in pair]
    live["monofx_state"] = ""

    name = attr_name(rig)
    if name in ob.data.attributes:
        ob.data.attributes.remove(ob.data.attributes[name])
    attr = ob.data.attributes.new(name, "FLOAT", "POINT")
    vals = np.full(len(ob.data.vertices), -1.0)
    vals[fr.order] = lo.polyline_params(pos[fr.order], _evaluated_points(context, rest), closed)
    attr.data.foreach_set("value", vals)
    hname = hold_name(rig)
    if hname in ob.data.attributes:
        ob.data.attributes.remove(ob.data.attributes[hname])
    if held:
        hattr = ob.data.attributes.new(hname, "FLOAT", "POINT")
        hv = np.zeros(len(ob.data.vertices))
        hv[held] = 1.0
        hattr.data.foreach_set("value", hv)

    ng = loop_open_nodes.ensure_node_group()
    mod = ob.modifiers.new(MOD_PREFIX + rig, "NODES")
    mod.node_group = ng
    for key, value in (
        ("Curve", live),
        ("Rest Curve", rest),
        ("T Attribute", name),
        ("Hold Attribute", hname if held else ""),
        ("Radius", 0.5 * fr.width),
        ("Slide on Sphere", closed),
        ("Pivot", piv),
        ("Mirror Axis", mirror.axis if mirror else -1),
        ("Mirror Origin", mirror.origin if mirror else 0.0),
        ("Pair Total", float((len(pts) - (0 if closed else 1)) * loop_open_nodes.CURVE_RESOLUTION)),
    ):
        loop_open_nodes.set_input(mod, key, value)
    ob.modifiers.move(len(ob.modifiers) - 1, 0)

    context.view_layer.objects.active = ob
    return len(pts)


class _RigOp:
    rig: StringProperty(name="Rig", default="")

    @classmethod
    def poll(cls, context: Context) -> bool:
        return bool(find_rigs(_owner_mesh(context)))

    def _rig(self, context: Context):
        ob = _owner_mesh(context)
        rig = self.rig or (find_rigs(ob) or [""])[0]
        curve = _curve(ob, rig)
        if curve is None:
            self.report({"ERROR"}, f"No Loop Open rig {rig!r} on {ob.name}")
            return None, None, None
        return ob, rig, curve


class MONOFX_OT_loop_open_close(_RigOp, Operator):
    bl_idname = "object.monofx_loop_open_close"
    bl_label = "Close"
    bl_description = "Bring each upper control to its lower one (they meet at Meet)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Context) -> set[str]:
        ob, rig, curve = self._rig(context)
        if curve is None:
            return {"CANCELLED"}
        ctrls = _controls(curve)
        pos = np.array([tuple(c.location) for c in ctrls], dtype=float)
        flat = list(curve.get("monofx_pairs", []))
        pairs = list(zip(flat[0::2], flat[1::2]))
        mod = _modifier(ob, rig)
        pivot = None
        if loop_open_nodes.get_input(mod, "Slide on Sphere"):
            piv = loop_open_nodes.get_input(mod, "Pivot")
            if piv is not None:
                pivot = np.array(tuple(piv.location), dtype=float)
        out = lo.close_positions(pos, pairs, float(curve.get("monofx_meet", 0.3)), pivot)
        for c, p in zip(ctrls, out):
            c.location = Vector(p)
        curve["monofx_state"] = "close"
        return {"FINISHED"}


class MONOFX_OT_loop_open_open(_RigOp, Operator):
    bl_idname = "object.monofx_loop_open_open"
    bl_label = "Open"
    bl_description = "Put every control back where it was built"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Context) -> set[str]:
        _ob, _rig, curve = self._rig(context)
        if curve is None:
            return {"CANCELLED"}
        for c in _controls(curve):
            rest = c.get("monofx_rest")
            if rest is not None:
                c.location = Vector(tuple(rest))
        curve["monofx_state"] = "open"
        return {"FINISHED"}


def _side_rings(ob, rig: str, steps: int = 3):
    """Mean rest position of the mesh just beside each half of the loop (first half, second half)."""
    me = ob.data
    t = np.zeros(len(me.vertices))
    me.attributes[attr_name(rig)].data.foreach_get("value", t)
    total = float(loop_open_nodes.get_input(_modifier(ob, rig), "Pair Total") or 0.0)
    loop = set(np.where(t >= 0)[0].tolist())
    if total <= 0 or not loop:
        return None, None
    adj: dict[int, list[int]] = {}
    for e in me.edges:
        a, b = e.vertices
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)

    def grow(seed: set[int]) -> set[int]:
        seen, cur = set(seed) | loop, set(seed)
        for _ in range(steps):
            cur = {n for v in cur for n in adj.get(v, ()) if n not in seen}
            seen |= cur
        return seen - loop

    side_a = grow({i for i in loop if 0 < t[i] < total / 2})
    side_b = grow({i for i in loop if t[i] > total / 2})
    side_a, side_b = side_a - side_b, side_b - side_a
    if not side_a or not side_b:
        return None, None
    co = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    return co[sorted(side_a)].mean(axis=0), co[sorted(side_b)].mean(axis=0)


class MONOFX_OT_loop_open_wide(_RigOp, Operator):
    bl_idname = "object.monofx_loop_open_wide"
    bl_label = "Open Wide"
    bl_description = (
        "Open the loop wider than it was built: for a mouth or eye modelled closed, where Open only "
        "puts the controls back"
    )
    bl_options = {"REGISTER", "UNDO"}

    amount: FloatProperty(
        name="Opening", description="Opening in the middle, as a share of the loop's width",
        default=0.4, min=0.0, soft_max=1.0, subtype="FACTOR",
    )
    upper_share: FloatProperty(
        name="Upper share", description="How much of the opening the upper side takes (a jaw opens "
        "mostly below: lower it)", default=0.5, min=0.0, max=1.0, subtype="FACTOR",
    )

    def execute(self, context: Context) -> set[str]:
        ob, rig, curve = self._rig(context)
        if curve is None:
            return {"CANCELLED"}
        ctrls = _controls(curve)
        if any(c.get("monofx_rest") is None for c in ctrls):
            self.report({"ERROR"}, f"{rig}: a control has lost its rest place; build the rig again")
            return {"CANCELLED"}
        rest = np.array([tuple(c["monofx_rest"]) for c in ctrls], dtype=float)
        closed = bool(curve.get("monofx_closed", True))
        k = (len(ctrls) - (2 if closed else 3)) // 2
        mod = _modifier(ob, rig)
        piv = loop_open_nodes.get_input(mod, "Pivot")
        pivot = np.array(tuple(piv.location), dtype=float) if piv is not None else None
        axis = int(loop_open_nodes.get_input(mod, "Mirror Axis"))
        if closed:
            width = float(np.linalg.norm(rest[k + 1] - rest[0]))
        else:
            origin = float(loop_open_nodes.get_input(mod, "Mirror Origin"))
            width = 2.0 * abs(float(rest[k + 1][axis]) - origin)
        d = lo.open_direction(rest, closed, k, pivot, axis)
        a, b = rest[1 : k + 1].mean(axis=0), rest[k + 2 : 2 * k + 2].mean(axis=0)
        near_a, near_b = _side_rings(ob, rig)
        a_up = lo.side_a_up(a, b, near_a, near_b, d, width)
        slide = bool(loop_open_nodes.get_input(mod, "Slide on Sphere"))
        out = lo.wide_positions(
            rest, closed, k, self.amount * width, self.upper_share, d, a_up, pivot if slide else None
        )
        for c, p in zip(ctrls, out):
            c.location = Vector(p)
        curve["monofx_state"] = "wide"
        return {"FINISHED"}


class MONOFX_OT_loop_open_save_shape(_RigOp, Operator):
    bl_idname = "object.monofx_loop_open_save_shape"
    bl_label = "Save Shape Key"
    bl_description = "Save this rig's current shape as a shape key (value 0); the mesh stays as it is"
    bl_options = {"REGISTER", "UNDO"}

    key_name: StringProperty(name="Shape key", default="")

    def invoke(self, context: Context, event) -> set[str]:
        ob, rig, curve = self._rig(context)
        if curve is None:
            return {"CANCELLED"}
        self.rig = rig
        keys = ob.data.shape_keys
        existing = {k.name for k in keys.key_blocks} if keys else set()
        self.key_name = lo.shape_key_name(rig, str(curve.get("monofx_state", "")), existing)
        return context.window_manager.invoke_props_dialog(self, confirm_text="Save")

    def execute(self, context: Context) -> set[str]:
        ob, rig, curve = self._rig(context)
        if curve is None:
            return {"CANCELLED"}
        _ensure_object_mode(context)
        if ob.data.shape_keys is None:
            ob.shape_key_add(name="Basis", from_mix=False)
        keys = ob.data.shape_keys
        existing = {k.name for k in keys.key_blocks}
        name = self.key_name.strip() or lo.shape_key_name(
            rig, str(curve.get("monofx_state", "")), existing
        )
        if name in existing:
            name = lo.unique_name(name, existing)
        co = _rig_only_positions(context, ob, rig)
        if co is None:
            self.report({"ERROR"}, "The rig changed the vertex count: no shape key saved")
            return {"CANCELLED"}
        key = ob.shape_key_add(name=name, from_mix=False)
        key.data.foreach_set("co", co.ravel())
        key.value = 0.0
        ob.data.update()
        self.report({"INFO"}, f"Saved shape key {key.name}")
        return {"FINISHED"}


def _rig_only_positions(context: Context, ob, rig: str) -> np.ndarray | None:
    """Vertex positions with only this rig on the bare Basis (other modifiers and keys off).

    Blender's Apply as Shape Key refuses a Geometry Nodes modifier, so the evaluated mesh is
    read with everything else switched off for the read and put back after.
    """
    keys = ob.data.shape_keys
    ref = keys.reference_key if keys else None
    saved_keys = (
        {k.name: k.value for k in keys.key_blocks if k != ref} if keys else {}
    )
    only = ob.show_only_shape_key
    saved_mods = {m.name: m.show_viewport for m in ob.modifiers}
    target = MOD_PREFIX + rig
    try:
        ob.show_only_shape_key = False
        if keys:
            for k in keys.key_blocks:
                if k != ref:
                    k.value = 0.0
        for m in ob.modifiers:
            m.show_viewport = m.name == target
        dg = context.evaluated_depsgraph_get()
        dg.update()
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        try:
            if len(me.vertices) != len(ob.data.vertices):
                return None
            co = np.zeros(len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
        finally:
            ev.to_mesh_clear()
    finally:
        for m in ob.modifiers:
            if m.name in saved_mods:
                m.show_viewport = saved_mods[m.name]
        if keys:
            for k in keys.key_blocks:
                if k.name in saved_keys:
                    k.value = saved_keys[k.name]
        ob.show_only_shape_key = only
    return co.reshape(-1, 3)


class MONOFX_OT_loop_open_remove(_RigOp, Operator):
    bl_idname = "object.monofx_loop_open_remove"
    bl_label = "Remove Rig"
    bl_description = "Remove this rig (curve, controls, modifier); saved shape keys stay"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Context) -> set[str]:
        ob = _owner_mesh(context)
        rig = self.rig or (find_rigs(ob) or [""])[0]
        if rig not in find_rigs(ob):
            self.report({"ERROR"}, f"No Loop Open rig {rig!r} on {ob.name}")
            return {"CANCELLED"}
        _remove_rig(ob, rig)
        self.report({"INFO"}, f"Removed Loop Open rig {rig}")
        return {"FINISHED"}


def _remove_rig(ob, rig: str) -> None:
    """Curve, controls, collection, modifier and attributes of ``rig`` go (Object Mode)."""
    curve = _curve(ob, rig)  # None when deleted by hand: the rest still goes
    shared = _sharing_meshes(ob, curve)
    colls = list(curve.users_collection) if curve is not None and not shared else []
    named = bpy.data.collections.get(f"LoopRig_{ob.name}_{rig}")
    if named is not None and named not in colls and not shared:
        colls.append(named)
    for coll in colls:
        if coll.name.startswith("LoopRig_"):
            for o in list(coll.objects):
                data = o.data
                bpy.data.objects.remove(o, do_unlink=True)
                if data is not None and data.users == 0:
                    bpy.data.curves.remove(data)
            bpy.data.collections.remove(coll)
    root = bpy.data.collections.get(ROOT_COLLECTION)
    if root is not None and not root.children and not root.objects:
        bpy.data.collections.remove(root)
    mod = _modifier(ob, rig)
    if mod is not None:
        ob.modifiers.remove(mod)
    for name in (attr_name(rig), hold_name(rig)):
        attr = ob.data.attributes.get(name)
        if attr is not None:
            ob.data.attributes.remove(attr)


class MONOFX_OT_loop_open_select_controls(_RigOp, Operator):
    bl_idname = "object.monofx_loop_open_select_controls"
    bl_label = "Select Controls"
    bl_description = "Select this rig's controls"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Context) -> set[str]:
        _ob, _rig, curve = self._rig(context)
        if curve is None:
            return {"CANCELLED"}
        _ensure_object_mode(context)
        for o in context.selected_objects:
            o.select_set(False)
        ctrls = _controls(curve)
        for c in ctrls:
            c.select_set(True)
        if ctrls:
            context.view_layer.objects.active = ctrls[0]
        return {"FINISHED"}


def _sharing_meshes(ob, curve) -> list:
    """Other meshes whose Loop Open modifier reads ``curve`` (a mesh duplicated with its rig)."""
    if curve is None:
        return []
    return [
        o
        for o in bpy.data.objects
        if o is not ob and any(_curve(o, r) == curve for r in find_rigs(o))
    ]


def _owner_mesh(context: Context):
    """The mesh whose rigs the tab shows: the active mesh, or the parent of an active control."""
    ob = context.active_object
    if ob is not None and ob.type != "MESH" and ob.parent is not None and find_rigs(ob.parent):
        return ob.parent
    return ob


def draw_loop_open_tab(layout, context: Context) -> None:
    scene = context.scene
    box = layout.box()
    box.label(text="Loop Open", icon="CURVE_BEZCIRCLE")
    row = box.row(align=True)
    row.prop(scene, "monofx_loop_open_name", text="Name")
    row.prop(scene, "monofx_loop_open_controls", text="Per side")
    op_row = box.row()
    op_row.enabled = context.mode == "EDIT_MESH"
    op = op_row.operator(MONOFX_OT_loop_open_build.bl_idname, icon="ADD")
    op.rig_name = scene.monofx_loop_open_name
    op.controls_per_side = scene.monofx_loop_open_controls
    if context.mode != "EDIT_MESH":
        box.label(text="Select one edge loop in Edit Mode", icon="INFO")

    ob = _owner_mesh(context)
    rigs = find_rigs(ob)
    if not rigs:
        return
    layout.label(text=f"Rigs on {ob.name}")
    for rig in rigs:
        mod = _modifier(ob, rig)
        curve = _curve(ob, rig)
        col = layout.box().column(align=False)
        head = col.row(align=True)
        head.label(text=rig, icon="MOD_CURVE")
        shared = _sharing_meshes(ob, curve)
        upd = head.row(align=True)
        upd.enabled = context.mode == "EDIT_MESH" and ob == context.active_object
        upd.operator(MONOFX_OT_loop_open_update.bl_idname, icon="FILE_REFRESH", text="").rig = rig
        for idname, icon, text in (
            (MONOFX_OT_loop_open_select_controls.bl_idname, "RESTRICT_SELECT_OFF", ""),
            (MONOFX_OT_loop_open_remove.bl_idname, "X", ""),
        ):
            o = head.operator(idname, icon=icon, text=text)
            o.rig = rig
        if shared:
            col.label(text="Controls shared with " + ", ".join(o.name for o in shared), icon="INFO")
        buttons = col.row(align=True)
        for idname, icon in (
            (MONOFX_OT_loop_open_close.bl_idname, "HIDE_ON"),
            (MONOFX_OT_loop_open_open.bl_idname, "HIDE_OFF"),
            (MONOFX_OT_loop_open_wide.bl_idname, "FULLSCREEN_ENTER"),
        ):
            buttons.operator(idname, icon=icon).rig = rig
        settings = col.column(align=True)
        slot, _ident = loop_open_nodes.input_slot(mod, "Radius")
        if slot is not None:
            settings.prop(slot, "value", text="Radius")
        slot, _ident = loop_open_nodes.input_slot(mod, "Slide on Sphere")
        if slot is not None:
            settings.prop(slot, "value", text="Slide on sphere")
        if curve is not None and "monofx_meet" in curve:
            settings.prop(curve, '["monofx_meet"]', text="Meet", slider=True)
        col.operator(MONOFX_OT_loop_open_save_shape.bl_idname, icon="SHAPEKEY_DATA").rig = rig


classes = (
    MONOFX_OT_loop_open_build,
    MONOFX_OT_loop_open_update,
    MONOFX_OT_loop_open_close,
    MONOFX_OT_loop_open_open,
    MONOFX_OT_loop_open_wide,
    MONOFX_OT_loop_open_save_shape,
    MONOFX_OT_loop_open_remove,
    MONOFX_OT_loop_open_select_controls,
)


def register_props() -> None:
    bpy.types.Scene.monofx_loop_open_name = StringProperty(
        name="Name", description="Rig name (empty: Loop_L / Loop_R / Loop_C)", default=""
    )
    bpy.types.Scene.monofx_loop_open_controls = IntProperty(
        name="Controls per side", default=3, min=1, max=7
    )


def unregister_props() -> None:
    for name in ("monofx_loop_open_name", "monofx_loop_open_controls"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)

