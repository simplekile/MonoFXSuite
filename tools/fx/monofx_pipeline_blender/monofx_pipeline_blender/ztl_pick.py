"""
Pick the subtools of a dropped ZBrush ``.ztl`` right on the model.

A drop shows every subtool see-through (``ztl_import.show_previews``). Selecting one turns it orange, the
bar at the bottom of the 3D View imports what is selected, and an imported subtool stands there solid,
in its preview's place, while the rest stays to pick from until Done.

The bar is one gizmo with a part for each button: hover, click and tooltip are Blender's own, and no
modal operator holds the view. Its Detail button opens the panel that is also in the sidebar.
"""

from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import blf
import bpy
import gpu
from bpy.app.handlers import persistent
from bpy.props import FloatProperty, PointerProperty
from bpy.types import Context, Gizmo, GizmoGroup, Operator, Panel, PropertyGroup
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader

from . import ztl_import as ztl
from . import ztl_reader as reader
from .ztl_import import TAG_COUNT, TAG_PREVIEW, millions, previews, selected_previews, subtools

HOVER_SECONDS = 1.5  # how long the label at the cursor stays after the last move


# ---------------------------------------------------------------------------
# Settings, and what a click on Import takes


def _rescale(self, _context: Context) -> None:
    for coll in ztl.preview_collections():
        for ob in coll.objects:
            if ob.get(TAG_PREVIEW):
                ob.scale = [self.scale / ob[TAG_PREVIEW]["scale"]] * 3


class MONOFX_PG_ztl(ztl.Detail, PropertyGroup):
    """How the picked subtools come in. The previews show Scale at once."""

    scale: FloatProperty(
        name="Scale",
        description="Blender metres for one ZBrush unit. ZBrush files have no real-world size",
        default=0.1, min=1e-6, soft_min=0.001, soft_max=10.0, precision=3, update=_rescale,
    )


def imported() -> int:
    """How many subtools were already picked from the previews in the scene."""
    return sum(c.get(TAG_COUNT, 0) for c in ztl.preview_collections())


def targets(context: Context) -> List[bpy.types.Object]:
    """The selected previews. With none selected: all that show, until the first import."""
    return selected_previews(context) or ([] if imported() else previews(context))


def sizes(objects: List[bpy.types.Object]) -> List[reader.Size]:
    return [reader.Size(*ob[TAG_PREVIEW]["size"]) for ob in objects]


class MONOFX_OT_ztl_picked(Operator):
    """Import the selected subtools"""

    bl_idname = "wm.mono_fx_ztl_picked"
    bl_label = "Import Selected Subtools"
    bl_options = set()  # the progress operator is the undo step

    @classmethod
    def description(cls, context: Context, _properties) -> str:
        chosen = targets(context)
        faces = context.scene.monofx_ztl.faces_of(sizes(chosen))
        which = "the selected subtools" if selected_previews(context) else "every subtool shown"
        return f"Import {which}: {len(chosen)}, about {millions(faces)} faces. Esc stops it"

    @classmethod
    def poll(cls, context: Context) -> bool:
        if ztl._JOB is not None:
            cls.poll_message_set("A ZTL is already being imported")
            return False
        if not targets(context):
            cls.poll_message_set("Click the subtools you need first")
            return False
        return True

    def execute(self, context: Context) -> set[str]:
        tags = [ob[TAG_PREVIEW].to_dict() for ob in targets(context)]
        files, only = [], {}
        for path in dict.fromkeys(t["file"] for t in tags):
            picked = {t["subtool"]: t["name"] for t in tags if t["file"] == path}
            try:
                found = reader.scan(path)
            except (reader.ZtlError, OSError):
                found = []
            if any(i >= len(found) or found[i].name != name for i, name in picked.items()):
                self.report({"ERROR"}, f"{Path(path).name} was moved or changed since the preview: drop it again")
                return {"CANCELLED"}
            only[len(files)] = sorted(picked)
            files.append(path)
        how = context.scene.monofx_ztl
        return ztl.run_job(self, context, ztl.ZtlJob(files, int(how.detail), how.scale, how.flip_v, how.reduce,
                                                     only=only))


class MONOFX_OT_ztl_done(Operator):
    """Take the subtools that were not imported out of the scene"""

    bl_idname = "wm.mono_fx_ztl_done"
    bl_label = "Done"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, _context: Context) -> bool:
        return ztl._JOB is None

    def execute(self, _context: Context) -> set[str]:
        ztl.remove_previews()
        return {"FINISHED"}


class MONOFX_OT_ztl_options(Operator):
    """How many faces each subtool comes in with, its scale and its UVs"""

    bl_idname = "wm.mono_fx_ztl_options"
    bl_label = "Import Options"
    bl_options = {"INTERNAL"}

    def execute(self, _context: Context) -> set[str]:
        return bpy.ops.wm.call_panel(name=MONOFX_PT_ztl.bl_idname, keep_open=True)


# ---------------------------------------------------------------------------
# Orange for what is selected


@persistent
def tint(_scene, depsgraph) -> None:
    """Follows the selection whatever changed it: a click, a box, the Outliner, undo."""
    if depsgraph.mode != "VIEWPORT":
        return
    for coll in ztl.preview_collections():
        for ob in coll.objects:
            if ob.get(TAG_PREVIEW) and ob.material_slots:
                link = "OBJECT" if ob.select_get(view_layer=depsgraph.view_layer) else "DATA"
                if ob.material_slots[0].link != link:
                    ob.material_slots[0].link = link


# ---------------------------------------------------------------------------
# Drawing in pixels


def _theme():
    return bpy.context.preferences.themes[0].user_interface


@lru_cache(maxsize=1)
def _box_shader():
    """A rounded box as one triangle, cut by the distance to its edge. Built from more, the smoothing Blender draws
    gizmos with shows every edge between two triangles as a streak."""
    info = gpu.types.GPUShaderCreateInfo()
    face = gpu.types.GPUStageInterfaceInfo("monofx_ztl_box")
    face.smooth("VEC2", "at")
    info.push_constant("MAT4", "ModelViewProjectionMatrix")
    info.push_constant("VEC4", "box")  # its middle, half its size
    info.push_constant("VEC4", "color")
    info.push_constant("FLOAT", "radius")
    info.vertex_in(0, "VEC2", "pos")
    info.vertex_out(face)
    info.fragment_out(0, "VEC4", "ink")
    info.vertex_source("void main() { at = pos; gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0); }")
    info.fragment_source("""
void main() {
    vec2 d = abs(at - box.xy) - box.zw + radius;
    float outside = length(max(d, 0.0)) + min(max(d.x, d.y), 0.0) - radius;
    ink = vec4(color.rgb, color.a * clamp(0.5 - outside, 0.0, 1.0));
}""")
    return gpu.shader.create_from_info(info)


def _linear(c: float) -> float:
    """The view's drawing target encodes to sRGB itself; Blender's own shaders undo that, one made here has to."""
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _box(x: float, y: float, w: float, h: float, r: float, color) -> None:
    shader = _box_shader()
    m = 1.0  # room for the soft edge
    corners = [(x - m, y - m), (x + 2 * (w + 2 * m), y - m), (x - m, y + 2 * (h + 2 * m))]
    batch = batch_for_shader(shader, "TRIS", {"pos": corners})
    shader.bind()
    to_view = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
    shader.uniform_float("ModelViewProjectionMatrix", to_view)
    shader.uniform_float("box", (x + w / 2, y + h / 2, w / 2, h / 2))
    shader.uniform_float("radius", min(r, w / 2, h / 2))
    shader.uniform_float("color", (*map(_linear, color[:3]), color[3] if len(color) == 4 else 1.0))
    gpu.state.blend_set("ALPHA")
    batch.draw(shader)
    gpu.state.blend_set("NONE")


def _text(text: str, x: float, y: float, size: float, color) -> None:
    blf.size(0, size)
    blf.color(0, *color[:3], 1.0)
    blf.position(0, round(x), round(y), 0)
    blf.draw(0, text)


def _width(text: str, size: float) -> float:
    blf.size(0, size)
    return blf.dimensions(0, text)[0]


def _free_span(context: Context) -> tuple[float, float]:
    """Left and right end of the view that no toolbar or sidebar covers."""
    view = context.region
    left, right = 0, view.width
    for r in context.area.regions:
        if r.type in {"TOOLS", "UI"} and r.width > 1:
            if r.alignment == "LEFT":
                left = max(left, r.x + r.width - view.x)
            elif r.alignment == "RIGHT":
                right = min(right, r.x - view.x)
    return left, right


# ---------------------------------------------------------------------------
# The bar

# The gizmo's parts. Those with an operator come first and without a gap: Blender 5.2.2 crashes when it looks for
# the tooltip of a part that has none below one that has.
IMPORT, DONE, OPTIONS, BAR = range(4)
RED = (1.0, 0.45, 0.40)


def bar_words(context: Context) -> dict:
    """What the bar says and offers now."""
    how = context.scene.monofx_ztl
    chosen, shown, came = selected_previews(context), previews(context), imported()
    faces = how.faces_of(sizes(chosen or ([] if came else shown)))
    warning = ztl.memory_warning(faces)
    if chosen:
        text = f"{subtools(len(chosen))}, {millions(faces)} faces"
    elif came:
        text = f"{came} imported, {len(shown)} left"
    elif warning:
        text = f"All: {millions(faces)} faces"
    else:
        text = "Click the subtools you need"
    detail = next(name for key, name, _ in ztl.DETAIL_ITEMS if key == how.detail)
    return {
        "text": f"{text}, {warning}" if warning else text,
        "alert": bool(warning),
        "import": f"Import {len(chosen)}" if chosen else "Import" if came else f"Import All {len(shown)}",
        "can_import": bool(chosen or (shown and not came)),
        "detail": detail,
        "done": "Done" if came else "Cancel",
        "main": IMPORT if chosen else DONE if came else None,
    }


class MONOFX_GT_ztl_bar(Gizmo):
    bl_idname = "MONOFX_GT_ztl_bar"

    __slots__ = ("rects", "over")

    def setup(self) -> None:
        self.rects, self.over = {}, -1

    def draw(self, context: Context) -> None:
        self.rects = {}
        s = context.preferences.system.ui_scale
        left, right = _free_span(context)
        if ztl._JOB is not None:
            self._draw_job(s, (left + right) / 2, right - left)
            return
        words = bar_words(context)
        size, pad, gap, tall = 13 * s, 14 * s, 8 * s, 28 * s
        # Slots as wide as their widest usual words: the buttons stay put while subtools are picked.
        text_w = max(_width(t, size) for t in (words["text"], "Click the subtools you need"))
        buttons = [
            (OPTIONS, words["detail"], _width("250 K Faces", size) + 14 * s, True),
            (IMPORT, words["import"], _width(f"Import All {len(previews(context))}", size), words["can_import"]),
            (DONE, words["done"], _width("Cancel", size), True),
        ]
        buttons = [(part, label, max(w, _width(label, size) + (14 * s if part == OPTIONS else 0)) + 2 * pad, on)
                   for part, label, w, on in buttons]
        wide = sum(w + gap for _, _, w, _ in buttons)
        total, y, h = text_w + 2 * pad + wide, 24 * s, tall + 2 * gap
        two_rows = total > right - left - 2 * gap  # a narrow view: the words over the buttons
        if two_rows:
            total, h = max(text_w + 2 * pad, wide + gap), h + 24 * s
        x = (left + right - total) / 2
        theme = _theme()
        _box(x, y, total, h, 8 * s, (*theme.wcol_menu_back.inner[:3], 0.94))
        self.rects[BAR] = (x, y, total, h)
        base = y + gap + tall / 2 - size * 0.36
        ink = RED if words["alert"] else theme.wcol_menu_item.text
        _text(words["text"], x + pad, y + h - gap - size * 1.2 if two_rows else base, size, ink)
        x += (total - wide + gap) / 2 if two_rows else text_w + 2 * pad
        for part, label, w, on in buttons:
            colors = theme.wcol_regular
            fill = colors.inner_sel if part == words["main"] else colors.inner
            ink = colors.text_sel if part == words["main"] else colors.text
            if not on:
                fill, ink = (*fill[:3], 0.35), [c * 0.5 for c in ink]
            elif self.is_highlight and self.over == part:
                fill = [min(1.0, c + 0.08) for c in fill[:3]]
            _box(x, y + gap, w, tall, 4 * s, fill)
            arrow = 14 * s if part == OPTIONS else 0
            _text(label, x + (w - _width(label, size) - arrow) / 2, base, size, ink)
            if arrow:
                self._draw_arrow(x + w - pad - 3 * s, y + gap + tall / 2, 4 * s, ink)
            if on:
                self.rects[part] = (x, y + gap, w, tall)
            x += w + gap
        self._draw_hover(context, s)

    def _draw_arrow(self, x: float, y: float, r: float, color) -> None:
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        batch = batch_for_shader(shader, "TRIS", {"pos": [(x - r, y + r / 2), (x + r, y + r / 2), (x, y - r * 0.6)]})
        shader.uniform_float("color", (*color[:3], 1.0))
        batch.draw(shader)

    def _draw_job(self, s: float, middle: float, room: float) -> None:
        text, part = ztl._JOB.progress()
        theme, size, pad = _theme(), 13 * s, 14 * s
        wide = min(room, 380 * s)
        x, y, h = middle - wide / 2, 24 * s, 44 * s
        _box(x, y, wide, h, 8 * s, (*theme.wcol_menu_back.inner[:3], 0.94))
        self.rects[BAR] = (x, y, wide, h)
        _text(text, x + pad, y + h / 2 - size * 0.1, size, theme.wcol_menu_item.text)
        note = "Esc: cancel"
        _text(note, x + wide - pad - _width(note, size), y + h / 2 - size * 0.1, size, theme.wcol_menu_back.text)
        track = wide - 2 * pad
        _box(x + pad, y + 9 * s, track, 4 * s, 2 * s, theme.wcol_regular.inner)
        if part > 0:
            _box(x + pad, y + 9 * s, max(4 * s, track * part), 4 * s, 2 * s, theme.wcol_regular.inner_sel)

    def _draw_hover(self, context: Context, s: float) -> None:
        if _HOVER["text"] and _HOVER["region"] == context.region.as_pointer():
            size, pad = 12 * s, 8 * s
            w = _width(_HOVER["text"], size) + 2 * pad
            x = min(_HOVER["x"] + 14 * s, context.region.width - w)
            y = max(_HOVER["y"] - 34 * s, 0)
            theme = _theme()
            _box(x, y, w, 24 * s, 4 * s, (*theme.wcol_tooltip.inner[:3], 0.94))
            _text(_HOVER["text"], x + pad, y + 12 * s - size * 0.36, size, theme.wcol_tooltip.text)

    def test_select(self, context: Context, location) -> int:
        x, y = location
        self.over = -1
        for part, (left, low, w, h) in self.rects.items():  # the bar itself first, a button over it wins
            if left <= x <= left + w and low <= y <= low + h:
                self.over = part
        _hover(context, None if self.over >= 0 or ztl._JOB is not None else (x, y))
        return self.over

    # Between the buttons a click does nothing, and does not reach the model behind.
    def invoke(self, _context: Context, _event) -> set[str]:
        return {"RUNNING_MODAL"}

    def modal(self, _context: Context, _event, _tweak) -> set[str]:
        return {"FINISHED"}


class MONOFX_GGT_ztl_bar(GizmoGroup):
    bl_idname = "MONOFX_GGT_ztl_bar"
    bl_label = "ZBrush Subtools"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_options = {"PERSISTENT", "SHOW_MODAL_ALL"}

    @classmethod
    def poll(cls, _context: Context) -> bool:
        return ztl._JOB is not None or bool(ztl.preview_collections())

    def setup(self, _context: Context) -> None:
        bar = self.gizmos.new(MONOFX_GT_ztl_bar.bl_idname)
        bar.use_draw_modal = True
        for part, op in ((IMPORT, MONOFX_OT_ztl_picked), (DONE, MONOFX_OT_ztl_done), (OPTIONS, MONOFX_OT_ztl_options)):
            bar.target_set_operator(op.bl_idname, index=part)


# ---------------------------------------------------------------------------
# The label at the cursor: what the subtool under it would weigh

_HOVER = {"text": "", "x": 0, "y": 0, "region": 0, "until": 0.0}


def preview_under(context: Context, coord) -> Optional[bpy.types.Object]:
    """Only the previews are asked, by their boxes first: the scene's own meshes can be millions of faces."""
    region, view = context.region, context.region_data
    start = view3d_utils.region_2d_to_origin_3d(region, view, coord)
    along = view3d_utils.region_2d_to_vector_3d(region, view, coord)
    graph = context.evaluated_depsgraph_get()
    best, nearest = None, float("inf")
    for ob in previews(context):
        matrix = ob.matrix_world
        try:
            back = matrix.inverted()
        except ValueError:  # scaled to nothing
            continue
        a, d = back @ start, back.to_3x3() @ along
        box = ob.bound_box
        if not _hits_box(a, d, box[0], box[6]):
            continue
        hit, where, _normal, _face = ob.ray_cast(a, d, depsgraph=graph)
        if hit:
            far = (matrix @ where - start).length
            if far < nearest:
                best, nearest = ob, far
    return best


def _hits_box(a, d, low, high) -> bool:
    enter, leave = float("-inf"), float("inf")
    for i in range(3):
        if abs(d[i]) < 1e-12:
            if not low[i] <= a[i] <= high[i]:
                return False
            continue
        t0, t1 = (low[i] - a[i]) / d[i], (high[i] - a[i]) / d[i]
        enter, leave = max(enter, min(t0, t1)), min(leave, max(t0, t1))
    return leave >= max(enter, 0.0)


def _hover(context: Context, coord) -> None:
    ob = preview_under(context, coord) if coord and context.mode == "OBJECT" else None
    was = _HOVER["text"]
    if ob is None:
        _HOVER["text"] = ""
    else:
        size = sizes([ob])
        how = context.scene.monofx_ztl
        heavy = how.heavy(size) and not how.reduce
        text = f"{millions(how.faces_of(size))} faces" + (", no lighter level" if heavy else "")
        _HOVER.update(text=text, x=coord[0], y=coord[1], region=context.region.as_pointer(),
                      until=time.time() + HOVER_SECONDS)
        if not bpy.app.timers.is_registered(_forget_hover):  # the cursor can leave the view without a word
            bpy.app.timers.register(_forget_hover, first_interval=HOVER_SECONDS)
    if was or _HOVER["text"]:
        context.region.tag_redraw()


def _forget_hover() -> Optional[float]:
    left = _HOVER["until"] - time.time()
    if _HOVER["text"] and left > 0:
        return left
    if _HOVER["text"]:
        _HOVER["text"] = ""
        ztl.redraw_views(bpy.context)
    return None


# ---------------------------------------------------------------------------
# Panel and menu


class MONOFX_PT_ztl(Panel):
    bl_label = "ZBrush Subtools"
    bl_idname = "MONOFX_PT_ztl"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MonoFX"
    bl_parent_id = "MONOFX_PT_scene"
    bl_order = -1

    @classmethod
    def poll(cls, _context: Context) -> bool:
        return bool(ztl.preview_collections())

    def draw(self, context: Context) -> None:
        how = context.scene.monofx_ztl
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(how, "detail")
        if heavy := how.heavy(sizes(targets(context) or previews(context))):
            layout.prop(how, "reduce", text=f"Reduce {subtools(len(heavy)).title()} Without a Lighter Level")
        row = layout.row()
        row.enabled = not imported()  # the rest has to fit what is already in
        row.prop(how, "scale")
        layout.prop(how, "flip_v")
        if self.is_popover:  # the bar has the buttons
            return
        words = bar_words(context)
        col = layout.column()
        row = col.row()
        row.alert = words["alert"]
        row.label(text=words["text"])
        row = col.row()
        row.scale_y = 1.4
        row.operator(MONOFX_OT_ztl_picked.bl_idname, text=words["import"], icon="IMPORT")
        col.operator(MONOFX_OT_ztl_done.bl_idname, text=words["done"])


def draw_object_menu(self, context: Context) -> None:
    count = len(selected_previews(context))
    if count:
        self.layout.operator(MONOFX_OT_ztl_picked.bl_idname, text=f"Import {subtools(count).title()}", icon="IMPORT")
        self.layout.separator()


CLASSES = (MONOFX_PG_ztl, MONOFX_OT_ztl_picked, MONOFX_OT_ztl_done, MONOFX_OT_ztl_options, MONOFX_GT_ztl_bar,
           MONOFX_GGT_ztl_bar, MONOFX_PT_ztl)
OBJECT_MENUS = ("VIEW3D_MT_object_context_menu", "OUTLINER_MT_object")


def register() -> None:
    bpy.types.Scene.monofx_ztl = PointerProperty(type=MONOFX_PG_ztl)
    bpy.app.handlers.depsgraph_update_post.append(tint)
    for name in OBJECT_MENUS:
        getattr(bpy.types, name).prepend(draw_object_menu)


def unregister() -> None:
    for name in OBJECT_MENUS:
        getattr(bpy.types, name).remove(draw_object_menu)
    bpy.app.handlers.depsgraph_update_post.remove(tint)
    if bpy.app.timers.is_registered(_forget_hover):
        bpy.app.timers.unregister(_forget_hover)
    del bpy.types.Scene.monofx_ztl
